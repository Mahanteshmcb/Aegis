"""
Equipment control endpoints with safety interlocks and RBAC.
"""
from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.dependencies import get_db, require_permission
from backend.models.lab_automation import AutomationDevice, AutomationExecutionLog
from backend.services.automation_scheduler import check_safety_for_tenant
from backend.services.device_safety import (
    command_audit_details,
    command_block_reason,
    command_requires_confirmation,
    reserve_command_slot,
)
from backend.audit_utils import record_actor_audit_event
from backend.blockchain_connector import get_blockchain_connector

router = APIRouter(prefix="/api/v1/equipment", tags=["equipment"])


class CommandRequest(BaseModel):
    command: str
    parameters: dict = {}
    confirmed: bool = False


@router.post("/{device_id}/command")
def send_command(
    device_id: int,
    payload: CommandRequest,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.control")),
):
    tenant_id = current_user["tenant_id"]
    device = db.query(AutomationDevice).filter(
        AutomationDevice.id == device_id,
        AutomationDevice.tenant_id == tenant_id,
    ).first()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    command = payload.command.strip().lower()
    command_id = str(uuid4())
    safety_result = check_safety_for_tenant(db, tenant_id)
    block = command_block_reason(
        db,
        device,
        tenant_id,
        safety_result=safety_result,
        command=command,
        parameters=payload.parameters,
    )
    confirmation_required = command_requires_confirmation(device, command)
    if block is None and confirmation_required and not payload.confirmed:
        block = (
            "confirmation",
            "Operator confirmation is required for this equipment command",
        )
    if block is None:
        block = reserve_command_slot(db, device, tenant_id, command)
    if block:
        category, reason = block
        details = command_audit_details(
            db,
            tenant_id,
            command_id=command_id,
            command=command,
            parameters=payload.parameters,
            decision="blocked",
            category=category,
            reason=reason,
            confirmation_required=confirmation_required,
            operator_confirmed=payload.confirmed,
            rule_id=safety_result[2] if category == "safety" else None,
        )
        record_actor_audit_event(
            db, tenant_id, current_user, "equipment_command_blocked",
            "automation_device", device.id, details,
            blockchain=get_blockchain_connector(), outcome="blocked",
        )
        db.commit()
        status_code = (
            423 if category in {"interlock", "safety"}
            else 428 if category == "confirmation"
            else 429 if category == "rate_limit"
            else 422 if category in {"command", "bounds"}
            else 409
        )
        raise HTTPException(status_code=status_code, detail=reason)

    log = AutomationExecutionLog(
        job_id=None,
        device_id=device_id,
        tenant_id=tenant_id,
        status="simulated",
        started_at=datetime.utcnow(),
        finished_at=datetime.utcnow(),
        output=f"Simulation only: '{command}' request recorded; no physical acknowledgment.",
    )
    db.add(log)
    db.flush()
    record_actor_audit_event(
        db,
        tenant_id,
        current_user,
        "equipment_command_simulated",
        "automation_device",
        device.id,
        {
            **command_audit_details(
                db,
                tenant_id,
                command_id=command_id,
                command=command,
                parameters=payload.parameters,
                decision="simulated",
                confirmation_required=confirmation_required,
                operator_confirmed=payload.confirmed,
                acknowledgment={"status": "not_available"},
            ),
            "execution_id": log.id,
        },
        blockchain=get_blockchain_connector(),
        outcome="simulation",
    )
    db.commit()
    return {
        "status": "simulated",
        "execution_id": log.id,
        "command_id": command_id,
        "acknowledgment": "not_available",
    }
