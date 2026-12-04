import asyncio
import threading

import grpc
import pytest
from google.protobuf import empty_pb2

from ai.protos.sensors_pb2 import SensorNetworkHealth
from ai.protos.sensors_pb2_grpc import (
    SensorManagementServiceServicer,
    add_SensorManagementServiceServicer_to_server,
)
from ai.sensor_connector import SensorConnector
from ai.sensor_services import (
    MockSensorManagementService,
    create_sensor_server,
)
from ai.robotics_connector import RoboticsConnector
from ai.robotics_services import create_robotics_server
from backend.grpc_security import bind_grpc_server
from backend.grpc_security import GrpcServiceUnavailableError
from ai.vryndara_connector import VryndaraConnector


@pytest.mark.asyncio
async def test_sensor_connector_connects_streams_and_closes_local_demo():
    server, port = create_sensor_server("127.0.0.1", 0)
    await server.start()
    connector = SensorConnector("127.0.0.1", port, timeout_seconds=1)

    try:
        assert await connector.connect() is True
        assert connector.connected is True
        assert await connector.register_sensor(
            "runtime-sensor-01",
            0,
            zone_id=2,
            position=(1, 2, 0),
        ) is True
        health = await connector.get_sensor_health("runtime-sensor-01")
        assert health.sensor_id == "runtime-sensor-01"
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await connector.get_sensor_health("unregistered-sensor")
        assert error.value.code() == grpc.StatusCode.NOT_FOUND
        assert connector.connected is True
        stream = connector.stream_mycelial_data(
            zone_id=2,
            position=(1, 2, 0),
            sampling_interval_ms=1,
        )
        sample = await asyncio.wait_for(stream.__anext__(), timeout=1)
        assert sample.sensor_id
        assert sample.timestamp.seconds > 0
    finally:
        await connector.disconnect()
        await server.stop(0)

    assert connector.connected is False
    assert connector.channel is None


class SlowSensorManagement(SensorManagementServiceServicer):
    async def GetSensorNetworkHealth(self, request, context):
        await asyncio.sleep(0.1)
        return SensorNetworkHealth()


@pytest.mark.asyncio
async def test_sensor_connector_deadline_is_bounded_and_not_reported_connected():
    server = grpc.aio.server()
    add_SensorManagementServiceServicer_to_server(SlowSensorManagement(), server)
    port = bind_grpc_server(server, "127.0.0.1", 0)
    await server.start()
    connector = SensorConnector("127.0.0.1", port, timeout_seconds=0.01)

    try:
        assert await connector.connect() is False
        assert connector.connected is False
    finally:
        await connector.disconnect()
        await server.stop(0)


@pytest.mark.asyncio
async def test_sensor_health_lookup_fails_explicitly_when_service_is_disconnected():
    connector = SensorConnector()

    with pytest.raises(ConnectionError, match="unavailable"):
        await connector.get_sensor_health("sensor-offline")

    assert connector.connected is False


@pytest.mark.asyncio
async def test_sensor_service_restart_is_reported_as_disconnected():
    server, port = create_sensor_server("127.0.0.1", 0)
    await server.start()
    connector = SensorConnector("127.0.0.1", port, timeout_seconds=0.2)

    assert await connector.connect() is True
    await server.stop(0)
    try:
        assert await connector.health_check() is False
        assert connector.connected is False
    finally:
        await connector.disconnect()


def test_sensor_health_servicer_contract_is_imported():
    assert MockSensorManagementService is not None
    assert empty_pb2.Empty is not None


def test_robotics_connector_registers_dispatches_and_targets_robot():
    server = create_robotics_server("127.0.0.1", 0)
    server.start()
    connector = RoboticsConnector(
        "127.0.0.1",
        server.bound_port,
        timeout=1,
        fallback_mode=False,
    )

    try:
        assert connector.is_connected is True
        registration = connector.register_robot(
            "ROVER-A",
            "AEGIS_ROVER",
            capabilities={"navigation": "true"},
            tenant_id=42,
        )
        assert registration["authenticated"] is True

        task = connector.send_task(
            "TASK-A",
            "ROVER-A",
            "NAVIGATE",
            task_detail={
                "navigation": {
                    "command_id": "COMMAND-A",
                    "target": {
                        "destination": {"x": 4.0, "y": 2.0, "z": 0.0},
                    },
                },
            },
            tenant_id=42,
        )
        assert task["task_id"] == "TASK-A"
        assert task["result"] == "SUCCESS"
        assert task["metrics"]["robot_id"] == "ROVER-A"

        navigation = connector.navigate_to(
            "COMMAND-B",
            "ROVER-A",
            {"x": 7.0, "y": 3.0, "z": 0.0},
            tenant_id=42,
        )
        assert navigation["current_position"] == {"x": 7.0, "y": 3.0, "z": 0.0}
        assert connector.get_robot_health("ROVER-A", tenant_id=42)["robot_id"] == "ROVER-A"
        assert connector.list_active_robots(tenant_id=42)[0]["tenant_id"] == 42
        assert connector.list_active_robots(tenant_id=7) == []
    finally:
        connector.close()
        server.stop(grace=0).wait()


def test_robotics_rpc_failure_is_not_converted_to_a_fallback_success():
    connector = RoboticsConnector.__new__(RoboticsConnector)
    connector.is_connected = True
    rpc_error = RuntimeError("service stopped")

    def failed_rpc():
        raise rpc_error

    with pytest.raises(GrpcServiceUnavailableError, match="became unavailable"):
        connector._safe_rpc(
            failed_rpc,
            fallback_data={"accepted": True},
        )

    assert connector.is_connected is False


def test_robotics_connector_rejects_unsupported_fleet_contract_explicitly():
    connector = RoboticsConnector.__new__(RoboticsConnector)
    connector.is_connected = True
    connector.stub = object()

    with pytest.raises(GrpcServiceUnavailableError, match="does not implement fleet status"):
        connector.get_fleet_status()


def test_vryndara_connector_health_uses_register_contract(monkeypatch):
    from unittest.mock import MagicMock

    from ai.protos.vryndara_pb2 import Ack

    connector = VryndaraConnector.__new__(VryndaraConnector)
    connector.is_connected = True
    connector.stub = MagicMock()
    connector.stub.Register.return_value = Ack(success=True)
    connector.channel = MagicMock()
    connector.timeout = 1
    connector.app_id = "test-agent"
    connector._subscription_ready = threading.Event()
    connector._subscription_ready.set()
    monkeypatch.setattr(
        "ai.vryndara_connector.grpc.channel_ready_future",
        lambda channel: MagicMock(),
    )

    assert connector.health_check() is True
    connector.stub.Register.assert_called_once()
    assert connector.is_connected is True


def test_vryndara_connector_closes_channel_and_listener():
    import threading
    from unittest.mock import MagicMock

    connector = VryndaraConnector.__new__(VryndaraConnector)
    connector.is_connected = True
    connector.timeout = 1
    connector._closed = threading.Event()
    connector._response_lock = threading.Lock()
    connector._subscription_call = None
    channel = MagicMock()
    connector.channel = channel
    connector.stub = MagicMock()
    connector._listener_thread = MagicMock()
    connector.response_queues = {"request": object()}

    connector.close()

    channel.close.assert_called_once_with()
    assert connector.is_connected is False
    assert connector.channel is None
    assert connector.stub is None
    assert connector._listener_thread is None
    assert connector.response_queues == {}
