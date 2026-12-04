"""Transport-neutral contracts and adapters for simulated and physical devices."""
from __future__ import annotations

import json
import math
from ipaddress import ip_address
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import RLock
from typing import Any, Callable, Mapping, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

from ai.protos import device_pb2
from backend.config import settings
from google.protobuf.json_format import ParseDict

SUPPORTED_ADAPTER_TYPES = frozenset({"simulation", "mqtt", "rest", "serial", "grpc"})


class AdapterError(RuntimeError):
    """Base error for adapter dispatch and protocol failures."""


class AdapterUnavailableError(AdapterError):
    """Raised when a device selects a transport with no configured driver."""


class AdapterCommandError(AdapterError):
    """Raised when a configured transport cannot deliver a command."""


class TelemetryValidationError(ValueError):
    """Raised when a transport message does not match the canonical schema."""


@dataclass(frozen=True)
class DeviceContext:
    device_id: str
    tenant_id: int
    zone_id: int | None
    kind: str
    device_type: str
    status: str


@dataclass(frozen=True)
class DeviceCommand:
    command_id: str
    device_id: str
    tenant_id: int
    zone_id: int | None
    name: str
    parameters: Mapping[str, Any]
    issued_at: str
    idempotency_key: str | None = None
    correlation_id: str | None = None
    trace_id: str | None = None
    device_kind: str = "unknown"
    device_type: str = "unknown"

    @classmethod
    def create(
        cls,
        device: DeviceContext,
        name: str,
        parameters: Mapping[str, Any],
        *,
        correlation_id: str | None = None,
        trace_id: str | None = None,
    ) -> "DeviceCommand":
        command_id = str(uuid4())
        return cls(
            command_id=command_id,
            device_id=device.device_id,
            tenant_id=device.tenant_id,
            zone_id=device.zone_id,
            name=name,
            parameters=dict(parameters),
            issued_at=datetime.now(timezone.utc).isoformat(),
            idempotency_key=command_id,
            correlation_id=correlation_id or command_id,
            trace_id=trace_id,
            device_kind=device.kind,
            device_type=device.device_type,
        )

    def to_proto(self) -> device_pb2.CommandEnvelope:
        message = device_pb2.CommandEnvelope(
            schema_version=1,
            device=device_pb2.DeviceIdentity(
                device_id=self.device_id,
                tenant_id=self.tenant_id,
                kind=self.device_kind,
                device_type=self.device_type,
            ),
            command_id=self.command_id,
            idempotency_key=self.idempotency_key or self.command_id,
            command=self.name,
            correlation_id=self.correlation_id or self.command_id,
            trace_id=self.trace_id or "",
        )
        if self.zone_id is not None:
            message.device.zone_id = self.zone_id
        message.issued_at.FromDatetime(datetime.fromisoformat(self.issued_at))
        ParseDict(dict(self.parameters), message.parameters)
        return message

    def to_payload(self) -> dict[str, Any]:
        return {
            "schema": "aegis.device-command.v1",
            "schema_version": 1,
            "command_id": self.command_id,
            "idempotency_key": self.idempotency_key or self.command_id,
            "correlation_id": self.correlation_id or self.command_id,
            "trace_id": self.trace_id,
            "device_id": self.device_id,
            "tenant_id": self.tenant_id,
            "zone_id": self.zone_id,
            "command": self.name,
            "parameters": dict(self.parameters),
            "issued_at": self.issued_at,
        }


@dataclass(frozen=True)
class DeviceTelemetry:
    device_id: str
    tenant_id: int
    zone_id: int | None
    sensor_type: str
    value: float
    unit: str
    sampled_at: datetime
    timestamp_source: str = "device_reported"
    correlation_id: str | None = None
    trace_id: str | None = None

    def to_proto(self, device: DeviceContext) -> device_pb2.TelemetryEnvelope:
        if (
            self.device_id != device.device_id
            or self.tenant_id != device.tenant_id
            or self.zone_id != device.zone_id
        ):
            raise TelemetryValidationError(
                "Telemetry identity does not match the device used to build its envelope"
            )
        message = device_pb2.TelemetryEnvelope(
            schema_version=1,
            device=device_pb2.DeviceIdentity(
                device_id=self.device_id,
                tenant_id=self.tenant_id,
                kind=device.kind,
                device_type=device.device_type,
            ),
            metric=self.sensor_type,
            value=self.value,
            unit=self.unit,
            timestamp_source=(
                device_pb2.DEVICE_REPORTED
                if self.timestamp_source == "device_reported"
                else device_pb2.GATEWAY_RECEIVED
            ),
            correlation_id=self.correlation_id or "",
            trace_id=self.trace_id or "",
        )
        if self.zone_id is not None:
            message.device.zone_id = self.zone_id
        message.observed_at.FromDatetime(self.sampled_at)
        return message

    @classmethod
    def from_message(
        cls, device: DeviceContext, payload: Mapping[str, Any]
    ) -> "DeviceTelemetry":
        canonical = "device" in payload
        if canonical:
            schema_version = payload.get("schema_version", payload.get("schemaVersion"))
            if type(schema_version) is not int or schema_version != 1:
                raise TelemetryValidationError("Unsupported telemetry schema_version")
            identity = payload.get("device")
            if not isinstance(identity, Mapping):
                raise TelemetryValidationError("Canonical telemetry requires a device identity")
            def identity_field(name: str) -> Any:
                camel_name = name.split("_")[0] + "".join(
                    part.title() for part in name.split("_")[1:]
                )
                return identity.get(name, identity.get(camel_name))

            for field, expected in (
                ("device_id", device.device_id),
                ("tenant_id", device.tenant_id),
                ("kind", device.kind),
                ("device_type", device.device_type),
            ):
                actual = identity_field(field)
                if actual is None or str(actual) != str(expected):
                    raise TelemetryValidationError(
                        f"Telemetry device.{field} does not match its registered device"
                    )
            identity_zone_id = identity_field("zone_id")
            if identity_zone_id is not None and identity_zone_id != device.zone_id:
                raise TelemetryValidationError(
                    "Telemetry device.zone_id does not match its registered device"
                )

            source = payload.get("timestamp_source", payload.get("timestampSource"))
            if source not in {"DEVICE_REPORTED", "GATEWAY_RECEIVED"}:
                raise TelemetryValidationError("Unsupported telemetry timestamp_source")
            observed_at = payload.get("observed_at", payload.get("observedAt"))
            if source == "DEVICE_REPORTED" and observed_at is None:
                raise TelemetryValidationError(
                    "DEVICE_REPORTED telemetry requires observed_at"
                )
            metric = payload.get("metric")
            unit = payload.get("unit")
            if not isinstance(metric, str) or not metric.strip():
                raise TelemetryValidationError("Canonical telemetry requires a non-empty metric")
            if not isinstance(unit, str) or not unit.strip():
                raise TelemetryValidationError("Canonical telemetry requires a non-empty unit")
            payload = {
                "device_id": identity_field("device_id"),
                "tenant_id": identity_field("tenant_id"),
                "zone_id": identity_zone_id if identity_zone_id is not None else device.zone_id,
                "value": payload.get("value"),
                "unit": unit,
                "sensor_type": metric,
                "sampled_at": observed_at,
                "timestamp_source": source,
                "correlation_id": payload.get("correlation_id", payload.get("correlationId")),
                "trace_id": payload.get("trace_id", payload.get("traceId")),
            }

        message_device_id = payload.get("device_id", device.device_id)
        if str(message_device_id) != device.device_id:
            raise TelemetryValidationError("Telemetry device_id does not match its registered device")

        message_tenant_id = payload.get("tenant_id", device.tenant_id)
        try:
            tenant_id = int(message_tenant_id)
        except (TypeError, ValueError) as exc:
            raise TelemetryValidationError("Telemetry tenant_id must be an integer") from exc
        if tenant_id != device.tenant_id:
            raise TelemetryValidationError("Telemetry tenant_id does not match its registered device")

        if isinstance(payload.get("value"), bool):
            raise TelemetryValidationError("Telemetry value must be numeric")
        try:
            value = float(payload["value"])
        except (KeyError, TypeError, ValueError) as exc:
            raise TelemetryValidationError("Telemetry value must be numeric") from exc
        if not math.isfinite(value):
            raise TelemetryValidationError("Telemetry value must be finite")

        raw_timestamp = payload.get("sampled_at", payload.get("timestamp"))
        if raw_timestamp is None:
            sampled_at = datetime.now(timezone.utc)
            timestamp_source = "gateway_received"
        elif isinstance(raw_timestamp, datetime):
            sampled_at = raw_timestamp
            timestamp_source = "device_reported"
        elif isinstance(raw_timestamp, str):
            try:
                sampled_at = datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00"))
            except ValueError as exc:
                raise TelemetryValidationError("Telemetry timestamp must be ISO-8601") from exc
            timestamp_source = "device_reported"
        else:
            raise TelemetryValidationError("Telemetry timestamp must be ISO-8601")
        if sampled_at.tzinfo is None:
            sampled_at = sampled_at.replace(tzinfo=timezone.utc)
        sampled_at = sampled_at.astimezone(timezone.utc)

        sensor_type = str(payload.get("sensor_type") or device.device_type).strip()
        unit = str(payload.get("unit") or "raw").strip()
        if not sensor_type or not unit:
            raise TelemetryValidationError("Telemetry sensor_type and unit must not be empty")

        raw_zone_id = payload.get("zone_id", device.zone_id)
        try:
            zone_id = int(raw_zone_id) if raw_zone_id is not None else None
        except (TypeError, ValueError) as exc:
            raise TelemetryValidationError("Telemetry zone_id must be an integer") from exc
        if zone_id != device.zone_id:
            raise TelemetryValidationError("Telemetry zone_id does not match its registered device")

        return cls(
            device_id=device.device_id,
            tenant_id=device.tenant_id,
            zone_id=device.zone_id,
            sensor_type=sensor_type,
            value=value,
            unit=unit,
            sampled_at=sampled_at,
            timestamp_source=(
                "device_reported"
                if payload.get("timestamp_source") == "DEVICE_REPORTED"
                else "gateway_received"
                if payload.get("timestamp_source") == "GATEWAY_RECEIVED"
                else timestamp_source
            ),
            correlation_id=payload.get("correlation_id"),
            trace_id=payload.get("trace_id"),
        )

    def to_payload(self) -> dict[str, Any]:
        return {
            "schema": "aegis.device-telemetry.v1",
            "schema_version": 1,
            "device_id": self.device_id,
            "tenant_id": self.tenant_id,
            "zone_id": self.zone_id,
            "sensor_type": self.sensor_type,
            "value": self.value,
            "unit": self.unit,
            "sampled_at": self.sampled_at.isoformat(),
            "timestamp_source": self.timestamp_source,
            "correlation_id": self.correlation_id,
            "trace_id": self.trace_id,
        }


@dataclass(frozen=True)
class CommandAcknowledgement:
    command_id: str
    device_id: str
    adapter_type: str
    accepted: bool
    confirmed: bool
    message: str
    acknowledged_at: str
    state: str | None = None

    def to_proto(self) -> device_pb2.CommandAcknowledgement:
        message = device_pb2.CommandAcknowledgement(
            schema_version=1,
            command_id=self.command_id,
            device_id=self.device_id,
            accepted=self.accepted,
            confirmed=self.confirmed,
            state=self.state or "",
            message=self.message,
        )
        message.acknowledged_at.FromDatetime(
            datetime.fromisoformat(self.acknowledged_at)
        )
        return message

    def to_payload(self) -> dict[str, Any]:
        payload = {
            "command_id": self.command_id,
            "device_id": self.device_id,
            "adapter_type": self.adapter_type,
            "accepted": self.accepted,
            "confirmed": self.confirmed,
            "message": self.message,
            "acknowledged_at": self.acknowledged_at,
        }
        if self.state is not None:
            payload["state"] = self.state
        return payload


class DeviceAdapter(Protocol):
    adapter_type: str

    def execute(self, command: DeviceCommand) -> CommandAcknowledgement: ...

    def normalize_telemetry(
        self, device: DeviceContext, payload: Mapping[str, Any]
    ) -> DeviceTelemetry: ...


class _AdapterBase:
    adapter_type: str

    def normalize_telemetry(
        self, device: DeviceContext, payload: Mapping[str, Any]
    ) -> DeviceTelemetry:
        return DeviceTelemetry.from_message(device, payload)

    def _acknowledgement(
        self, command: DeviceCommand, accepted: bool, confirmed: bool, message: str
    ) -> CommandAcknowledgement:
        return CommandAcknowledgement(
            command_id=command.command_id,
            device_id=command.device_id,
            adapter_type=self.adapter_type,
            accepted=accepted,
            confirmed=confirmed,
            message=message,
            acknowledged_at=datetime.now(timezone.utc).isoformat(),
        )


class SimulationAdapter(_AdapterBase):
    adapter_type = "simulation"

    def execute(self, command: DeviceCommand) -> CommandAcknowledgement:
        return self._acknowledgement(
            command, accepted=True, confirmed=True, message="Applied by the Aegis software simulator"
        )


class MqttAdapter(_AdapterBase):
    """MQTT publisher adapter; the injected client owns TLS and broker credentials."""

    adapter_type = "mqtt"

    def __init__(
        self,
        publish: Callable[..., Any],
        topic_for_device: Callable[[str], str],
        qos: int = 1,
    ) -> None:
        self._publish = publish
        self._topic_for_device = topic_for_device
        self._qos = qos

    def execute(self, command: DeviceCommand) -> CommandAcknowledgement:
        payload = json.dumps(command.to_payload(), sort_keys=True)
        try:
            result = self._publish(self._topic_for_device(command.device_id), payload, qos=self._qos)
        except Exception as exc:
            raise AdapterCommandError("MQTT command publish failed") from exc
        return self._acknowledgement(
            command,
            accepted=True,
            confirmed=bool(getattr(result, "device_acknowledged", False)),
            message="Published to MQTT broker; device acknowledgement is not implied",
        )


class RestAdapter(_AdapterBase):
    """REST command adapter; endpoint lookup and authentication stay outside the model."""

    adapter_type = "rest"

    def __init__(
        self,
        post: Callable[..., Any],
        endpoint_for_device: Callable[[str], str],
        timeout_seconds: float = 5.0,
    ) -> None:
        self._post = post
        self._endpoint_for_device = endpoint_for_device
        self._timeout_seconds = timeout_seconds

    def execute(self, command: DeviceCommand) -> CommandAcknowledgement:
        try:
            response = self._post(
                self._endpoint_for_device(command.device_id),
                json=command.to_payload(),
                timeout=self._timeout_seconds,
            )
            response.raise_for_status()
            response_body = response.json() if callable(getattr(response, "json", None)) else {}
        except Exception as exc:
            raise AdapterCommandError("REST command request failed") from exc
        if not isinstance(response_body, Mapping):
            response_body = {}
        accepted = response_body.get("accepted", True) is True
        confirmed = response_body.get("confirmed", response_body.get("acknowledged", False)) is True
        return self._acknowledgement(
            command, accepted, confirmed,
            str(response_body.get("message") or "REST endpoint accepted the command request"),
        )


class SerialAdapter(_AdapterBase):
    """Serial command adapter; port ownership and operating-system setup are injected."""

    adapter_type = "serial"

    def __init__(self, writer_for_device: Callable[[str], Any]) -> None:
        self._writer_for_device = writer_for_device

    def execute(self, command: DeviceCommand) -> CommandAcknowledgement:
        writer = self._writer_for_device(command.device_id)
        frame = (json.dumps(command.to_payload(), sort_keys=True) + "\n").encode("utf-8")
        try:
            written = writer.write(frame)
            flush = getattr(writer, "flush", None)
            if callable(flush):
                flush()
        except Exception as exc:
            raise AdapterCommandError("Serial command write failed") from exc
        if written is not None and written != len(frame):
            raise AdapterCommandError("Serial transport wrote an incomplete command frame")
        return self._acknowledgement(
            command, True, False, "Written to serial transport; device acknowledgement is not implied"
        )


class ArduinoGatewayAdapter(_AdapterBase):
    """Deliver the single-device LED pilot command through its loopback gateway."""

    adapter_type = "serial"

    def __init__(
        self,
        gateway_url: str,
        token: str,
        expected_device_id: str,
        timeout_seconds: float = 4.0,
        post_json: Callable[[str, dict[str, Any], str, float], Mapping[str, Any]] | None = None,
    ) -> None:
        parsed_url = urlparse(gateway_url)
        hostname = parsed_url.hostname or ""
        try:
            is_loopback = ip_address(hostname).is_loopback
        except ValueError:
            is_loopback = hostname.lower() == "localhost"
        if parsed_url.scheme != "http" or not is_loopback:
            raise ValueError("Arduino pilot gateway must use HTTP on this computer's loopback interface")
        if not token or len(token) < 32:
            raise ValueError("Arduino pilot gateway token must contain at least 32 characters")
        if not expected_device_id:
            raise ValueError("Arduino pilot device ID must not be empty")
        self._gateway_url = gateway_url.rstrip("/") + "/commands"
        self._token = token
        self._expected_device_id = expected_device_id
        self._timeout_seconds = timeout_seconds
        self._post_json = post_json or self._http_post_json

    @staticmethod
    def _http_post_json(
        url: str, payload: dict[str, Any], token: str, timeout_seconds: float
    ) -> Mapping[str, Any]:
        request = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            try:
                error_body = json.loads(exc.read().decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                error_body = {}
            detail = error_body.get("detail") if isinstance(error_body, Mapping) else None
            if isinstance(detail, str) and detail:
                raise AdapterCommandError(
                    f"Arduino gateway rejected the command (HTTP {exc.code}): {detail}"
                ) from exc
            raise AdapterCommandError(
                f"Arduino gateway rejected the command (HTTP {exc.code})"
            ) from exc
        except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise AdapterCommandError("Arduino gateway could not deliver the command") from exc
        if not isinstance(result, Mapping):
            raise AdapterCommandError("Arduino gateway returned an invalid response")
        return result

    def execute(self, command: DeviceCommand) -> CommandAcknowledgement:
        if command.device_id != self._expected_device_id:
            raise AdapterCommandError("This gateway is configured for a different physical device")
        command_name = command.name.lower()
        if command_name not in {"on", "off"}:
            raise AdapterCommandError("Arduino LED gateway accepts only on and off commands")
        if command.parameters:
            raise AdapterCommandError("Arduino LED gateway does not accept command parameters")

        result = self._post_json(
            self._gateway_url,
            command.to_payload(),
            self._token,
            self._timeout_seconds,
        )
        expected_state = "ON" if command_name == "on" else "OFF"
        if (
            result.get("accepted") is not True
            or result.get("confirmed") is not True
            or result.get("command_id") != command.command_id
            or result.get("device_id") != command.device_id
            or result.get("state") != expected_state
        ):
            raise AdapterCommandError("Arduino gateway did not confirm the requested LED state")
        return CommandAcknowledgement(
            command_id=command.command_id,
            device_id=command.device_id,
            adapter_type=self.adapter_type,
            accepted=True,
            confirmed=True,
            message=f"Arduino confirmed LED_{expected_state}",
            acknowledged_at=datetime.now(timezone.utc).isoformat(),
            state=expected_state,
        )


class GrpcAdapter(_AdapterBase):
    """gRPC command adapter; generated stubs and request construction are injected."""

    adapter_type = "grpc"

    def __init__(
        self,
        call_for_device: Callable[[str], Callable[[Any], Any]],
        request_factory: Callable[[dict[str, Any]], Any] = lambda payload: payload,
    ) -> None:
        self._call_for_device = call_for_device
        self._request_factory = request_factory

    def execute(self, command: DeviceCommand) -> CommandAcknowledgement:
        try:
            response = self._call_for_device(command.device_id)(
                self._request_factory(command.to_payload())
            )
        except Exception as exc:
            raise AdapterCommandError("gRPC command call failed") from exc
        if (
            getattr(response, "command_id", None) != command.command_id
            or getattr(response, "device_id", None) != command.device_id
        ):
            raise AdapterCommandError("gRPC acknowledgement identity does not match the command")
        accepted = getattr(response, "accepted", False) is True
        confirmed = getattr(response, "confirmed", getattr(response, "acknowledged", False)) is True
        message = getattr(response, "message", "gRPC endpoint returned a command acknowledgement")
        return self._acknowledgement(command, accepted, confirmed, str(message))


class AdapterRegistry:
    def __init__(self) -> None:
        self._lock = RLock()
        self._adapters: dict[str, DeviceAdapter] = {}
        self.register(SimulationAdapter())

    def register(self, adapter: DeviceAdapter) -> None:
        adapter_type = getattr(adapter, "adapter_type", None)
        if adapter_type not in SUPPORTED_ADAPTER_TYPES:
            raise ValueError(f"Unsupported adapter type: {adapter_type!r}")
        if not callable(getattr(adapter, "execute", None)) or not callable(
            getattr(adapter, "normalize_telemetry", None)
        ):
            raise TypeError("Device adapters must implement execute and normalize_telemetry")
        with self._lock:
            self._adapters[adapter_type] = adapter

    def get(self, adapter_type: str) -> DeviceAdapter:
        with self._lock:
            adapter = self._adapters.get(adapter_type)
        if adapter is None:
            raise AdapterUnavailableError(
                f"The {adapter_type!r} adapter is not configured in this backend process"
            )
        return adapter

    def available_adapter_types(self) -> list[str]:
        with self._lock:
            return sorted(self._adapters)


adapter_registry = AdapterRegistry()


def device_context(device: Any) -> DeviceContext:
    return DeviceContext(
        device_id=str(device.device_id),
        tenant_id=int(device.tenant_id),
        zone_id=int(device.zone_id) if device.zone_id is not None else None,
        kind=str(device.kind),
        device_type=str(device.device_type),
        status=str(device.status),
    )


def dispatch_command(
    device: Any, command_name: str, parameters: Mapping[str, Any]
) -> tuple[DeviceCommand, CommandAcknowledgement]:
    adapter_type = str(device.adapter_type)
    if adapter_type != "simulation":
        if not settings.physical_control_enabled:
            raise AdapterUnavailableError(
                "Physical device control is disabled in this deployment"
            )
        if getattr(device, "commissioned", False) is not True:
            raise AdapterUnavailableError("Physical device is not commissioned")
        if getattr(device, "simulation_enabled", False) is True:
            raise AdapterUnavailableError(
                "A physical adapter device cannot be marked simulation-enabled"
            )
    command = DeviceCommand.create(device_context(device), command_name, parameters)
    adapter = adapter_registry.get(adapter_type)
    acknowledgement = adapter.execute(command)
    if (
        acknowledgement.command_id != command.command_id
        or acknowledgement.device_id != command.device_id
    ):
        raise AdapterCommandError("Command acknowledgement identity does not match the command")
    if not acknowledgement.accepted:
        raise AdapterCommandError(acknowledgement.message or "Device rejected the command")
    return command, acknowledgement
