import subprocess
import sys
from pathlib import Path

import pytest

from ai.protos import device_pb2
from backend.device_adapters import (
    CommandAcknowledgement,
    DeviceCommand,
    DeviceContext,
    DeviceTelemetry,
    TelemetryValidationError,
)


ROOT = Path(__file__).resolve().parents[1]


def test_canonical_proto_bindings_are_reproducible():
    subprocess.run(
        [sys.executable, "scripts/generate_protos.py", "--check"],
        cwd=ROOT,
        check=True,
    )


def test_canonical_proto_preserves_unknown_fields_for_forward_compatibility():
    original = device_pb2.TelemetryEnvelope(
        schema_version=1,
        metric="temperature",
        value=21.5,
        unit="C",
    )
    serialized = original.SerializeToString() + b"\x98\x06\x01"

    decoded = device_pb2.TelemetryEnvelope.FromString(serialized)

    assert decoded.metric == "temperature"
    assert decoded.SerializeToString().endswith(b"\x98\x06\x01")


def test_canonical_telemetry_converts_to_device_scoped_envelope():
    device = DeviceContext("sensor-01", 7, 3, "sensor", "temperature", "online")
    normalized = DeviceTelemetry.from_message(
        device,
        {
            "value": 21.5,
            "unit": "C",
            "sampled_at": "2026-01-02T03:04:05+02:00",
            "trace_id": "trace-1",
        },
    )

    payload = normalized.to_payload()
    envelope = normalized.to_proto(device)

    assert payload["schema_version"] == 1
    assert payload["tenant_id"] == 7
    assert envelope.observed_at.ToDatetime().isoformat() == "2026-01-02T01:04:05"
    assert envelope.timestamp_source == device_pb2.DEVICE_REPORTED
    assert envelope.trace_id == "trace-1"


def test_telemetry_envelope_rejects_mismatched_registered_device_context():
    telemetry = DeviceTelemetry.from_message(
        DeviceContext("sensor-01", 7, None, "sensor", "temperature", "online"),
        {"value": 21.5, "unit": "C"},
    )

    with pytest.raises(TelemetryValidationError, match="identity"):
        telemetry.to_proto(
            DeviceContext("sensor-01", 8, None, "sensor", "temperature", "online")
        )


def test_missing_device_timestamp_is_labeled_as_gateway_received():
    telemetry = DeviceTelemetry.from_message(
        DeviceContext("sensor-01", 7, None, "sensor", "humidity", "online"),
        {"value": 42, "unit": "%"},
    )

    assert telemetry.timestamp_source == "gateway_received"
    assert telemetry.to_payload()["timestamp_source"] == "gateway_received"


def test_canonical_telemetry_accepts_protobuf_json_and_preserves_gateway_timestamp_source():
    device = DeviceContext("sensor-01", 7, 3, "sensor", "temperature", "online")
    telemetry = DeviceTelemetry.from_message(
        device,
        {
            "schemaVersion": 1,
            "device": {
                "deviceId": "sensor-01",
                "tenantId": 7,
                "zoneId": 3,
                "kind": "sensor",
                "deviceType": "temperature",
            },
            "metric": "temperature",
            "value": 21.5,
            "unit": "C",
            "timestampSource": "GATEWAY_RECEIVED",
            "correlationId": "corr-1",
            "traceId": "trace-1",
        },
    )

    assert telemetry.timestamp_source == "gateway_received"
    assert telemetry.zone_id == 3
    assert telemetry.correlation_id == "corr-1"
    assert telemetry.to_proto(device).timestamp_source == device_pb2.GATEWAY_RECEIVED


@pytest.mark.parametrize(
    "identity",
    [
        {"deviceId": "another-device", "tenantId": 7, "kind": "sensor", "deviceType": "temperature"},
        {"deviceId": "sensor-01", "tenantId": 8, "kind": "sensor", "deviceType": "temperature"},
        {"deviceId": "sensor-01", "tenantId": 7, "kind": "actuator", "deviceType": "temperature"},
    ],
)
def test_canonical_telemetry_rejects_identity_claims_not_matching_registered_device(identity):
    with pytest.raises(TelemetryValidationError, match="does not match"):
        DeviceTelemetry.from_message(
            DeviceContext("sensor-01", 7, None, "sensor", "temperature", "online"),
            {
                "schemaVersion": 1,
                "device": identity,
                "metric": "temperature",
                "value": 21.5,
                "unit": "C",
                "timestampSource": "GATEWAY_RECEIVED",
            },
        )


def test_canonical_telemetry_rejects_unknown_versions_invalid_sources_and_boolean_values():
    device = DeviceContext("sensor-01", 7, None, "sensor", "temperature", "online")
    payload = {
        "schema_version": 1,
        "device": {
            "device_id": "sensor-01",
            "tenant_id": 7,
            "kind": "sensor",
            "device_type": "temperature",
        },
        "metric": "temperature",
        "value": 21.5,
        "unit": "C",
        "timestamp_source": "GATEWAY_RECEIVED",
    }

    with pytest.raises(TelemetryValidationError, match="schema_version"):
        DeviceTelemetry.from_message(device, {**payload, "schema_version": 2})
    with pytest.raises(TelemetryValidationError, match="timestamp_source"):
        DeviceTelemetry.from_message(device, {**payload, "timestamp_source": "UNSPECIFIED"})
    with pytest.raises(TelemetryValidationError, match="numeric"):
        DeviceTelemetry.from_message(device, {**payload, "value": True})


def test_command_envelope_has_idempotency_and_trace_context():
    command = DeviceCommand.create(
        DeviceContext("pump-01", 7, 3, "actuator", "pump", "online"),
        "start",
        {"flow": 12},
        correlation_id="correlation-1",
        trace_id="trace-1",
    )

    payload = command.to_payload()
    envelope = command.to_proto()

    assert payload["idempotency_key"] == payload["command_id"]
    assert envelope.correlation_id == "correlation-1"
    assert envelope.trace_id == "trace-1"
    assert envelope.issued_at.ToDatetime().tzinfo is None


def test_command_acknowledgement_uses_confirmed_delivery_contract():
    acknowledgement = CommandAcknowledgement(
        command_id="cmd-1",
        device_id="pump-01",
        adapter_type="mqtt",
        accepted=True,
        confirmed=False,
        message="Published to broker; device acknowledgement is not implied",
        acknowledged_at="2026-01-02T03:04:05+00:00",
    )

    message = acknowledgement.to_proto()

    assert message.schema_version == 1
    assert message.accepted is True
    assert message.confirmed is False
    assert message.command_id == "cmd-1"
