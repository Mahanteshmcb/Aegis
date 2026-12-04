"""
Lab Automation API Routes
Provides basic device and job management endpoints for lab automation.
"""
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
from uuid import uuid4

from backend.dependencies import get_db, get_current_user, require_permission
from backend.models.lab_automation import AutomationDevice, AutomationJob, AutomationExecutionLog
from backend.database import SessionLocal
import asyncio
from datetime import datetime
from backend.audit_utils import record_actor_audit_event
from backend.blockchain_connector import get_blockchain_connector
from backend.services.device_safety import (
    command_audit_details,
    command_requires_confirmation,
)

router = APIRouter(prefix="/api/v1/lab", tags=["lab_automation"])


def _record_lab_action(
    db: Session,
    actor: dict,
    event_type: str,
    entity_type: str,
    entity_id,
    details: dict,
    outcome: str = "success",
):
    return record_actor_audit_event(
        db, actor["tenant_id"], actor, event_type, entity_type, entity_id, details,
        blockchain=get_blockchain_connector(), outcome=outcome,
    )


def _audit_blocked_device_command(
    db: Session,
    actor: dict,
    device: AutomationDevice,
    command: str,
    parameters: dict,
    category: str,
    reason: str,
    operator_confirmed: bool = False,
    command_id: str | None = None,
):
    details = command_audit_details(
        db,
        actor["tenant_id"],
        command_id=command_id or str(uuid4()),
        command=command,
        parameters=parameters,
        decision="blocked",
        category=category,
        reason=reason,
        confirmation_required=command_requires_confirmation(device, command),
        operator_confirmed=operator_confirmed,
    )
    _record_lab_action(
        db,
        actor,
        "automation_job_command_blocked",
        "automation_device",
        device.id,
        details,
        outcome="blocked",
    )
    db.commit()


class DeviceCreate(BaseModel):
    name: str
    device_type: str
    zone_id: Optional[int] = None
    capabilities: Optional[dict] = None


class DeviceResponse(BaseModel):
    id: int
    name: str
    device_type: str
    status: str


@router.post("/devices", response_model=DeviceResponse)
def create_device(
    payload: DeviceCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.manage")),
):
    device = AutomationDevice(
        tenant_id=current_user["tenant_id"],
        zone_id=payload.zone_id,
        name=payload.name,
        device_type=payload.device_type,
        capabilities=payload.capabilities or {},
        status="online",
        last_seen=datetime.utcnow(),
    )
    db.add(device)
    db.flush()
    _record_lab_action(
        db, current_user, "automation_device_created", "automation_device", device.id,
        {"name": device.name, "device_type": device.device_type, "zone_id": device.zone_id,
         "capability_names": sorted((payload.capabilities or {}).keys())},
    )
    db.refresh(device)
    return device


@router.get("/devices", response_model=List[DeviceResponse])
def list_devices(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    devices = db.query(AutomationDevice).filter(AutomationDevice.tenant_id == current_user["tenant_id"]).all()
    return devices


class JobCreate(BaseModel):
    name: str
    device_id: Optional[int] = None
    command: str
    parameters: Optional[dict] = None
    confirmed: bool = False
    scheduled_at: Optional[datetime] = None
    recurring: Optional[bool] = False
    cron: Optional[str] = None


class JobResponse(BaseModel):
    id: int
    name: str
    status: str
    operator_confirmed: bool
    scheduled_at: Optional[datetime]


@router.post("/jobs", response_model=JobResponse)
def create_job(
    payload: JobCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.control")),
):
    from backend.services.device_safety import (
        command_block_reason,
        command_requires_confirmation,
    )

    command_id = str(uuid4())
    if payload.device_id is None:
        reason = "A tenant-owned device is required"
        _record_lab_action(
            db,
            current_user,
            "automation_job_command_blocked",
            "automation_job",
            command_id,
            command_audit_details(
                db,
                current_user["tenant_id"],
                command_id=command_id,
                command=payload.command,
                parameters=payload.parameters or {},
                decision="blocked",
                category="availability",
                reason=reason,
                confirmation_required=True,
                operator_confirmed=payload.confirmed,
            ),
            outcome="blocked",
        )
        db.commit()
        raise HTTPException(status_code=422, detail="A tenant-owned device is required")
    device = db.query(AutomationDevice).filter(
        AutomationDevice.id == payload.device_id,
        AutomationDevice.tenant_id == current_user["tenant_id"],
    ).first()
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    block = command_block_reason(
        db,
        device,
        current_user["tenant_id"],
        command=payload.command,
        parameters=payload.parameters or {},
    )
    if block:
        category, reason = block
        _audit_blocked_device_command(
            db, current_user, device, payload.command,
            payload.parameters or {}, category, reason, payload.confirmed, command_id,
        )
        status_code = (
            423 if category in {"interlock", "safety"}
            else 403 if category in {"tenant", "authority"}
            else 422 if category in {"command", "bounds"}
            else 409
        )
        raise HTTPException(status_code=status_code, detail=reason)
    confirmation_required = command_requires_confirmation(device, payload.command)
    if confirmation_required and not payload.confirmed:
        reason = "Operator confirmation is required for this scheduled device command"
        _audit_blocked_device_command(
            db, current_user, device, payload.command,
            payload.parameters or {}, "confirmation", reason, payload.confirmed,
            command_id,
        )
        raise HTTPException(
            status_code=428,
            detail=reason,
        )

    job = AutomationJob(
        tenant_id=current_user["tenant_id"],
        device_id=payload.device_id,
        name=payload.name,
        command=payload.command,
        parameters=payload.parameters or {},
        scheduled_at=payload.scheduled_at,
        recurring=bool(payload.recurring),
        cron=payload.cron,
        operator_confirmed=payload.confirmed,
        status="pending",
    )
    db.add(job)
    db.flush()
    _record_lab_action(
        db, current_user, "automation_job_created", "automation_job", job.id,
        {"command_id": command_id, "decision": "scheduled",
         "acknowledgment": {"status": "queued"},
         "name": job.name, "device_id": job.device_id, "command": job.command,
         "parameter_names": sorted((payload.parameters or {}).keys()),
         "decision": "scheduled",
         "operator_confirmed": payload.confirmed,
         "scheduled_at": job.scheduled_at.isoformat() if job.scheduled_at else None,
         "recurring": job.recurring, "cron": job.cron},
    )
    db.refresh(job)
    return job


@router.get("/jobs", response_model=List[JobResponse])
def list_jobs(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    jobs = db.query(AutomationJob).filter(AutomationJob.tenant_id == current_user["tenant_id"]).all()
    return jobs


@router.get("/jobs/{job_id}", response_model=JobResponse)
def get_job(job_id: int, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    job = db.query(AutomationJob).filter(AutomationJob.id == job_id, AutomationJob.tenant_id == current_user["tenant_id"]).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.post("/jobs/{job_id}/cancel")
def cancel_job(
    job_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.control")),
):
    job = db.query(AutomationJob).filter(AutomationJob.id == job_id, AutomationJob.tenant_id == current_user["tenant_id"]).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    previous_status = job.status
    job.status = "cancelled"
    _record_lab_action(
        db, current_user, "automation_job_cancelled", "automation_job", job.id,
        {"name": job.name, "previous_status": previous_status},
    )
    return {"status": "cancelled", "job_id": job_id}


class JobRunRequest(BaseModel):
    confirmed: bool = False


@router.post("/jobs/{job_id}/run")
def run_job(
    job_id: int,
    payload: JobRunRequest = Body(default=JobRunRequest()),
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.control")),
):
    """Trigger a job run immediately (synchronous request that schedules execution)."""
    command_id = str(uuid4())
    job = db.query(AutomationJob).filter(AutomationJob.id == job_id, AutomationJob.tenant_id == current_user["tenant_id"]).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    device = db.query(AutomationDevice).filter(
        AutomationDevice.id == job.device_id,
        AutomationDevice.tenant_id == current_user["tenant_id"],
    ).first()
    if device is None:
        raise HTTPException(status_code=409, detail="Scheduled job device is unavailable")
    from backend.services.device_safety import (
        command_block_reason,
        command_requires_confirmation,
    )
    block = command_block_reason(
        db,
        device,
        current_user["tenant_id"],
        command=job.command,
        parameters=job.parameters or {},
    )
    if block:
        category, reason = block
        _audit_blocked_device_command(
            db, current_user, device, job.command,
            job.parameters or {}, category, reason,
            payload.confirmed or job.operator_confirmed,
            command_id,
        )
        status_code = (
            423 if category in {"interlock", "safety"}
            else 403 if category in {"tenant", "authority"}
            else 422 if category in {"command", "bounds"}
            else 409
        )
        raise HTTPException(status_code=status_code, detail=reason)
    confirmation_required = command_requires_confirmation(device, job.command)
    if confirmation_required and not (payload.confirmed or job.operator_confirmed):
        reason = "Operator confirmation is required to run this scheduled device command"
        _audit_blocked_device_command(
            db, current_user, device, job.command,
            job.parameters or {}, "confirmation", reason,
            payload.confirmed or job.operator_confirmed,
            command_id,
        )
        raise HTTPException(
            status_code=428,
            detail=reason,
        )
    if payload.confirmed:
        job.operator_confirmed = True

    # Update scheduled_at to now and let background scheduler pick it up, or execute inline for quick feedback
    job.scheduled_at = datetime.utcnow()
    job.status = "pending"
    db.add(job)
    _record_lab_action(
        db, current_user, "automation_job_scheduled", "automation_job", job.id,
        {
            "command_id": command_id,
            "name": job.name,
            "device_id": job.device_id,
            "command": job.command,
            "decision": "queued",
            "acknowledgment": {"status": "queued"},
            "operator_confirmed": job.operator_confirmed,
        },
    )
    return {"status": "scheduled", "job_id": job_id}


class JobUpdate(BaseModel):
    name: Optional[str] = None
    device_id: Optional[int] = None
    command: Optional[str] = None
    parameters: Optional[dict] = None
    confirmed: Optional[bool] = None
    scheduled_at: Optional[datetime] = None
    recurring: Optional[bool] = None
    cron: Optional[str] = None


@router.patch("/jobs/{job_id}", response_model=JobResponse)
def update_job(
    job_id: int,
    payload: JobUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.control")),
):
    command_id = str(uuid4())
    job = db.query(AutomationJob).filter(AutomationJob.id == job_id, AutomationJob.tenant_id == current_user["tenant_id"]).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    changed_fields = payload.model_dump(exclude_unset=True, exclude={"confirmed"})
    if payload.name is not None:
        job.name = payload.name
    if payload.device_id is not None:
        job.device_id = payload.device_id
    if payload.command is not None:
        job.command = payload.command
    if payload.parameters is not None:
        job.parameters = payload.parameters
    if payload.scheduled_at is not None:
        job.scheduled_at = payload.scheduled_at
    if payload.recurring is not None:
        job.recurring = payload.recurring
    if payload.cron is not None:
        job.cron = payload.cron
    command_fields_changed = bool(
        {"device_id", "command", "parameters"} & set(changed_fields)
    )
    if command_fields_changed:
        if job.device_id is None:
            raise HTTPException(status_code=422, detail="A tenant-owned device is required")
        device = db.query(AutomationDevice).filter(
            AutomationDevice.id == job.device_id,
            AutomationDevice.tenant_id == current_user["tenant_id"],
        ).first()
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")
        from backend.services.device_safety import (
            DEVICE_CONTROL_COMMANDS,
            command_block_reason,
            command_requires_confirmation,
        )
        if job.command.strip().lower() not in DEVICE_CONTROL_COMMANDS:
            raise HTTPException(status_code=422, detail="Unsupported device command")
        block = command_block_reason(
            db,
            device,
            current_user["tenant_id"],
            command=job.command,
            parameters=job.parameters or {},
        )
        if block:
            category, reason = block
            _audit_blocked_device_command(
                db, current_user, device, job.command,
                job.parameters or {}, category, reason,
                payload.confirmed is True,
                command_id,
            )
            status_code = (
                423 if category in {"interlock", "safety"}
                else 403 if category in {"tenant", "authority"}
                else 422 if category in {"command", "bounds"}
                else 409
            )
            raise HTTPException(status_code=status_code, detail=reason)
        confirmation_required = command_requires_confirmation(device, job.command)
        if confirmation_required and payload.confirmed is not True:
            reason = "Operator confirmation is required when changing a scheduled device command"
            _audit_blocked_device_command(
                db, current_user, device, job.command,
                job.parameters or {}, "confirmation", reason,
                payload.confirmed is True,
                command_id,
            )
            raise HTTPException(
                status_code=428,
                detail=reason,
            )
        job.operator_confirmed = payload.confirmed is True
    db.add(job)
    _record_lab_action(
        db, current_user, "automation_job_updated", "automation_job", job.id,
        {
            "command_id": command_id,
            "decision": "updated",
            "changed_fields": list(changed_fields),
            "changes": {key: value for key, value in changed_fields.items() if key != "parameters"},
            "parameter_names": sorted(payload.parameters) if payload.parameters is not None else None,
            "operator_confirmed": job.operator_confirmed,
        },
    )
    db.refresh(job)
    return job


@router.delete("/jobs/{job_id}")
def delete_job(
    job_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.control")),
):
    job = db.query(AutomationJob).filter(AutomationJob.id == job_id, AutomationJob.tenant_id == current_user["tenant_id"]).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    db.delete(job)
    _record_lab_action(
        db, current_user, "automation_job_deleted", "automation_job", job_id,
        {"name": job.name, "command": job.command},
    )
    return {"status": "deleted", "job_id": job_id}


@router.get("/jobs/{job_id}/logs")
def job_logs(job_id: int, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    logs = db.query(AutomationExecutionLog).filter(AutomationExecutionLog.job_id == job_id, AutomationExecutionLog.tenant_id == current_user["tenant_id"]).order_by(AutomationExecutionLog.started_at.desc()).all()
    return [
        {
            "id": l.id,
            "status": l.status,
            "output": l.output,
            "started_at": l.started_at,
            "finished_at": l.finished_at,
        }
        for l in logs
    ]
