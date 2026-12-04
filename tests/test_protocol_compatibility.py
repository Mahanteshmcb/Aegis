from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
import pytest

from ai.protos import robotics_pb2, sensors_pb2
from ai.robotics_services import DemoRoboticFleetService
from ai.sensor_services import MockSensorManagementService


class AbortContext:
    def abort(self, code, detail):
        raise RuntimeError(f"{code.name}: {detail}")


def _legacy_message(name, fields):
    file_descriptor = descriptor_pb2.FileDescriptorProto(
        name=f"legacy_{name.lower()}.proto",
        package=f"legacy.{name.lower()}",
        syntax="proto3",
    )
    message = file_descriptor.message_type.add(name=name)
    for field_name, number, field_type in fields:
        message.field.add(
            name=field_name,
            number=number,
            type=field_type,
            label=descriptor_pb2.FieldDescriptorProto.LABEL_OPTIONAL,
        )
    pool = descriptor_pool.DescriptorPool()
    pool.Add(file_descriptor)
    return message_factory.GetMessageClass(
        pool.FindMessageTypeByName(f"legacy.{name.lower()}.{name}")
    )


def test_robot_identity_additive_fields_preserve_legacy_wire_compatibility():
    legacy_identity = _legacy_message(
        "RobotIdentity",
        [
            ("robot_id", 1, descriptor_pb2.FieldDescriptorProto.TYPE_STRING),
            ("type", 2, descriptor_pb2.FieldDescriptorProto.TYPE_INT32),
            ("firmware_version", 3, descriptor_pb2.FieldDescriptorProto.TYPE_STRING),
            ("model_year", 4, descriptor_pb2.FieldDescriptorProto.TYPE_INT32),
        ],
    )
    current = robotics_pb2.RobotIdentity(
        robot_id="rover-1",
        type=robotics_pb2.AEGIS_ROVER,
        firmware_version="1.0",
        model_year=2026,
        schema_version=1,
        tenant_id=7,
        correlation_id="request-1",
        trace_id="trace-1",
    )

    decoded_by_legacy = legacy_identity.FromString(current.SerializeToString())
    decoded_by_current = robotics_pb2.RobotIdentity.FromString(
        legacy_identity(robot_id="legacy-rover", type=1).SerializeToString()
    )

    assert decoded_by_legacy.robot_id == "rover-1"
    assert decoded_by_legacy.model_year == 2026
    assert decoded_by_current.robot_id == "legacy-rover"
    assert decoded_by_current.schema_version == 0
    assert decoded_by_current.tenant_id == 0


def test_sensor_health_additive_fields_preserve_legacy_wire_compatibility():
    legacy_health = _legacy_message(
        "SensorHealth",
        [
            ("sensor_id", 1, descriptor_pb2.FieldDescriptorProto.TYPE_STRING),
            ("status", 2, descriptor_pb2.FieldDescriptorProto.TYPE_INT32),
            ("battery_level", 3, descriptor_pb2.FieldDescriptorProto.TYPE_DOUBLE),
        ],
    )
    current = sensors_pb2.SensorHealth(
        sensor_id="sensor-1",
        status=sensors_pb2.SENSOR_ACTIVE,
        battery_level=0.9,
        schema_version=1,
        tenant_id=7,
        zone_id=3,
        correlation_id="request-1",
        trace_id="trace-1",
    )

    decoded_by_legacy = legacy_health.FromString(current.SerializeToString())
    decoded_by_current = sensors_pb2.SensorHealth.FromString(
        legacy_health(sensor_id="legacy-sensor", status=sensors_pb2.SENSOR_ACTIVE).SerializeToString()
    )

    assert decoded_by_legacy.sensor_id == "sensor-1"
    assert decoded_by_legacy.battery_level == pytest.approx(0.9)
    assert decoded_by_current.sensor_id == "legacy-sensor"
    assert decoded_by_current.schema_version == 0
    assert decoded_by_current.tenant_id == 0


def test_sensor_registry_is_tenant_scoped_and_rejects_mismatched_metadata():
    service = MockSensorManagementService()
    context = AbortContext()

    for tenant_id in (1, 2):
        location = sensors_pb2.SensorLocation(
            zone_id=4,
            schema_version=1,
            tenant_id=tenant_id,
            device_id="shared-sensor",
        )
        service.RegisterSensor(
            sensors_pb2.SensorRegistration(
                sensor_id="shared-sensor",
                sensor_type=sensors_pb2.MYCELIAL_PROBE,
                location=location,
                schema_version=1,
                tenant_id=tenant_id,
                correlation_id=f"register-{tenant_id}",
                trace_id=f"trace-register-{tenant_id}",
            ),
            context,
        )

    assert service.network_health.total_sensors == 2
    for tenant_id in (1, 2):
        health = service.GetSensorHealth(
            sensors_pb2.SensorHealthRequest(
                sensor_id="shared-sensor",
                schema_version=1,
                tenant_id=tenant_id,
                correlation_id=f"health-{tenant_id}",
                trace_id=f"trace-health-{tenant_id}",
            ),
            context,
        )
        assert health.tenant_id == tenant_id

    zone = service.GetZoneSensors(
        sensors_pb2.GetZoneSensorsRequest(
            zone_id=4,
            schema_version=1,
            tenant_id=1,
            correlation_id="zone-1",
            trace_id="trace-zone-1",
        ),
        context,
    )
    assert zone.total_sensor_count == 1
    assert zone.sensors[0].tenant_id == 1

    with pytest.raises(RuntimeError, match="NOT_FOUND"):
        service.GetSensorHealth(
            sensors_pb2.SensorHealthRequest(
                sensor_id="shared-sensor",
                schema_version=1,
                tenant_id=3,
                correlation_id="health-3",
                trace_id="trace-health-3",
            ),
            context,
        )

    with pytest.raises(RuntimeError, match="INVALID_ARGUMENT"):
        service.RegisterSensor(
            sensors_pb2.SensorRegistration(
                sensor_id="bad-sensor",
                schema_version=9,
                tenant_id=1,
            ),
            context,
        )

    tenant_health = service.GetSensorNetworkHealth(
        sensors_pb2.SensorNetworkHealthRequest(
            schema_version=1,
            tenant_id=1,
            correlation_id="network-1",
            trace_id="trace-network-1",
        ),
        context,
    )
    assert tenant_health.total_sensors == 1
    assert tenant_health.tenant_id == 1


def test_robot_fleet_scopes_identity_and_list_by_tenant():
    service = DemoRoboticFleetService()
    context = AbortContext()

    for tenant_id in (1, 2):
        service.RegisterRobot(
            robotics_pb2.RobotIdentity(
                robot_id="shared-rover",
                type=robotics_pb2.AEGIS_ROVER,
                schema_version=1,
                tenant_id=tenant_id,
                correlation_id=f"register-{tenant_id}",
                trace_id=f"trace-{tenant_id}",
            ),
            context,
        )

    robots = list(service.ListActiveRobots(
        robotics_pb2.RobotListRequest(
            schema_version=1,
            tenant_id=1,
            correlation_id="list-1",
            trace_id="trace-list-1",
        ),
        context,
    ))
    assert len(robots) == 1
    assert robots[0].tenant_id == 1
    assert robots[0].robot_id == "shared-rover"

    with pytest.raises(RuntimeError, match="NOT_FOUND"):
        service.GetRobotHealth(
            robotics_pb2.RobotIdentity(
                robot_id="shared-rover",
                schema_version=1,
                tenant_id=3,
                correlation_id="health-3",
                trace_id="trace-health-3",
            ),
            context,
        )

    with pytest.raises(RuntimeError, match="INVALID_ARGUMENT"):
        list(service.ListActiveRobots(
            robotics_pb2.RobotListRequest(schema_version=9),
            context,
        ))


def test_robot_task_and_navigation_retries_are_idempotent():
    service = DemoRoboticFleetService()
    context = AbortContext()
    service.RegisterRobot(
        robotics_pb2.RobotIdentity(
            robot_id="rover-1",
            schema_version=1,
            tenant_id=1,
            correlation_id="register",
            trace_id="trace-register",
        ),
        context,
    )
    task = robotics_pb2.RoboticTask(
        task_id="task-1",
        robot_id="rover-1",
        schema_version=1,
        tenant_id=1,
        correlation_id="task-correlation",
        trace_id="task-trace",
        idempotency_key="task-key",
    )
    first_result = service.SendTask(task, context)
    retry_result = service.SendTask(task, context)
    assert first_result.task_id == retry_result.task_id
    assert len(service.tasks) == 1

    navigation = robotics_pb2.NavigationCommand(
        command_id="navigation-1",
        robot_id="rover-1",
        schema_version=1,
        tenant_id=1,
        correlation_id="navigation-correlation",
        trace_id="navigation-trace",
        idempotency_key="navigation-key",
    )
    navigation.target.destination.CopyFrom(robotics_pb2.Coordinate3D(x=3, y=4, z=0))
    first_status = service.NavigateTo(navigation, context)
    navigation.target.destination.CopyFrom(robotics_pb2.Coordinate3D(x=9, y=9, z=0))
    retry_status = service.NavigateTo(navigation, context)
    assert first_status.current_position.x == retry_status.current_position.x == 3
    assert service.positions[(1, "rover-1")].x == 3
    assert len(service.navigation_commands) == 1
