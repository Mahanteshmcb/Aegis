import json
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import grpc
import pytest
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

from ai.protos import vryndara_pb2, vryndara_pb2_grpc
from ai.vryndara_connector import (
    VryndaraConnector,
    VryndaraRequestError,
    VryndaraUnavailableError,
)
from backend.routers import research
from backend.models_db import AuditLog
from fastapi import HTTPException


def test_vryndara_v1_metadata_remains_wire_compatible_with_legacy_messages():
    legacy_file = descriptor_pb2.FileDescriptorProto(
        name="vryndara_legacy.proto",
        package="legacy.vryndara",
        syntax="proto3",
    )
    agent = legacy_file.message_type.add(name="AgentInfo")
    for name, number, field_type, label in (
        ("id", 1, descriptor_pb2.FieldDescriptorProto.TYPE_STRING,
         descriptor_pb2.FieldDescriptorProto.LABEL_OPTIONAL),
        ("capabilities", 2, descriptor_pb2.FieldDescriptorProto.TYPE_STRING,
         descriptor_pb2.FieldDescriptorProto.LABEL_REPEATED),
        ("status", 3, descriptor_pb2.FieldDescriptorProto.TYPE_STRING,
         descriptor_pb2.FieldDescriptorProto.LABEL_OPTIONAL),
    ):
        agent.field.add(name=name, number=number, type=field_type, label=label)
    signal = legacy_file.message_type.add(name="Signal")
    for name, number, field_type in (
        ("id", 1, descriptor_pb2.FieldDescriptorProto.TYPE_STRING),
        ("source_agent_id", 2, descriptor_pb2.FieldDescriptorProto.TYPE_STRING),
        ("target_agent_id", 3, descriptor_pb2.FieldDescriptorProto.TYPE_STRING),
        ("type", 4, descriptor_pb2.FieldDescriptorProto.TYPE_STRING),
        ("payload", 5, descriptor_pb2.FieldDescriptorProto.TYPE_STRING),
        ("timestamp", 6, descriptor_pb2.FieldDescriptorProto.TYPE_INT64),
    ):
        signal.field.add(
            name=name,
            number=number,
            type=field_type,
            label=descriptor_pb2.FieldDescriptorProto.LABEL_OPTIONAL,
        )

    pool = descriptor_pool.DescriptorPool()
    pool.Add(legacy_file)
    legacy_agent = message_factory.GetMessageClass(
        pool.FindMessageTypeByName("legacy.vryndara.AgentInfo")
    )
    legacy_signal = message_factory.GetMessageClass(
        pool.FindMessageTypeByName("legacy.vryndara.Signal")
    )

    old_agent = legacy_agent.FromString(vryndara_pb2.AgentInfo(
        id="aegis",
        capabilities=["audit.research"],
        status="active",
        schema_version="v1",
    ).SerializeToString())
    old_signal = legacy_signal.FromString(vryndara_pb2.Signal(
        id="request-1",
        source_agent_id="aegis",
        target_agent_id="researcher-1",
        type="AUDIT_REQUEST",
        payload="{}",
        timestamp=1,
        schema_version="v1",
        tenant_id=7,
        correlation_id="request-1",
    ).SerializeToString())
    upgraded_agent = vryndara_pb2.AgentInfo.FromString(
        legacy_agent(id="legacy", capabilities=["research"]).SerializeToString()
    )
    upgraded_signal = vryndara_pb2.Signal.FromString(
        legacy_signal(id="legacy-request", payload="{}").SerializeToString()
    )

    assert old_agent.id == "aegis"
    assert old_signal.id == "request-1"
    assert old_signal.target_agent_id == "researcher-1"
    assert upgraded_agent.schema_version == ""
    assert upgraded_signal.tenant_id == 0


class FakeVryndaraKernel(vryndara_pb2_grpc.KernelServicer):
    def __init__(
        self,
        *,
        response_payload='{"status":"completed","controls":[],"description":"ok"}',
        publish_success=True,
        send_handshake=True,
        response_source=None,
        response_id=None,
        response_tenant=None,
        response_trace=None,
    ):
        self.response_payload = response_payload
        self.publish_success = publish_success
        self.send_handshake = send_handshake
        self.response_source = response_source
        self.response_id = response_id
        self.response_tenant = response_tenant
        self.response_trace = response_trace
        self.subscribers = {}
        self.lock = threading.Lock()
        self.published = []

    def Register(self, request, context):
        return vryndara_pb2.Ack(success=True)

    def Subscribe(self, request, context):
        messages = queue.Queue()
        with self.lock:
            self.subscribers[request.id] = messages
        try:
            if self.send_handshake:
                yield vryndara_pb2.Signal(type="SUBSCRIBED")
            while context.is_active():
                try:
                    yield messages.get(timeout=0.1)
                except queue.Empty:
                    continue
        finally:
            with self.lock:
                self.subscribers.pop(request.id, None)

    def Publish(self, request, context):
        self.published.append(request)
        if self.publish_success and self.response_payload is not None:
            with self.lock:
                messages = self.subscribers.get(request.source_agent_id)
            if messages is not None:
                messages.put(vryndara_pb2.Signal(
                    id=self.response_id or request.id,
                    source_agent_id=self.response_source or request.target_agent_id,
                    target_agent_id=request.source_agent_id,
                    type="TASK_RESULT",
                    payload=self.response_payload,
                    schema_version="v1",
                    tenant_id=(
                        request.tenant_id
                        if self.response_tenant is None
                        else self.response_tenant
                    ),
                    correlation_id=request.id,
                    trace_id=self.response_trace or request.trace_id,
                ))
        return vryndara_pb2.Ack(
            success=self.publish_success,
            error="" if self.publish_success else "publish denied",
        )


@pytest.fixture
def kernel_connector():
    kernel = FakeVryndaraKernel()
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    vryndara_pb2_grpc.add_KernelServicer_to_server(kernel, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    connector = VryndaraConnector(
        kernel_address=f"127.0.0.1:{port}",
        fallback_mode=True,
        timeout=1,
    )
    try:
        yield kernel, connector
    finally:
        connector.close()
        server.stop(0).wait()


def test_vryndara_round_trip_is_versioned_tenant_scoped_and_correlated(kernel_connector):
    kernel, connector = kernel_connector

    result = connector.research_compliance_framework(
        "ISO27001",
        "project-1",
        tenant_id=42,
        query="Access controls",
    )

    assert result["status"] == "completed"
    assert len(kernel.published) == 1
    request = kernel.published[0]
    assert request.schema_version == "v1"
    assert request.tenant_id == 42
    assert request.correlation_id == request.id
    assert request.trace_id == request.id
    assert request.source_agent_id == connector.app_id
    assert request.target_agent_id == "researcher-1"
    assert "Access controls" in request.payload


def test_builtin_agent_publish_uses_the_bounded_request_deadline():
    class DeadlineKernel(FakeVryndaraKernel):
        publish_deadline = None

        def Publish(self, request, context):
            self.publish_deadline = context.time_remaining()
            return super().Publish(request, context)

    kernel = DeadlineKernel()
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    vryndara_pb2_grpc.add_KernelServicer_to_server(kernel, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    connector = VryndaraConnector(kernel_address=f"127.0.0.1:{port}", timeout=0.1)

    try:
        result = connector.research_compliance_framework(
            "ISO27001",
            "project-1",
            timeout=1,
        )

        assert result["status"] == "completed"
        assert kernel.publish_deadline > 0.5
    finally:
        connector.close()
        server.stop(0).wait()


def test_generate_screenplay_targets_media_with_tenant_scope(kernel_connector):
    kernel, connector = kernel_connector

    result = connector.generate_screenplay(
        "Synthetic greenhouse scenario",
        tenant_id=42,
    )

    assert result["status"] == "completed"
    assert len(kernel.published) == 1
    request = kernel.published[0]
    assert request.target_agent_id == "media-director"
    assert request.tenant_id == 42
    assert "Synthetic greenhouse scenario" in request.payload
    with pytest.raises(ValueError, match="non-empty string"):
        connector.generate_screenplay("  ", tenant_id=42)
    assert len(kernel.published) == 1


def test_vryndara_accepts_distinct_response_signal_id_when_correlated():
    kernel = FakeVryndaraKernel(response_id="result-1")
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    vryndara_pb2_grpc.add_KernelServicer_to_server(kernel, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    connector = VryndaraConnector(kernel_address=f"127.0.0.1:{port}", timeout=1)

    try:
        result = connector.research_compliance_framework("ISO27001", "project-1")

        assert result["status"] == "completed"
        assert kernel.published[0].id != "result-1"
    finally:
        connector.close()
        server.stop(0).wait()


def test_brain_publish_uses_task_deadline_and_retains_connection_after_timeout():
    class SlowBrainKernel(FakeVryndaraKernel):
        def Publish(self, request, context):
            self.published.append(request)
            time.sleep(0.2)
            return vryndara_pb2.Ack(
                success=True,
                error="synthetic brain response",
            )

    kernel = SlowBrainKernel()
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    vryndara_pb2_grpc.add_KernelServicer_to_server(kernel, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    connector = VryndaraConnector(kernel_address=f"127.0.0.1:{port}", timeout=1)

    try:
        assert connector._subscription_ready.wait(timeout=1)
        connector.timeout = 0.1

        with pytest.raises(VryndaraUnavailableError, match="DEADLINE_EXCEEDED"):
            connector.analyze_audit_logs(
                [],
                "SIM-ZONE-001",
                "project-1",
                timeout=0.05,
                tenant_id=1,
            )

        assert connector.is_connected
        result = connector.analyze_audit_logs(
            [],
            "SIM-ZONE-001",
            "project-1",
            timeout=1,
            tenant_id=1,
        )
        assert result["content"] == "synthetic brain response"
    finally:
        connector.close()
        server.stop(0).wait()


@pytest.mark.asyncio
async def test_robotic_command_route_is_disabled_and_audited(test_db, monkeypatch):
    def unexpected_connector_access():
        raise AssertionError("Direct robotic command must not access Vryndara")

    monkeypatch.setattr(
        research, "get_vryndara_connector", unexpected_connector_access
    )
    actor = {
        "id": 1,
        "tenant_id": 1,
        "email": "admin@aegis.com",
        "role": "admin",
    }

    with test_db() as db:
        with pytest.raises(HTTPException) as blocked:
            await research.robotic_command(
                research.RobotCommandRequest(
                    robot_type="rover",
                    action="move",
                    parameters={"distance": "5"},
                ),
                actor,
                db,
            )

        assert blocked.value.status_code == 410
        audit = db.query(AuditLog).filter_by(
            event_type="robotic_command_blocked",
            outcome="blocked",
        ).one()
        assert audit.details["command_id"]
        assert audit.details["block_category"] == "ungoverned_dispatch"
        assert audit.details["acknowledgment"]["status"] == "not_dispatched"


def test_vryndara_publish_rejection_is_not_reported_as_success():
    kernel = FakeVryndaraKernel(publish_success=False)
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    vryndara_pb2_grpc.add_KernelServicer_to_server(kernel, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    connector = VryndaraConnector(kernel_address=f"127.0.0.1:{port}", timeout=1)

    try:
        with pytest.raises(VryndaraRequestError, match="publish denied"):
            connector.research_compliance_framework("ISO27001", "project-1", timeout=1)
        assert connector.response_queues == {}
    finally:
        connector.close()
        server.stop(0).wait()


def test_vryndara_timeout_and_malformed_payload_are_explicit():
    kernel = FakeVryndaraKernel(response_payload=None)
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    vryndara_pb2_grpc.add_KernelServicer_to_server(kernel, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    connector = VryndaraConnector(kernel_address=f"127.0.0.1:{port}", timeout=1)

    try:
        with pytest.raises(VryndaraUnavailableError, match="did not respond"):
            connector.research_compliance_framework("ISO27001", "project-1", timeout=0.1)
        assert connector.response_queues == {}
    finally:
        connector.close()
        server.stop(0).wait()

    kernel = FakeVryndaraKernel(response_payload="")
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    vryndara_pb2_grpc.add_KernelServicer_to_server(kernel, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    connector = VryndaraConnector(kernel_address=f"127.0.0.1:{port}", timeout=1)

    try:
        with pytest.raises(VryndaraRequestError, match="invalid task result"):
            connector.research_compliance_framework("ISO27001", "project-1", timeout=1)
    finally:
        connector.close()
        server.stop(0).wait()


def test_vryndara_requires_subscribe_handshake_and_matching_response_identity():
    kernel = FakeVryndaraKernel(send_handshake=False)
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    vryndara_pb2_grpc.add_KernelServicer_to_server(kernel, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    connector = VryndaraConnector(kernel_address=f"127.0.0.1:{port}", timeout=1)

    try:
        with pytest.raises(VryndaraUnavailableError, match="subscription is not ready"):
            connector.research_compliance_framework("ISO27001", "project-1", timeout=0.1)
        assert kernel.published == []
    finally:
        connector.close()
        server.stop(0).wait()

    kernel = FakeVryndaraKernel(response_source="untrusted-agent")
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    vryndara_pb2_grpc.add_KernelServicer_to_server(kernel, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    connector = VryndaraConnector(kernel_address=f"127.0.0.1:{port}", timeout=1)

    try:
        with pytest.raises(VryndaraRequestError, match="identity or correlation"):
            connector.research_compliance_framework("ISO27001", "project-1", timeout=1)
    finally:
        connector.close()
        server.stop(0).wait()


def test_vryndara_rejects_cross_tenant_response():
    kernel = FakeVryndaraKernel(response_tenant=99)
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    vryndara_pb2_grpc.add_KernelServicer_to_server(kernel, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    connector = VryndaraConnector(kernel_address=f"127.0.0.1:{port}", timeout=1)

    try:
        with pytest.raises(VryndaraRequestError, match="identity or correlation"):
            connector.research_compliance_framework(
                "ISO27001",
                "project-1",
                tenant_id=7,
                timeout=1,
            )
    finally:
        connector.close()
        server.stop(0).wait()


def test_vryndara_register_health_check_and_shutdown(kernel_connector):
    _, connector = kernel_connector

    assert connector.health_check() is True
    channel = connector.channel
    listener = connector._listener_thread
    connector.close()

    assert channel is not None
    assert connector.channel is None
    assert connector.stub is None
    assert connector._listener_thread is None
    assert listener is not None and not listener.is_alive()
    assert connector.response_queues == {}
    with pytest.raises(VryndaraUnavailableError):
        connector.research_compliance_framework("ISO27001", "project-1")


def test_vryndara_recovers_after_kernel_is_unavailable_at_startup():
    class RecoveringKernel(FakeVryndaraKernel):
        def __init__(self):
            super().__init__()
            self.online = threading.Event()
            self.register_attempts = 0

        def Register(self, request, context):
            self.register_attempts += 1
            if not self.online.is_set():
                context.abort(grpc.StatusCode.UNAVAILABLE, "temporarily unavailable")
            return super().Register(request, context)

        def Subscribe(self, request, context):
            if not self.online.is_set():
                context.abort(grpc.StatusCode.UNAVAILABLE, "temporarily unavailable")
            yield from super().Subscribe(request, context)

    kernel = RecoveringKernel()
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    vryndara_pb2_grpc.add_KernelServicer_to_server(kernel, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    connector = VryndaraConnector(
        kernel_address=f"127.0.0.1:{port}",
        fallback_mode=True,
        timeout=0.1,
    )

    try:
        assert connector.is_connected is False
        with pytest.raises(VryndaraUnavailableError, match="disconnected"):
            connector.research_compliance_framework(
                "ISO27001",
                "project-1",
                tenant_id=42,
                timeout=1,
            )

        kernel.online.set()
        assert connector._subscription_ready.wait(timeout=3)
        assert connector.is_connected is True
        result = connector.research_compliance_framework(
            "ISO27001",
            "project-1",
            tenant_id=42,
            timeout=1,
        )

        assert result["status"] == "completed"
        assert kernel.register_attempts >= 2
        assert len(kernel.published) == 1
    finally:
        connector.close()
        server.stop(0).wait()


@pytest.mark.asyncio
async def test_research_route_propagates_tenant_and_explicit_kernel_unavailability(monkeypatch):
    class Connector:
        def research_compliance_framework(self, *args, **kwargs):
            assert args == ("ISO27001", "tenant-12-123")
            assert kwargs == {
                "tenant_id": 12,
                "query": "Access controls",
            }
            return {
                "framework": "ISO27001",
                "controls": [{"id": "A.5.1"}],
                "description": "Access control findings.",
                "status": "completed",
            }

    monkeypatch.setattr(research.time, "time", lambda: 123)
    connector = Connector()
    monkeypatch.setattr(research, "get_vryndara_connector", lambda: connector)
    response = await research.research_framework(
        research.ResearchRequest(framework="ISO27001", query="Access controls"),
        current_user={"tenant_id": 12},
    )
    assert response["status"] == "completed"
    assert response["findings"] == [{"id": "A.5.1"}]

    class OfflineConnector:
        def research_compliance_framework(self, *args, **kwargs):
            raise VryndaraUnavailableError("kernel offline")

    monkeypatch.setattr(research, "get_vryndara_connector", OfflineConnector)
    with pytest.raises(HTTPException) as error:
        await research.research_framework(
            research.ResearchRequest(framework="ISO27001"),
            current_user={"tenant_id": 12},
        )
    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_script_route_rejects_success_shaped_incomplete_kernel_response(monkeypatch):
    class Connector:
        def generate_audit_script(self, **kwargs):
            return {"status": "success"}

    monkeypatch.setattr(research, "get_vryndara_connector", Connector)
    with pytest.raises(HTTPException) as error:
        await research.generate_audit_script(
            research.GenerateScriptRequest(framework="GDPR", check_type="access"),
            current_user={"tenant_id": 12},
        )
    assert error.value.status_code == 502


@pytest.mark.asyncio
async def test_screenplay_route_propagates_tenant_and_reports_no_video(monkeypatch):
    class Connector:
        def generate_screenplay(self, context, **kwargs):
            assert context == "Synthetic greenhouse scenario"
            assert kwargs == {"tenant_id": 12}
            return {
                "status": "completed",
                "screenplay": "SCENE 1: A greenhouse.",
                "video": {
                    "status": "unavailable",
                    "reason": "renderer_not_configured",
                },
            }

    monkeypatch.setattr(research, "get_vryndara_connector", Connector)
    response = await research.generate_screenplay(
        research.GenerateScreenplayRequest(context="Synthetic greenhouse scenario"),
        current_user={"tenant_id": 12},
    )

    assert response["status"] == "completed"
    assert response["screenplay"] == "SCENE 1: A greenhouse."
    assert response["video"]["status"] == "unavailable"


@pytest.mark.asyncio
async def test_screenplay_route_rejects_failed_or_incomplete_media_results(monkeypatch):
    class FailedConnector:
        def generate_screenplay(self, *args, **kwargs):
            return {"status": "failed", "error": "bridge unavailable"}

    monkeypatch.setattr(research, "get_vryndara_connector", FailedConnector)
    with pytest.raises(HTTPException) as failed:
        await research.generate_screenplay(
            research.GenerateScreenplayRequest(context="Synthetic input"),
            current_user={"tenant_id": 12},
        )
    assert failed.value.status_code == 502

    class IncompleteConnector:
        def generate_screenplay(self, *args, **kwargs):
            return {"status": "completed", "screenplay": "Script"}

    monkeypatch.setattr(research, "get_vryndara_connector", IncompleteConnector)
    with pytest.raises(HTTPException) as incomplete:
        await research.generate_screenplay(
            research.GenerateScreenplayRequest(context="Synthetic input"),
            current_user={"tenant_id": 12},
        )
    assert incomplete.value.status_code == 502
