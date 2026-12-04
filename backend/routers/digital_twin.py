"""Tenant-scoped virtual device APIs for the Day 74 simulation foundation."""
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from backend.audit_utils import record_actor_audit_event
from backend.config import settings

from backend import realtime
from backend.database import SessionLocal, Zone
from backend.dependencies import get_current_user, has_permission
from backend.models.digital_twin import DigitalTwinDevice
from backend.models.safety import RecommendationFeedback
from backend.services import digital_twin
from backend.services.automation_scheduler import check_safety_for_tenant
from backend.services.device_safety import (
    DEVICE_CONTROL_COMMANDS,
    command_audit_details,
    command_block_reason,
    command_requires_confirmation,
    reserve_command_slot,
)
from backend.device_adapters import (
    AdapterCommandError,
    AdapterUnavailableError,
    TelemetryValidationError,
    SUPPORTED_ADAPTER_TYPES,
    adapter_registry,
    device_context,
    dispatch_command,
)

router = APIRouter(prefix="/api/v1/digital-twin", tags=["digital-twin"])
CONTROL_COMMANDS = DEVICE_CONTROL_COMMANDS
SCENE_MODEL_KINDS = {
    "procedural": {"sensor", "robot", "actuator"},
    "service-truck": {"robot"},
    "utility-vehicle": {"robot"},
    "polyhaven-covered-car": {"robot"},
    "polyhaven-security-camera-01": {"sensor"},
    "polyhaven-security-camera-02": {"sensor"},
    "polyhaven-retro-multimeter": {"sensor"},
    "polyhaven-exterior-aircon-unit": {"actuator"},
    "polyhaven-portable-generator": {"actuator"},
    "polyhaven-ceiling-fan": {"actuator"},
    "polyhaven-modular-industrial-pipes": {"actuator"},
    "equipment-crate": {"actuator"},
}
SPATIAL_AXES = {"x", "y", "z"}


def _validate_spatial_vector(value, field_name: str):
    if value is None:
        return value
    if set(value) != SPATIAL_AXES or not all(math.isfinite(axis) for axis in value.values()):
        raise ValueError(f"{field_name} must contain finite x, y, and z values")
    if field_name == "position" and any(abs(axis) > 1_000_000 for axis in value.values()):
        raise ValueError("position coordinates must be within +/- 1,000,000")
    if field_name == "orientation" and any(abs(axis) > 36_000 for axis in value.values()):
        raise ValueError("orientation angles must be within +/- 36,000 degrees")
    return value


class DeviceCreate(BaseModel):
    device_id: str
    name: str
    kind: str
    device_type: str
    adapter_type: str = "simulation"
    zone_id: int | None = None
    position: Dict[str, float] | None = None
    orientation: Dict[str, float] = {"x": 0.0, "y": 0.0, "z": 0.0}
    spatial_status: Literal["inferred", "surveyed"] = "inferred"
    coordinate_system: str | None = None
    length_unit: str = "m"
    state: Dict[str, Any] = {}
    interlocked: bool = False
    interlock_reason: str | None = Field(default=None, max_length=500)
    scene_model: Literal[
        "procedural",
        "service-truck",
        "utility-vehicle",
        "polyhaven-covered-car",
        "polyhaven-security-camera-01",
        "polyhaven-security-camera-02",
        "polyhaven-retro-multimeter",
        "polyhaven-exterior-aircon-unit",
        "polyhaven-portable-generator",
        "polyhaven-ceiling-fan",
        "polyhaven-modular-industrial-pipes",
        "equipment-crate",
    ] = "procedural"
    control_mode: str = "automation"
    automation_policy: Dict[str, Any] = {}

    @field_validator("position")
    @classmethod
    def validate_position(cls, value):
        return _validate_spatial_vector(value, "position")

    @field_validator("orientation")
    @classmethod
    def validate_orientation(cls, value):
        return _validate_spatial_vector(value, "orientation")

class DeviceControl(BaseModel):
    command: str
    parameters: Dict[str, Any] = {}
    confirmed: bool = False


class DeviceInterlock(BaseModel):
    active: bool
    reason: str | None = Field(default=None, max_length=500)


class SimulationReadingUpdate(BaseModel):
    expected_last_updated: datetime | None = None
    value: float
    unit: str = Field(min_length=1, max_length=50)

    @field_validator("value")
    @classmethod
    def validate_value(cls, value):
        if not math.isfinite(value):
            raise ValueError("Simulation reading must be finite")
        return value

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, value):
        if not value.strip():
            raise ValueError("Simulation reading unit must not be empty")
        return value


class RecommendationFeedbackCreate(BaseModel):
    action: Literal["accept", "reject", "defer"]
    reason: str | None = Field(default=None, max_length=1000)
    consent_to_evaluation: bool = False
    correction_of_id: int | None = Field(default=None, ge=1)


class DeviceUpdate(BaseModel):
    expected_last_updated: datetime | None = None
    name: str | None = None
    kind: str | None = None
    device_type: str | None = None
    zone_id: int | None = None
    status: str | None = None
    adapter_type: str | None = None
    position_configured: bool | None = None
    position: Dict[str, float] | None = None
    orientation: Dict[str, float] | None = None
    spatial_status: Literal["inferred", "surveyed"] | None = None
    coordinate_system: str | None = None
    length_unit: str | None = None
    state: Dict[str, Any] | None = None
    simulation_enabled: bool | None = None
    control_mode: str | None = None
    automation_policy: Dict[str, Any] | None = None
    scene_model: Literal[
        "procedural",
        "service-truck",
        "utility-vehicle",
        "polyhaven-covered-car",
        "polyhaven-security-camera-01",
        "polyhaven-security-camera-02",
        "polyhaven-retro-multimeter",
        "polyhaven-exterior-aircon-unit",
        "polyhaven-portable-generator",
        "polyhaven-ceiling-fan",
        "polyhaven-modular-industrial-pipes",
        "equipment-crate",
    ] | None = None

    @field_validator("position")
    @classmethod
    def validate_position(cls, value):
        return _validate_spatial_vector(value, "position")

    @field_validator("orientation")
    @classmethod
    def validate_orientation(cls, value):
        return _validate_spatial_vector(value, "orientation")

class RobotHeartbeat(BaseModel):
    status: Literal["online", "warning", "offline", "error", "maintenance"]
    position: Dict[str, float]
    activity: Literal["stationary", "moving", "patrolling", "working", "charging", "stopped"] | None = None
    battery_percent: float | None = Field(default=None, ge=0, le=100)
    observed_at: datetime | None = None

    @field_validator("position")
    @classmethod
    def validate_position(cls, value):
        return _validate_spatial_vector(value, "position")


def _snapshot(device: DigitalTwinDevice) -> dict:
    state = dict(device.state or {})
    state["interlocked"] = bool(device.interlocked)
    if device.interlock_reason:
        state["interlock_reason"] = device.interlock_reason
    else:
        state.pop("interlock_reason", None)
    return {
        "id": device.id,
        "device_id": device.device_id,
        "tenant_id": device.tenant_id,
        "zone_id": device.zone_id,
        "name": device.name,
        "kind": device.kind,
        "device_type": device.device_type,
        "status": device.status,
        "adapter_type": device.adapter_type,
        "position": device.position or {},
        "position_configured": bool(device.position_configured),
        "orientation": device.orientation or {"x": 0.0, "y": 0.0, "z": 0.0},
        "spatial_status": device.spatial_status or "inferred",
        "coordinate_system": device.coordinate_system,
        "length_unit": device.length_unit or "m",
        "state": state,
        "interlocked": bool(device.interlocked),
        "interlock_reason": device.interlock_reason,
        "interlock_updated_at": device.interlock_updated_at.isoformat() if device.interlock_updated_at else None,
        "commissioned": bool(device.commissioned),
        "scene_model": device.scene_model or "procedural",
        "simulation_enabled": device.simulation_enabled,
        "control_mode": device.control_mode,
        "automation_policy": device.automation_policy or {},
        "last_updated": device.last_updated.isoformat() if device.last_updated else None,
    }


def _timestamps_match(current: datetime | None, expected: datetime | None) -> bool:
    if current is None or expected is None:
        return current is expected
    current_utc = current.replace(tzinfo=timezone.utc) if current.tzinfo is None else current.astimezone(timezone.utc)
    expected_utc = expected.replace(tzinfo=timezone.utc) if expected.tzinfo is None else expected.astimezone(timezone.utc)
    return current_utc == expected_utc


def _next_revision(current: datetime | None) -> datetime:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if current is not None and now <= current:
        return current + timedelta(microseconds=1)
    return now


def _tenant_recommendations(db, tenant_id: int) -> list[dict]:
    devices = db.query(DigitalTwinDevice).filter(
        DigitalTwinDevice.tenant_id == tenant_id
    ).all()
    return (
        digital_twin.build_predictive_recommendations(devices)
        + digital_twin.build_optimization_recommendations(devices)
        + digital_twin.build_adaptation_recommendations(devices)
    )


def _recommendation_feedback_payload(feedback: RecommendationFeedback) -> dict:
    return {
        "id": feedback.id,
        "recommendation_id": feedback.recommendation_id,
        "action": feedback.action,
        "reason": feedback.reason,
        "consent_to_evaluation": feedback.consent_to_evaluation,
        "created_at": feedback.created_at.isoformat(),
        "retention_until": feedback.retention_until.isoformat(),
        "correction_of_id": feedback.correction_of_id,
    }


def _validate_spatial_provenance(status, position, coordinate_system, length_unit):
    if status == "surveyed" and (
        position is None
        or not isinstance(coordinate_system, str)
        or not coordinate_system.strip()
    ):
        raise HTTPException(
            status_code=422,
            detail="Surveyed device geometry requires position and coordinate_system",
        )
    if coordinate_system is not None and not coordinate_system.strip():
        raise HTTPException(status_code=422, detail="coordinate_system cannot be blank")
    if length_unit is not None and not length_unit.strip():
        raise HTTPException(status_code=422, detail="length_unit cannot be blank")


def _tenant_id(user) -> int:
    return int(user.tenant_id if hasattr(user, "tenant_id") else user["tenant_id"])


def _ensure_permission(user, permission: str) -> None:
    if not has_permission(user, permission):
        raise HTTPException(status_code=403, detail=f"Device operation requires {permission}")


def _validate_zone_ownership(db, tenant_id: int, zone_id: int | None) -> None:
    if zone_id is None:
        return
    zone = db.query(Zone.id).filter(
        Zone.id == zone_id,
        Zone.tenant_id == tenant_id,
    ).first()
    if zone is None:
        raise HTTPException(status_code=404, detail="Zone not found")


def _record_device_audit(db, current_user, event_type: str, device: DigitalTwinDevice, details: Dict[str, Any] | None = None) -> None:
    details = details or {}
    metadata = {
        **details,
        "action": event_type,
        "actor_user_id": current_user.get("id") if isinstance(current_user, dict) else getattr(current_user, "id", None),
        "actor_email": current_user.get("email") if isinstance(current_user, dict) else getattr(current_user, "email", None),
        "entity_type": device.kind,
        "entity_id": device.device_id,
        "device_name": device.name,
        "device_type": device.device_type,
        "adapter_type": device.adapter_type,
        "simulation_enabled": bool(device.simulation_enabled),
        "commissioned": bool(device.commissioned),
        "zone_id": device.zone_id,
        "outcome": details.get("outcome", "success"),
    }
    from backend.audit_utils import record_audit_event
    from backend.blockchain_connector import get_blockchain_connector
    record_audit_event(db, get_blockchain_connector(), _tenant_id(current_user), event_type, metadata)


def _record_command_decision(
    db,
    current_user,
    device: DigitalTwinDevice,
    request_id: str,
    command: DeviceControl,
    outcome: str,
    category: str,
    reason: str,
    rule_id: int | None = None,
) -> None:
    details = command_audit_details(
        db,
        _tenant_id(current_user),
        command_id=request_id,
        command=command.command,
        parameters=command.parameters,
        decision=outcome,
        category=category,
        reason=reason,
        confirmation_required=command_requires_confirmation(device, command.command),
        operator_confirmed=command.confirmed,
        rule_id=rule_id,
    )
    details.update({"request_id": request_id, "outcome": outcome})
    _record_device_audit(
        db,
        current_user,
        "device_command_blocked" if outcome == "blocked" else "device_command_failed",
        device,
        details,
    )
    db.commit()


@router.get("/devices")
def list_devices(current_user=Depends(get_current_user)) -> List[dict]:
    with SessionLocal() as db:
        rows = db.query(DigitalTwinDevice).filter(DigitalTwinDevice.tenant_id == _tenant_id(current_user)).all()
        return [_snapshot(row) for row in rows]


@router.get("/adapters")
def list_device_adapters(current_user=Depends(get_current_user)) -> dict:
    available_adapters = adapter_registry.available_adapter_types()
    physical_adapters = [adapter for adapter in available_adapters if adapter != "simulation"]
    physical_enabled = bool(settings.physical_control_enabled and physical_adapters)
    return {
        "execution_mode": "hardware_enabled" if physical_enabled else "simulation_only",
        "physical_control_enabled": bool(settings.physical_control_enabled),
        "available_adapters": available_adapters,
        "supported_adapters": sorted(SUPPORTED_ADAPTER_TYPES),
    }


@router.get("/devices/{device_id}")
def get_device(device_id: int, current_user=Depends(get_current_user)) -> dict:
    with SessionLocal() as db:
        device = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.id == device_id,
            DigitalTwinDevice.tenant_id == _tenant_id(current_user),
        ).first()
        if not device:
            raise HTTPException(status_code=404, detail="Device not found")
        _record_device_audit(db, current_user, "device_viewed", device, {"view": "detail"})
        return _snapshot(device)


@router.get("/safety-status")
def device_safety_status(current_user=Depends(get_current_user)) -> dict:
    with SessionLocal() as db:
        blocked, reason, rule_id = check_safety_for_tenant(db, _tenant_id(current_user))
        return {
            "blocked": blocked,
            "reason": reason or None,
            "rule_id": rule_id,
        }


@router.get("/health")
def twin_health(current_user=Depends(get_current_user)) -> dict:
    with SessionLocal() as db:
        devices = db.query(DigitalTwinDevice).filter(DigitalTwinDevice.tenant_id == _tenant_id(current_user)).all()
        online = [device for device in devices if device.status == "online"]
        sensors = [device for device in devices if device.kind == "sensor"]
        actuators = [device for device in devices if device.kind == "actuator"]
        alerts = [
            device for device in sensors
            if (device.state or {}).get("reading_status") in {"warning", "critical"}
        ]
        health = 100 if not devices else round((len(online) / len(devices)) * 100)
        recommendations = digital_twin.build_predictive_recommendations(devices)
        optimization = digital_twin.build_optimization_recommendations(devices)
        adaptation = digital_twin.build_adaptation_recommendations(devices)
        recommendation_summary = digital_twin.build_recommendation_summary(recommendations, optimization, adaptation)
        alert_summary = digital_twin.build_alert_summary(devices)
        stability = digital_twin.build_stability_summary(devices)
        workflow = digital_twin.build_workflow_summary(
            recommendations,
            optimization,
            adaptation,
            health_score=health,
            alert_summary=alert_summary,
            stability=stability,
        )
        api_status = digital_twin.build_api_status(health, devices, alert_summary)
        session = digital_twin.build_session_summary(tenant_id=_tenant_id(current_user), active=True)
        interaction_summary = digital_twin.build_interaction_summary(devices)
        return {
            "status": "healthy" if health >= 80 else "degraded" if health >= 50 else "critical",
            "health_score": health,
            "devices": len(devices),
            "online": len(online),
            "sensors": len(sensors),
            "actuators": len(actuators),
            "active_actuators": sum(1 for device in actuators if (device.state or {}).get("output") == "active"),
            "alerts": len(alerts),
            "recommendations": recommendations,
            "optimization": optimization,
            "adaptation": adaptation,
            "recommendation_summary": recommendation_summary,
            "alert_summary": alert_summary,
            "stability": stability,
            "workflow": workflow,
            "api_status": api_status,
            "session": session,
            "interaction_summary": interaction_summary,
        }


@router.post("/devices")
def create_device(schema: DeviceCreate, current_user=Depends(get_current_user)) -> dict:
    _ensure_permission(current_user, "devices.manage")
    if schema.kind not in digital_twin.DEVICE_KINDS:
        raise HTTPException(status_code=422, detail="kind must be sensor, robot, or actuator")
    if schema.control_mode not in {"manual", "automation", "ai"}:
        raise HTTPException(status_code=422, detail="control_mode must be manual, automation, or ai")
    if schema.kind not in SCENE_MODEL_KINDS.get(schema.scene_model, set()):
        raise HTTPException(status_code=422, detail="The selected scene model is not supported for this device kind")
    if schema.interlocked and not (schema.interlock_reason or "").strip():
        raise HTTPException(status_code=422, detail="An active interlock requires a reason")
    _validate_spatial_provenance(
        schema.spatial_status, schema.position, schema.coordinate_system, schema.length_unit,
    )
    if schema.adapter_type not in SUPPORTED_ADAPTER_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"adapter_type must be one of {sorted(SUPPORTED_ADAPTER_TYPES)}",
        )
    if schema.adapter_type == "serial" and (
        schema.kind != "actuator" or schema.device_id != "mega-onboard-led-01"
    ):
        raise HTTPException(
            status_code=422,
            detail="The configured serial pilot supports only the mega-onboard-led-01 actuator",
        )
    with SessionLocal() as db:
        tenant_id = _tenant_id(current_user)
        _validate_zone_ownership(db, tenant_id, schema.zone_id)
        existing = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.tenant_id == tenant_id,
            DigitalTwinDevice.device_id == schema.device_id,
        ).first()
        if existing:
            raise HTTPException(status_code=409, detail="device_id already exists for this tenant")
        device_data = schema.model_dump()
        if "interlocked" in schema.state or "interlock_reason" in schema.state:
            raise HTTPException(
                status_code=422,
                detail="Set interlocks through the dedicated interlock fields, not device state",
            )
        device_data["position"] = schema.position or {"x": 0.0, "y": 0.0, "z": 0.0}
        device_data["position_configured"] = schema.position is not None
        device_data["simulation_enabled"] = schema.adapter_type == "simulation"
        device = DigitalTwinDevice(tenant_id=tenant_id, **device_data)
        db.add(device)
        _record_device_audit(db, current_user, "device_created", device, {"state": device.state or {}, "position": device.position or {}})
        db.commit()
        db.refresh(device)
        return _snapshot(device)


@router.put("/devices/{device_id}")
def update_device(
    device_id: int,
    schema: DeviceUpdate,
    current_user=Depends(get_current_user),
    background_tasks: BackgroundTasks = None,
) -> dict:
    _ensure_permission(current_user, "devices.manage")
    if schema.kind is not None and schema.kind not in digital_twin.DEVICE_KINDS:
        raise HTTPException(status_code=422, detail="kind must be sensor, robot, or actuator")
    if schema.control_mode is not None and schema.control_mode not in {"manual", "automation", "ai"}:
        raise HTTPException(status_code=422, detail="control_mode must be manual, automation, or ai")
    if schema.adapter_type is not None and schema.adapter_type not in SUPPORTED_ADAPTER_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"adapter_type must be one of {sorted(SUPPORTED_ADAPTER_TYPES)}",
        )
    with SessionLocal() as db:
        device = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.id == device_id,
            DigitalTwinDevice.tenant_id == _tenant_id(current_user),
        ).first()
        if not device:
            raise HTTPException(status_code=404, detail="Device not found")

        changes = schema.model_dump(exclude_unset=True)
        if changes.get("scene_model") is not None and changes.get("kind", device.kind) not in SCENE_MODEL_KINDS[changes["scene_model"]]:
            raise HTTPException(status_code=422, detail="The selected scene model is not supported for this device kind")
        if changes.get("kind") is not None and changes.get("scene_model", device.scene_model or "procedural") not in SCENE_MODEL_KINDS.get(changes["kind"], set()):
            raise HTTPException(status_code=422, detail="The selected scene model is not supported for this device kind")
        if isinstance(changes.get("state"), dict) and any(
            key in changes["state"] for key in ("interlocked", "interlock_reason")
        ):
            raise HTTPException(
                status_code=422,
                detail="Set interlocks through the dedicated interlock endpoint",
            )
        expected_last_updated = changes.pop("expected_last_updated", None)
        if expected_last_updated is not None and not _timestamps_match(device.last_updated, expected_last_updated):
            raise HTTPException(
                status_code=409,
                detail="Device changed since it was loaded. Refresh the scene before saving.",
            )
        if "position" in changes:
            changes["position_configured"] = True
        elif changes.get("position_configured") is True and not device.position_configured:
            raise HTTPException(
                status_code=422,
                detail="Marking a device position configured requires explicit coordinates",
            )
        if (
            "position" in changes
            or changes.get("position_configured") is False
            or ("zone_id" in changes and changes["zone_id"] != device.zone_id)
        ):
            state = dict(changes.get("state") or device.state or {})
            state.pop("simulation_origin_position", None)
            changes["state"] = state
        if (
            changes.get("spatial_status") == "surveyed"
            and (device.spatial_status or "inferred") != "surveyed"
            and "position" not in changes
        ):
            raise HTTPException(
                status_code=422,
                detail="Surveying an inferred device requires an explicitly supplied position",
            )
        _validate_spatial_provenance(
            changes.get("spatial_status", device.spatial_status or "inferred"),
            changes.get("position", device.position),
            changes.get("coordinate_system", device.coordinate_system),
            changes.get("length_unit", device.length_unit or "m"),
        )
        if changes.get("length_unit") is not None and not changes["length_unit"].strip():
            raise HTTPException(status_code=422, detail="length_unit cannot be blank")
        effective_adapter = changes.get("adapter_type", device.adapter_type)
        if effective_adapter == "serial" and (
            changes.get("kind", device.kind) != "actuator"
            or device.device_id != "mega-onboard-led-01"
        ):
            raise HTTPException(
                status_code=422,
                detail="The configured serial pilot supports only the mega-onboard-led-01 actuator",
            )
        if "adapter_type" in changes:
            expected_simulation = changes["adapter_type"] == "simulation"
            if "simulation_enabled" in changes and changes["simulation_enabled"] != expected_simulation:
                raise HTTPException(
                    status_code=422,
                    detail="simulation_enabled must be false for hardware adapters and true for simulation",
                )
            changes["simulation_enabled"] = expected_simulation
        elif changes.get("simulation_enabled") and device.adapter_type != "simulation":
            raise HTTPException(
                status_code=422,
                detail="Hardware-backed devices cannot enable software simulation",
            )
        if "zone_id" in changes:
            _validate_zone_ownership(db, _tenant_id(current_user), changes["zone_id"])
        update_values = {
            field: value
            for field, value in changes.items()
            if field == "zone_id" or value is not None
        }
        if expected_last_updated is not None:
            update_values["last_updated"] = _next_revision(device.last_updated)
            affected_rows = db.query(DigitalTwinDevice).filter(
                DigitalTwinDevice.id == device_id,
                DigitalTwinDevice.tenant_id == _tenant_id(current_user),
                DigitalTwinDevice.last_updated == device.last_updated,
            ).update(update_values, synchronize_session=False)
            if affected_rows != 1:
                db.rollback()
                raise HTTPException(
                    status_code=409,
                    detail="Device changed while saving. Refresh the scene before trying again.",
                )
            db.refresh(device)
        else:
            for field, value in update_values.items():
                setattr(device, field, value)
        _record_device_audit(db, current_user, "device_updated", device, {"changed_fields": list(changes.keys()), "changes": changes})
        db.commit()
        db.refresh(device)
        snapshot = _snapshot(device)
        if background_tasks is not None:
            background_tasks.add_task(
                realtime.emit_tenant_event,
                "digital_twin:device_update",
                snapshot,
                _tenant_id(current_user),
            )
        return snapshot


@router.post("/devices/{device_id}/heartbeat")
async def robot_heartbeat(
    device_id: int,
    heartbeat: RobotHeartbeat,
    current_user=Depends(get_current_user),
) -> dict:
    """Persist and acknowledge a tenant-scoped robot status/location report."""
    _ensure_permission(current_user, "devices.manage")
    now = datetime.now(timezone.utc)
    observed_at = heartbeat.observed_at or now
    observed_utc = observed_at.replace(tzinfo=timezone.utc) if observed_at.tzinfo is None else observed_at.astimezone(timezone.utc)
    if observed_utc > now + timedelta(seconds=5) or now - observed_utc > timedelta(seconds=30):
        raise HTTPException(status_code=422, detail="Robot heartbeat timestamp must be current")

    with SessionLocal() as db:
        device = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.id == device_id,
            DigitalTwinDevice.tenant_id == _tenant_id(current_user),
        ).first()
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")
        if device.kind != "robot":
            raise HTTPException(status_code=422, detail="Robot heartbeat requires a robot device")
        if device.last_updated is not None and observed_utc <= (
            device.last_updated.replace(tzinfo=timezone.utc)
            if device.last_updated.tzinfo is None
            else device.last_updated.astimezone(timezone.utc)
        ):
            raise HTTPException(status_code=409, detail="Robot heartbeat is older than the last device update")

        state = dict(device.state or {})
        if heartbeat.activity is not None:
            state["activity"] = heartbeat.activity
        if heartbeat.battery_percent is not None:
            state["battery_percent"] = heartbeat.battery_percent
        acknowledged_at = now.isoformat()
        state["last_status_acknowledgment"] = {
            "status": "received",
            "acknowledged_at": acknowledged_at,
            "observed_at": observed_utc.isoformat(),
        }
        device.status = heartbeat.status
        device.position = heartbeat.position
        device.position_configured = True
        device.state = state
        device.last_updated = _next_revision(device.last_updated)
        db.commit()
        db.refresh(device)
        snapshot = _snapshot(device)
        snapshot["acknowledgment"] = state["last_status_acknowledgment"]

    await realtime.emit_tenant_event(
        "digital_twin:device_update",
        snapshot,
        _tenant_id(current_user),
    )
    return {
        "acknowledged": True,
        "acknowledged_at": acknowledged_at,
        "device": snapshot,
    }


@router.put("/devices/{device_id}/interlock")
def update_device_interlock(
    device_id: int,
    schema: DeviceInterlock,
    current_user=Depends(get_current_user),
) -> dict:
    _ensure_permission(current_user, "devices.manage")
    reason = schema.reason.strip() if schema.reason else None
    if schema.active and not reason:
        raise HTTPException(status_code=422, detail="An active interlock requires a reason")
    with SessionLocal() as db:
        device = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.id == device_id,
            DigitalTwinDevice.tenant_id == _tenant_id(current_user),
        ).first()
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")

        device.interlocked = schema.active
        device.interlock_reason = reason if schema.active else None
        device.interlock_updated_at = datetime.utcnow()
        _record_device_audit(
            db,
            current_user,
            "device_interlock_activated" if schema.active else "device_interlock_cleared",
            device,
            {
                "interlocked": schema.active,
                "interlock_reason": device.interlock_reason,
                "interlock_updated_at": device.interlock_updated_at.isoformat(),
            },
        )
        db.commit()
        db.refresh(device)
        return _snapshot(device)


@router.delete("/devices/{device_id}")
def delete_device(device_id: int, current_user=Depends(get_current_user)) -> dict:
    _ensure_permission(current_user, "devices.manage")
    with SessionLocal() as db:
        device = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.id == device_id,
            DigitalTwinDevice.tenant_id == _tenant_id(current_user),
        ).first()
        if not device:
            raise HTTPException(status_code=404, detail="Device not found")
        deleted_id = device.device_id
        db.delete(device)
        _record_device_audit(db, current_user, "device_deleted", device)
        db.commit()
        return {"deleted": True, "device_id": deleted_id}


@router.post("/devices/{device_id}/control")
def control_device(
    device_id: int,
    command: DeviceControl,
    current_user=Depends(get_current_user),
    background_tasks: BackgroundTasks = None,
) -> dict:
    """Apply a manual command while retaining the device's selected control mode."""
    _ensure_permission(current_user, "devices.control")
    if command.command.lower() not in CONTROL_COMMANDS:
        raise HTTPException(status_code=422, detail="Unsupported device command")
    request_id = str(uuid4())
    with SessionLocal() as db:
        device = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.id == device_id,
            DigitalTwinDevice.tenant_id == _tenant_id(current_user),
        ).first()
        if not device:
            raise HTTPException(status_code=404, detail="Device not found")
        confirmation_required = command_requires_confirmation(device, command.command)
        safety_result = check_safety_for_tenant(db, _tenant_id(current_user))
        block = command_block_reason(
            db,
            device,
            _tenant_id(current_user),
            allowed_control_modes={"manual"},
            safety_result=safety_result,
            command=command.command.lower(),
            parameters=command.parameters,
        )
        if block:
            category, reason = block
            _record_command_decision(
                db,
                current_user,
                device,
                request_id,
                command,
                "blocked",
                category,
                reason,
                rule_id=safety_result[2] if category == "safety" else None,
            )
            status_code = 423 if category in {"interlock", "safety"} else 409
            raise HTTPException(status_code=status_code, detail=reason)

        if confirmation_required and not command.confirmed:
            reason = "Operator confirmation is required for this device command"
            _record_command_decision(
                db, current_user, device, request_id, command, "blocked", "confirmation", reason,
            )
            raise HTTPException(status_code=428, detail=reason)

        rate_block = reserve_command_slot(
            db,
            device,
            _tenant_id(current_user),
            command.command.lower(),
        )
        if rate_block:
            _record_command_decision(
                db,
                current_user,
                device,
                request_id,
                command,
                "blocked",
                rate_block[0],
                rate_block[1],
            )
            raise HTTPException(status_code=429, detail=rate_block[1])

        try:
            _, acknowledgement = dispatch_command(device, command.command.lower(), command.parameters)
        except AdapterUnavailableError as exc:
            _record_command_decision(
                db, current_user, device, request_id, command, "failed", "adapter", str(exc),
            )
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except AdapterCommandError as exc:
            _record_command_decision(
                db, current_user, device, request_id, command, "failed", "adapter", str(exc),
            )
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        state = dict(device.state or {})
        if device.adapter_type == "simulation":
            state["command"] = command.command.lower()
            state.update(command.parameters)
            state["last_command_parameters"] = dict(command.parameters)
        else:
            state["requested_command"] = command.command.lower()
            state["requested_parameters"] = command.parameters
            if acknowledgement.confirmed and acknowledgement.state in {"ON", "OFF"}:
                state["output"] = "active" if acknowledgement.state == "ON" else "idle"
                state["confirmed_at"] = acknowledgement.acknowledged_at
        state["last_command_delivery"] = acknowledgement.to_payload()
        device.state = state
        if device.adapter_type == "simulation":
            device.status = "online"
        accepted_details = command_audit_details(
            db,
            _tenant_id(current_user),
            command_id=acknowledgement.command_id or request_id,
            command=command.command,
            parameters=command.parameters,
            decision="dispatched",
            confirmation_required=confirmation_required,
            operator_confirmed=command.confirmed,
            acknowledgment=acknowledgement.to_payload(),
        )
        accepted_details.update({
            "request_id": request_id,
            "parameters": command.parameters,
            "outcome": "confirmed" if acknowledgement.confirmed else "accepted",
            "delivery": acknowledgement.to_payload(),
            "response": _snapshot(device),
        })
        _record_device_audit(
            db, current_user, "device_commanded", device, accepted_details
        )
        db.commit()
        db.refresh(device)
        snapshot = _snapshot(device)
        if background_tasks is not None:
            background_tasks.add_task(
                realtime.emit_tenant_event,
                "digital_twin:device_update",
                snapshot,
                _tenant_id(current_user),
            )
        return snapshot


@router.post("/devices/{device_id}/telemetry")
async def ingest_device_telemetry(
    device_id: int,
    payload: Dict[str, Any],
    current_user=Depends(get_current_user),
) -> dict:
    """Validate transport telemetry, then persist it through the canonical twin history."""
    with SessionLocal() as db:
        device = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.id == device_id,
            DigitalTwinDevice.tenant_id == _tenant_id(current_user),
        ).first()
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")
        try:
            adapter = adapter_registry.get(device.adapter_type)
            registered_device = device_context(device)
            telemetry = adapter.normalize_telemetry(registered_device, payload)
            if (
                telemetry.device_id != registered_device.device_id
                or telemetry.tenant_id != registered_device.tenant_id
                or telemetry.zone_id != registered_device.zone_id
            ):
                raise TelemetryValidationError(
                    "Normalized telemetry identity does not match the registered device"
                )
        except AdapterUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except TelemetryValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        if device.kind != "sensor":
            raise HTTPException(status_code=422, detail="Telemetry can only be ingested for sensor devices")
        try:
            snapshots = digital_twin.ingest_sensor_sample(
                db, device, telemetry.value, telemetry.unit, telemetry.sampled_at
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        for snapshot in snapshots:
            await realtime.emit_tenant_event(
                "digital_twin:device_update", snapshot, telemetry.tenant_id
            )
            if snapshot.get("alert"):
                await realtime.emit_tenant_event(
                    "digital_twin:alert", snapshot["alert"], telemetry.tenant_id
                )
            if snapshot.get("alert_cleared"):
                await realtime.emit_tenant_event(
                    "digital_twin:alert_cleared", snapshot["alert_cleared"], telemetry.tenant_id
                )
        return {"device": _snapshot(device), "telemetry": telemetry.to_payload()}


@router.post("/devices/{device_id}/simulation-reading")
async def update_simulation_reading(
    device_id: int,
    payload: SimulationReadingUpdate,
    current_user=Depends(get_current_user),
) -> dict:
    _ensure_permission(current_user, "devices.manage")
    with SessionLocal() as db:
        device = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.id == device_id,
            DigitalTwinDevice.tenant_id == _tenant_id(current_user),
        ).first()
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")
        if device.kind != "sensor":
            raise HTTPException(status_code=422, detail="Simulation readings can only be updated for sensors")
        if device.adapter_type != "simulation":
            raise HTTPException(status_code=422, detail="Only software-simulated sensors accept editable demo readings")
        if not _timestamps_match(device.last_updated, payload.expected_last_updated):
            raise HTTPException(
                status_code=409,
                detail="Device changed since it was loaded. Refresh the scene before saving.",
            )

        sampled_at = datetime.now(timezone.utc)
        snapshots = digital_twin.ingest_sensor_sample(
            db,
            device,
            payload.value,
            payload.unit.strip(),
            sampled_at,
            simulation_enabled=bool(device.simulation_enabled),
            data_source="simulation",
        )
        snapshot = next(item for item in snapshots if item["id"] == device.id)
        _record_device_audit(
            db,
            current_user,
            "simulation_reading_updated",
            device,
            {"value": payload.value, "unit": payload.unit.strip()},
        )
        db.commit()
        for item in snapshots:
            await realtime.emit_tenant_event(
                "digital_twin:device_update", item, _tenant_id(current_user)
            )
            if item.get("alert"):
                await realtime.emit_tenant_event(
                    "digital_twin:alert", item["alert"], _tenant_id(current_user)
                )
            if item.get("alert_cleared"):
                await realtime.emit_tenant_event(
                    "digital_twin:alert_cleared", item["alert_cleared"], _tenant_id(current_user)
                )
        return {
            "device": snapshot,
            "telemetry": {
                "value": payload.value,
                "unit": payload.unit.strip(),
                "sampled_at": sampled_at.isoformat(),
                "source": "simulation",
            },
        }


@router.post("/tick")
async def advance_simulation(current_user=Depends(get_current_user)) -> dict:
    _ensure_permission(current_user, "devices.control")
    with SessionLocal() as db:
        snapshots = digital_twin.tick_once(db, tenant_id=_tenant_id(current_user))
    for snapshot in snapshots:
        tenant_id = snapshot.get("tenant_id", _tenant_id(current_user))
        await realtime.emit_tenant_event("digital_twin:device_update", snapshot, tenant_id)
        if snapshot.get("alert"):
            await realtime.emit_tenant_event("digital_twin:alert", snapshot["alert"], tenant_id)
        if snapshot.get("alert_cleared"):
            await realtime.emit_tenant_event("digital_twin:alert_cleared", snapshot["alert_cleared"], tenant_id)
    return {"updated": len(snapshots), "devices": snapshots}


@router.get("/recommendations/feedback")
def list_recommendation_feedback(current_user=Depends(get_current_user)) -> dict:
    _ensure_permission(current_user, "devices.control")
    now = datetime.utcnow()
    with SessionLocal() as db:
        feedback = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.tenant_id == _tenant_id(current_user),
            RecommendationFeedback.actor_user_id == current_user["id"],
            RecommendationFeedback.retention_until > now,
        ).order_by(
            RecommendationFeedback.created_at.desc(),
            RecommendationFeedback.id.desc(),
        ).all()
        latest_by_recommendation = {}
        for item in feedback:
            latest_by_recommendation.setdefault(
                item.recommendation_id,
                _recommendation_feedback_payload(item),
            )
        return {"feedback": latest_by_recommendation}


@router.post("/recommendations/{recommendation_id}/feedback")
def submit_recommendation_feedback(
    recommendation_id: str,
    payload: RecommendationFeedbackCreate,
    current_user=Depends(get_current_user),
) -> dict:
    _ensure_permission(current_user, "devices.control")
    if len(recommendation_id) != 64 or any(
        character not in "0123456789abcdef" for character in recommendation_id
    ):
        raise HTTPException(status_code=404, detail="Recommendation not found")

    tenant_id = _tenant_id(current_user)
    now = datetime.utcnow()
    with SessionLocal() as db:
        recommendation = next(
            (
                item for item in _tenant_recommendations(db, tenant_id)
                if item.get("recommendation_id") == recommendation_id
            ),
            None,
        )
        if recommendation is None:
            raise HTTPException(
                status_code=409,
                detail="Recommendation evidence is no longer current; refresh before responding",
            )

        latest = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.tenant_id == tenant_id,
            RecommendationFeedback.actor_user_id == current_user["id"],
            RecommendationFeedback.recommendation_id == recommendation_id,
            RecommendationFeedback.retention_until > now,
        ).order_by(
            RecommendationFeedback.created_at.desc(),
            RecommendationFeedback.id.desc(),
        ).first()

        if payload.correction_of_id is not None:
            corrected = db.query(RecommendationFeedback).filter(
                RecommendationFeedback.id == payload.correction_of_id,
                RecommendationFeedback.tenant_id == tenant_id,
                RecommendationFeedback.actor_user_id == current_user["id"],
                RecommendationFeedback.recommendation_id == recommendation_id,
            ).first()
            if corrected is None:
                raise HTTPException(status_code=404, detail="Feedback to correct was not found")
            if latest is None or latest.id != corrected.id:
                raise HTTPException(status_code=409, detail="Only the latest feedback can be corrected")
            db.query(RecommendationFeedback).filter(
                RecommendationFeedback.tenant_id == tenant_id,
                RecommendationFeedback.actor_user_id == current_user["id"],
                RecommendationFeedback.recommendation_id == recommendation_id,
            ).update(
                {
                    RecommendationFeedback.consent_to_evaluation: False,
                    RecommendationFeedback.recommendation_snapshot: None,
                },
                synchronize_session=False,
            )
        elif latest is not None:
            stored_reason = payload.reason if payload.consent_to_evaluation else None
            if (
                latest.action == payload.action
                and latest.reason == stored_reason
                and latest.consent_to_evaluation == payload.consent_to_evaluation
            ):
                return _recommendation_feedback_payload(latest)
            raise HTTPException(
                status_code=409,
                detail="Correct the existing response instead of creating duplicate feedback",
            )

        evidence_references = [
            item.get("input_reference")
            for item in recommendation.get("evidence", [])
            if item.get("input_reference")
        ]
        feedback = RecommendationFeedback(
            tenant_id=tenant_id,
            actor_user_id=current_user["id"],
            actor_email=current_user["email"],
            recommendation_id=recommendation_id,
            action=payload.action,
            reason=payload.reason if payload.consent_to_evaluation else None,
            consent_to_evaluation=payload.consent_to_evaluation,
            evidence_references=evidence_references,
            recommendation_snapshot=(
                {
                    key: recommendation.get(key)
                    for key in (
                        "type",
                        "domain",
                        "focus",
                        "severity",
                        "message",
                        "expected_effect",
                        "engine",
                        "generated_at",
                        "evidence",
                    )
                }
                if payload.consent_to_evaluation
                else None
            ),
            correction_of_id=payload.correction_of_id,
            created_at=now,
            retention_until=now + timedelta(days=180),
        )
        db.add(feedback)
        db.flush()
        record_actor_audit_event(
            db,
            tenant_id,
            current_user,
            "digital_twin.recommendation_feedback",
            "recommendation",
            feedback.id,
            {
                "recommendation_id": recommendation_id,
                "action": payload.action,
                "consent_to_evaluation": payload.consent_to_evaluation,
                "evidence_references": evidence_references,
                "correction_of_id": payload.correction_of_id,
                "retention_until": feedback.retention_until.isoformat(),
            },
        )
        db.commit()
        db.refresh(feedback)
        return _recommendation_feedback_payload(feedback)


@router.delete("/recommendations/feedback/{feedback_id}")
def delete_recommendation_feedback(
    feedback_id: int,
    current_user=Depends(get_current_user),
) -> dict:
    _ensure_permission(current_user, "devices.control")
    tenant_id = _tenant_id(current_user)
    with SessionLocal() as db:
        feedback = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.id == feedback_id,
            RecommendationFeedback.tenant_id == tenant_id,
        ).first()
        if feedback is None:
            raise HTTPException(status_code=404, detail="Feedback not found")
        if (
            feedback.actor_user_id != current_user["id"]
            and current_user.get("role") not in {"admin", "superadmin"}
        ):
            raise HTTPException(status_code=404, detail="Feedback not found")
        deleted_feedback = db.query(RecommendationFeedback).filter(
            RecommendationFeedback.tenant_id == tenant_id,
            RecommendationFeedback.actor_user_id == feedback.actor_user_id,
            RecommendationFeedback.recommendation_id == feedback.recommendation_id,
        ).all()

        record_actor_audit_event(
            db,
            tenant_id,
            current_user,
            "digital_twin.recommendation_feedback_deleted",
            "recommendation",
            feedback.id,
            {
                "recommendation_id": feedback.recommendation_id,
                "deleted_record_count": len(deleted_feedback),
            },
        )
        feedback_id = feedback.id
        for item in deleted_feedback:
            db.delete(item)
        db.commit()
        return {
            "deleted": True,
            "feedback_id": feedback_id,
            "deleted_record_count": len(deleted_feedback),
        }