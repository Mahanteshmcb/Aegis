"""HVAC schedule CRUD API."""
from datetime import datetime
from typing import List, NoReturn, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.audit_utils import record_actor_audit_event
from backend.blockchain_connector import get_blockchain_connector
from backend.database import Zone
from backend.dependencies import get_db, get_current_user, require_permission
from backend.models.hvac_schedule import HVACSchedule
from backend.models.lab_automation import AutomationDevice
from backend.services.automation_scheduler import check_safety_for_tenant
from backend.services.device_safety import (
    command_audit_details,
    command_block_reason,
    command_requires_confirmation,
)

router = APIRouter(prefix="/api/v1/hvac", tags=["hvac_schedules"])


def _record_hvac_action(
    db: Session,
    actor: dict,
    event_type: str,
    schedule_id: int | str,
    details: dict,
    outcome: str = "success",
):
    return record_actor_audit_event(
        db,
        actor["tenant_id"],
        actor,
        event_type,
        "hvac_schedule",
        schedule_id,
        details,
        blockchain=get_blockchain_connector(),
        outcome=outcome,
    )


def _block_command(
    db: Session,
    actor: dict,
    command_id: str,
    zone_id: int,
    setpoint: float,
    category: str,
    reason: str,
    status_code: int,
    rule_id: int | None = None,
    operator_confirmed: bool = False,
) -> NoReturn:
    details = command_audit_details(
        db,
        actor["tenant_id"],
        command_id=command_id,
        command="set_setpoint",
        parameters={"setpoint": setpoint},
        decision="blocked",
        category=category,
        reason=reason,
        confirmation_required=True,
        operator_confirmed=operator_confirmed,
        rule_id=rule_id,
    )
    details.update({"zone_id": zone_id, "setpoint": setpoint})
    _record_hvac_action(
        db,
        actor,
        "hvac_schedule_command_blocked",
        command_id,
        details,
        outcome="blocked",
    )
    db.commit()
    raise HTTPException(status_code=status_code, detail=reason)


def _validate_target(
    db: Session,
    actor: dict,
    zone_id: int,
    setpoint: float,
    operator_confirmed: bool,
    command_id: str,
) -> AutomationDevice:
    tenant_id = actor["tenant_id"]
    zone = db.query(Zone).filter(
        Zone.id == zone_id,
        Zone.tenant_id == tenant_id,
    ).first()
    if zone is None:
        _block_command(
            db, actor, command_id, zone_id, setpoint,
            "tenant", "Zone does not belong to this tenant", 404,
            operator_confirmed=operator_confirmed,
        )

    devices = db.query(AutomationDevice).filter(
        AutomationDevice.tenant_id == tenant_id,
        AutomationDevice.zone_id == zone_id,
    ).order_by(AutomationDevice.id).all()
    if len(devices) != 1:
        _block_command(
            db, actor, command_id, zone_id, setpoint,
            "availability",
            "Zone must have exactly one registered automation device",
            409,
            operator_confirmed=operator_confirmed,
        )

    device = devices[0]
    parameters = {"setpoint": setpoint}
    safety_result = check_safety_for_tenant(db, tenant_id)
    if safety_result[0]:
        _block_command(
            db,
            actor,
            command_id,
            zone_id,
            setpoint,
            "safety",
            f"Command blocked by safety: {safety_result[1]}",
            422,
            rule_id=safety_result[2],
            operator_confirmed=operator_confirmed,
        )
    block = command_block_reason(
        db,
        device,
        tenant_id,
        safety_result=safety_result,
        command="set_setpoint",
        parameters=parameters,
    )
    if block:
        category, reason = block
        _block_command(
            db, actor, command_id, zone_id, setpoint, category, reason, 422,
            operator_confirmed=operator_confirmed,
        )
    if (
        command_requires_confirmation(device, "set_setpoint")
        and not operator_confirmed
    ):
        _block_command(
            db,
            actor,
            command_id,
            zone_id,
            setpoint,
            "confirmation",
            "Explicit operator confirmation is required for this device command",
            428,
            operator_confirmed=operator_confirmed,
        )
    return device


class HVACCreate(BaseModel):
    name: str
    zone_id: int
    setpoint: float = Field(allow_inf_nan=False)
    scheduled_at: datetime
    recurring: Optional[bool] = False
    interval_days: Optional[int] = None
    operator_confirmed: bool = False

class HVACResponse(BaseModel):
    id: int
    name: str
    zone_id: int
    setpoint: float
    scheduled_at: datetime
    recurring: bool
    enabled: bool
    operator_confirmed: bool


@router.post("/schedules", response_model=HVACResponse)
def create_schedule(
    payload: HVACCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.control")),
):
    command_id = str(uuid4())
    _validate_target(
        db,
        current_user,
        payload.zone_id,
        payload.setpoint,
        payload.operator_confirmed,
        command_id,
    )
    sched = HVACSchedule(
        tenant_id=current_user["tenant_id"],
        zone_id=payload.zone_id,
        name=payload.name,
        setpoint=payload.setpoint,
        scheduled_at=payload.scheduled_at,
        recurring=bool(payload.recurring),
        interval_days=payload.interval_days,
        operator_confirmed=payload.operator_confirmed,
        enabled=True,
    )
    db.add(sched)
    db.flush()
    _record_hvac_action(
        db,
        current_user,
        "hvac_schedule_created",
        sched.id,
        {
            "command_id": command_id,
            "name": sched.name,
            "zone_id": sched.zone_id,
            "setpoint": sched.setpoint,
            "scheduled_at": sched.scheduled_at.isoformat(),
            "recurring": sched.recurring,
            "operator_confirmed": sched.operator_confirmed,
        },
    )
    db.commit()
    db.refresh(sched)
    return sched


@router.get("/schedules", response_model=List[HVACResponse])
def list_schedules(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    return db.query(HVACSchedule).filter(
        HVACSchedule.tenant_id == current_user["tenant_id"]
    ).all()


@router.delete("/schedules/{sched_id}")
def delete_schedule(
    sched_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.control")),
):
    sched = db.query(HVACSchedule).filter(
        HVACSchedule.id == sched_id,
        HVACSchedule.tenant_id == current_user["tenant_id"],
    ).first()
    if not sched:
        raise HTTPException(status_code=404, detail="Schedule not found")
    details = {
        "name": sched.name,
        "zone_id": sched.zone_id,
        "setpoint": sched.setpoint,
        "operator_confirmed": sched.operator_confirmed,
    }
    db.delete(sched)
    _record_hvac_action(db, current_user, "hvac_schedule_deleted", sched_id, details)
    db.commit()
    return {"status": "deleted", "id": sched_id}


class HVACUpdate(BaseModel):
    name: Optional[str] = None
    zone_id: Optional[int] = None
    setpoint: Optional[float] = Field(default=None, allow_inf_nan=False)
    scheduled_at: Optional[datetime] = None
    recurring: Optional[bool] = None
    interval_days: Optional[int] = None
    enabled: Optional[bool] = None
    operator_confirmed: Optional[bool] = None

@router.put("/schedules/{sched_id}", response_model=HVACResponse)
def update_schedule(
    sched_id: int,
    payload: HVACUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.control")),
):
    sched = db.query(HVACSchedule).filter(
        HVACSchedule.id == sched_id,
        HVACSchedule.tenant_id == current_user["tenant_id"],
    ).first()
    if not sched:
        raise HTTPException(status_code=404, detail="Schedule not found")

    changed_fields = payload.model_dump(exclude_unset=True)
    zone_id = payload.zone_id if payload.zone_id is not None else sched.zone_id
    setpoint = payload.setpoint if payload.setpoint is not None else sched.setpoint
    target_changed = zone_id != sched.zone_id or setpoint != sched.setpoint
    operator_confirmed = (
        payload.operator_confirmed
        if payload.operator_confirmed is not None
        else sched.operator_confirmed and not target_changed
    )
    command_id = str(uuid4())
    _validate_target(
        db,
        current_user,
        zone_id,
        setpoint,
        bool(operator_confirmed),
        command_id,
    )

    if payload.name is not None:
        sched.name = payload.name
    sched.zone_id = zone_id
    sched.setpoint = setpoint
    if payload.scheduled_at is not None:
        sched.scheduled_at = payload.scheduled_at
    if payload.recurring is not None:
        sched.recurring = payload.recurring
    if payload.interval_days is not None:
        sched.interval_days = payload.interval_days
    if payload.enabled is not None:
        sched.enabled = payload.enabled
    sched.operator_confirmed = bool(operator_confirmed)
    db.add(sched)
    _record_hvac_action(
        db,
        current_user,
        "hvac_schedule_updated",
        sched.id,
        {
            "command_id": command_id,
            "changed_fields": list(changed_fields),
            "changes": changed_fields,
            "operator_confirmed": sched.operator_confirmed,
        },
    )
    db.commit()
    db.refresh(sched)
    return sched
