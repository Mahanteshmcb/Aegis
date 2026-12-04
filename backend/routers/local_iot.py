"""Local-first operational runtime endpoints for tenant-local device and command flow."""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.dependencies import get_current_user, get_db, require_permission
from backend.services.local_iot_runtime import runtime
from sqlalchemy.orm import Session
from backend.services.automation_scheduler import check_safety_for_tenant
from backend.services.device_safety import (
    command_audit_details,
    command_block_reason,
    command_requires_confirmation,
)

router = APIRouter(prefix="/api/v1/local-iot", tags=["local-iot"])


def _record_local_iot_action(
    db: Session,
    actor: dict,
    event_type: str,
    device_id: str,
    details: dict,
    outcome: str = "success",
):
    from backend.audit_utils import record_actor_audit_event
    from backend.blockchain_connector import get_blockchain_connector

    return record_actor_audit_event(
        db, actor["tenant_id"], actor, event_type, "local_iot_device", device_id,
        details, blockchain=get_blockchain_connector(), outcome=outcome,
    )


def _authorize_local_command(
    db: Session,
    actor: dict,
    device: dict,
    command: str,
    parameters: dict,
    confirmed: bool,
    command_id: str,
) -> None:
    metadata = device.get("metadata") or {}
    telemetry_at = device.get("last_telemetry_at")
    try:
        last_updated = datetime.fromisoformat(telemetry_at) if telemetry_at else None
    except (TypeError, ValueError):
        last_updated = None
    context = SimpleNamespace(
        tenant_id=device.get("tenant_id"),
        status=device.get("status"),
        interlocked=metadata.get("interlocked", False),
        interlock_reason=metadata.get("interlock_reason"),
        last_updated=last_updated,
        control_mode=metadata.get("control_mode", "manual"),
        automation_policy=metadata.get("automation_policy", {}),
        capabilities=metadata.get("capabilities", {}),
        commissioned=False,
        adapter_type="simulation",
    )
    safety_result = check_safety_for_tenant(db, actor["tenant_id"])
    block = command_block_reason(
        db,
        context,
        actor["tenant_id"],
        allowed_control_modes={"manual"},
        safety_result=safety_result,
        command=command,
        parameters=parameters,
    )
    if block:
        category, reason = block
        details = command_audit_details(
            db,
            actor["tenant_id"],
            command_id=command_id,
            command=command,
            parameters=parameters,
            decision="blocked",
            category=category,
            reason=reason,
            confirmation_required=command_requires_confirmation(context, command),
            operator_confirmed=confirmed,
            rule_id=safety_result[2] if category == "safety" else None,
        )
        _record_local_iot_action(
            db,
            actor,
            "local_iot_command_blocked",
            device["device_id"],
            details,
            outcome="blocked",
        )
        status_code = (
            423 if category in {"interlock", "safety"}
            else 403 if category in {"tenant", "authority"}
            else 422 if category in {"command", "bounds"}
            else 409
        )
        raise HTTPException(status_code=status_code, detail=reason)

    confirmation_required = command_requires_confirmation(context, command)
    if confirmation_required and not confirmed:
        reason = "Operator confirmation is required for this local device command"
        _record_local_iot_action(
            db,
            actor,
            "local_iot_command_blocked",
            device["device_id"],
            command_audit_details(
                db,
                actor["tenant_id"],
                command_id=command_id,
                command=command,
                parameters=parameters,
                decision="blocked",
                category="confirmation",
                reason=reason,
                confirmation_required=True,
                operator_confirmed=False,
            ),
            outcome="blocked",
        )
        raise HTTPException(status_code=428, detail=reason)


class LocalDeviceCreate(BaseModel):
    device_id: str
    name: str
    kind: str
    device_type: str
    zone_id: Optional[int] = None
    status: str = "online"
    position: Dict[str, float] = {"x": 0.0, "y": 0.0, "z": 0.0}
    metadata: Dict[str, Any] = {}


class LocalTelemetryIngest(BaseModel):
    device_id: str
    value: float
    unit: str = "raw"
    sensor_type: Optional[str] = None
    zone_id: Optional[int] = None


class LocalCommandPayload(BaseModel):
    device_id: str
    command: str
    parameters: Dict[str, Any] = {}
    zone_id: Optional[int] = None
    confirmed: bool = False


@router.get("/devices")
def list_devices(current_user=Depends(get_current_user)) -> List[Dict[str, Any]]:
    tenant_id = int(current_user["tenant_id"])
    return runtime.list_devices(tenant_id=tenant_id)


@router.post("/devices")
def register_device(payload: LocalDeviceCreate, current_user=Depends(get_current_user), db: Session = Depends(get_db)) -> Dict[str, Any]:
    tenant_id = int(current_user["tenant_id"])
    device = runtime.register_device(
        tenant_id=tenant_id,
        zone_id=payload.zone_id,
        device_id=payload.device_id,
        name=payload.name,
        kind=payload.kind,
        device_type=payload.device_type,
        status=payload.status,
        metadata={**payload.metadata, "position": payload.position},
    )
    _record_local_iot_action(
        db, current_user, "local_iot_device_registered", payload.device_id,
        {"name": payload.name, "kind": payload.kind, "device_type": payload.device_type,
         "zone_id": payload.zone_id, "status": payload.status, "position": payload.position},
    )
    return {"status": "ok", "device": device}


@router.get("/zones/{zone_id}/devices")
def list_zone_devices(zone_id: int, current_user=Depends(get_current_user)) -> List[Dict[str, Any]]:
    tenant_id = int(current_user["tenant_id"])
    return runtime.list_zone_devices(zone_id, tenant_id=tenant_id)


@router.post("/telemetry")
def ingest_telemetry(payload: LocalTelemetryIngest, current_user=Depends(get_current_user)) -> Dict[str, Any]:
    tenant_id = int(current_user["tenant_id"])
    device = runtime.get_device(payload.device_id)
    if not device or device.get("tenant_id") != tenant_id:
        raise HTTPException(status_code=404, detail="Device not found for this tenant")
    device = runtime.record_telemetry(
        device_id=payload.device_id,
        value=payload.value,
        unit=payload.unit,
        sensor_type=payload.sensor_type,
        zone_id=payload.zone_id,
    )
    return {"status": "ok", "device": device}


@router.post("/commands")
def queue_command(
    payload: LocalCommandPayload,
    current_user=Depends(require_permission("devices.control")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    tenant_id = int(current_user["tenant_id"])
    device = runtime.get_device(payload.device_id)
    if not device or device.get("tenant_id") != tenant_id:
        raise HTTPException(status_code=404, detail="Device not found for this tenant")
    command_id = str(uuid4())
    _authorize_local_command(
        db, current_user, device, payload.command, payload.parameters, payload.confirmed,
        command_id,
    )
    if payload.command.strip().lower() not in {"stop", "off"}:
        if not runtime.reserve_command_slot(payload.device_id):
            reason = "A command was sent too recently; wait before retrying"
            _record_local_iot_action(
                db,
                current_user,
                "local_iot_command_blocked",
                payload.device_id,
                command_audit_details(
                    db,
                    tenant_id,
                    command_id=command_id,
                    command=payload.command,
                    parameters=payload.parameters,
                    decision="blocked",
                    category="rate_limit",
                    reason=reason,
                    confirmation_required=command_requires_confirmation(
                        device, payload.command
                    ),
                    operator_confirmed=payload.confirmed,
                ),
                outcome="blocked",
            )
            raise HTTPException(status_code=429, detail=reason)
    record = runtime.queue_command(
        device_id=payload.device_id,
        command=payload.command,
        command_id=command_id,
        parameters=payload.parameters,
        zone_id=payload.zone_id,
        created_by=current_user.get("email", "operator"),
    )
    _record_local_iot_action(
        db, current_user, "local_iot_command_queued", payload.device_id,
        {
            **command_audit_details(
                db,
                tenant_id,
                command_id=command_id,
                command=payload.command,
                parameters=payload.parameters,
                decision="queued",
                confirmation_required=command_requires_confirmation(
                    device, payload.command
                ),
                operator_confirmed=payload.confirmed,
                acknowledgment={"status": "queued_simulation"},
            ),
            "zone_id": payload.zone_id,
            "queue_id": record.get("id"),
            "execution_source": "simulation",
        },
    )
    return {
        "status": "queued",
        "command_id": command_id,
        "command": record,
        "execution_source": "simulation",
    }


@router.post("/commands/execute")
def execute_command(
    payload: LocalCommandPayload,
    current_user=Depends(require_permission("devices.control")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    tenant_id = int(current_user["tenant_id"])
    device = runtime.get_device(payload.device_id)
    if not device or device.get("tenant_id") != tenant_id:
        raise HTTPException(status_code=404, detail="Device not found for this tenant")
    command_id = str(uuid4())
    _authorize_local_command(
        db, current_user, device, payload.command, payload.parameters, payload.confirmed,
        command_id,
    )
    if payload.command.strip().lower() not in {"stop", "off"}:
        if not runtime.reserve_command_slot(payload.device_id):
            _record_local_iot_action(
                db,
                current_user,
                "local_iot_command_blocked",
                payload.device_id,
                command_audit_details(
                    db,
                    tenant_id,
                    command_id=command_id,
                    command=payload.command,
                    parameters=payload.parameters,
                    decision="blocked",
                    category="rate_limit",
                    reason="A command was sent too recently; wait before retrying",
                    confirmation_required=command_requires_confirmation(
                        device, payload.command
                    ),
                    operator_confirmed=payload.confirmed,
                ),
                outcome="blocked",
            )
            raise HTTPException(
                status_code=429,
                detail="A command was sent too recently; wait before retrying",
            )
    updated = runtime.execute_command(
        device_id=payload.device_id,
        command=payload.command,
        command_id=command_id,
        parameters=payload.parameters,
        actor=current_user.get("email", "operator"),
    )
    _record_local_iot_action(
        db, current_user, "local_iot_command_executed", payload.device_id,
        {
            **command_audit_details(
                db,
                tenant_id,
                command_id=command_id,
                command=payload.command,
                parameters=payload.parameters,
                decision="simulated",
                confirmation_required=command_requires_confirmation(
                    device, payload.command
                ),
                operator_confirmed=payload.confirmed,
                acknowledgment={"status": "simulation_only"},
            ),
            "zone_id": payload.zone_id,
            "status": updated.get("status"),
            "execution_source": "simulation",
        },
    )
    return {
        "status": "executed",
        "command_id": command_id,
        "device": updated,
        "execution_source": "simulation",
    }


@router.get("/twin")
def twin_snapshot(current_user=Depends(get_current_user)) -> Dict[str, Any]:
    tenant_id = int(current_user["tenant_id"])
    snapshot = runtime.get_twin_snapshot()
    snapshot["devices"] = [item for item in snapshot["devices"] if item.get("tenant_id") == tenant_id]
    snapshot["zones"] = [{**item, "device_ids": [device_id for device_id in item.get("device_ids", []) if runtime.get_device(device_id) and runtime.get_device(device_id).get("tenant_id") == tenant_id]} for item in snapshot["zones"]]
    snapshot["command_queue"] = [item for item in snapshot["command_queue"] if runtime.get_device(item["device_id"]) and runtime.get_device(item["device_id"]).get("tenant_id") == tenant_id]
    snapshot["events"] = [item for item in snapshot["events"] if not item.get("device_id") or (runtime.get_device(item["device_id"]) and runtime.get_device(item["device_id"]).get("tenant_id") == tenant_id)]
    return snapshot
