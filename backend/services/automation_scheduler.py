"""
Simple automation scheduler and job-runner for demo/testing.

This module provides a background task that polls for pending jobs
and executes them (simulated). Designed to be lightweight and
easy to reason about for Day 63 work.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from backend.database import SessionLocal, Zone
from backend.models.lab_automation import AutomationDevice, AutomationJob, AutomationExecutionLog
from backend.models.hvac_schedule import HVACSchedule
from backend.models.safety import SafetyRule, SafetyEvent, EmergencyStop
from backend.models.digital_twin import DigitalTwinDevice
from backend import models_db as models_db
from backend.services import broadcast
from backend import realtime
from backend import models_scene as scene_models
try:
    from croniter import croniter
except Exception:
    croniter = None

logger = logging.getLogger(__name__)


def _block_hvac_schedule(
    session,
    schedule: HVACSchedule,
    category: str,
    reason: str,
    rule_id: int | None = None,
    device_id: int | None = None,
):
    command_id = str(uuid4())
    rule = None
    input_reference = None
    if rule_id is not None:
        rule = session.query(SafetyRule).filter(
            SafetyRule.id == rule_id,
            SafetyRule.tenant_id == schedule.tenant_id,
        ).first()
        source_event = session.query(SafetyEvent).filter(
            SafetyEvent.tenant_id == schedule.tenant_id,
            SafetyEvent.rule_id == rule_id,
            SafetyEvent.input_reference.isnot(None),
            SafetyEvent.rule_version == rule.version if rule is not None else True,
        ).order_by(SafetyEvent.created_at.desc()).first()
        input_reference = source_event.input_reference if source_event else None
    event = SafetyEvent(
        tenant_id=schedule.tenant_id,
        rule_id=rule_id,
        message=f"Schedule {schedule.id} blocked: {reason}",
        severity="critical",
        rule_version=rule.version if rule is not None else None,
        input_reference=input_reference,
        decision="blocked",
        idempotency_key=command_id,
    )
    schedule.enabled = False
    session.add(event)
    session.add(schedule)
    session.flush()

    from backend.audit_utils import record_actor_audit_event
    from backend.blockchain_connector import get_blockchain_connector

    from backend.services.device_safety import command_audit_details

    details = command_audit_details(
        session,
        schedule.tenant_id,
        command_id=command_id,
        command="set_setpoint",
        parameters={"setpoint": schedule.setpoint},
        decision="blocked",
        category=category,
        reason=reason,
        confirmation_required=True,
        operator_confirmed=bool(schedule.operator_confirmed),
        rule_id=rule_id,
    )
    details.update({"schedule_id": schedule.id, "device_id": device_id})
    record_actor_audit_event(
        session,
        schedule.tenant_id,
        {"id": None, "email": "automation_scheduler"},
        "hvac_schedule_command_blocked",
        "hvac_schedule",
        schedule.id,
        details,
        blockchain=get_blockchain_connector(),
        outcome="blocked",
    )
    session.commit()


async def _execute_job(session, job: AutomationJob):
    """Execute a job (simulation) and write execution logs."""
    from backend.services.device_safety import (
        command_audit_details,
        command_block_reason,
        command_requires_confirmation,
        reserve_command_slot,
    )

    command_id = str(uuid4())
    log = None
    try:
        logger.info(f"Executing job id={job.id} name={job.name}")
        device = None
        if job.device_id is not None:
            device = session.query(AutomationDevice).filter(
                AutomationDevice.id == job.device_id,
                AutomationDevice.tenant_id == job.tenant_id,
            ).first()
        safety_result = check_safety_for_tenant(session, job.tenant_id)
        block = None
        if device is not None:
            block = command_block_reason(
                session,
                device,
                job.tenant_id,
                safety_result=safety_result,
                command=str(job.command or ""),
                parameters=job.parameters or {},
            )
            if (
                block is None
                and command_requires_confirmation(device, str(job.command or ""))
                and not job.operator_confirmed
            ):
                block = (
                    "confirmation",
                    "Operator confirmation was not recorded for this scheduled device command",
                )
            if block is None:
                block = reserve_command_slot(
                    session,
                    device,
                    job.tenant_id,
                    str(job.command or ""),
                )
        elif job.device_id is not None:
            existing_device = session.query(AutomationDevice.id).filter(
                AutomationDevice.id == job.device_id,
            ).first()
            block = (
                ("tenant", "Device does not belong to this tenant")
                if existing_device
                else ("availability", "Scheduled device is unavailable")
            )
        elif safety_result[0]:
            block = ("safety", f"Command blocked by safety: {safety_result[1]}")
        if job.device_id is None:
            block = ("availability", "Device-less automation jobs cannot be dispatched")

        if block:
            category, reason = block
            rule_id = safety_result[2] if category == "safety" else None
            logger.warning(f"Job id={job.id} blocked at execution time: {reason}")
            job.status = "blocked"
            session.add(job)
            rule = None
            input_reference = None
            if rule_id is not None:
                rule = session.query(SafetyRule).filter(
                    SafetyRule.id == rule_id,
                    SafetyRule.tenant_id == job.tenant_id,
                ).first()
                source_event = session.query(SafetyEvent).filter(
                    SafetyEvent.tenant_id == job.tenant_id,
                    SafetyEvent.rule_id == rule_id,
                    SafetyEvent.input_reference.isnot(None),
                    SafetyEvent.rule_version == rule.version if rule is not None else True,
                ).order_by(SafetyEvent.created_at.desc()).first()
                input_reference = source_event.input_reference if source_event else None
            evt = SafetyEvent(
                tenant_id=job.tenant_id,
                rule_id=rule_id,
                message=f"Job {job.id} blocked at execution: {reason}",
                severity="critical",
                rule_version=rule.version if rule is not None else None,
                input_reference=input_reference,
                decision="blocked",
                idempotency_key=command_id,
            )
            session.add(evt)
            from backend.audit_utils import record_actor_audit_event
            from backend.blockchain_connector import get_blockchain_connector
            from backend.services.device_safety import command_audit_details

            details = command_audit_details(
                session,
                job.tenant_id,
                command_id=command_id,
                command=str(job.command or ""),
                parameters=job.parameters or {},
                decision="blocked",
                category=category,
                reason=reason,
                confirmation_required=bool(
                    device is not None
                    and command_requires_confirmation(device, str(job.command or ""))
                ),
                operator_confirmed=bool(job.operator_confirmed),
                rule_id=rule_id,
            )
            details.update({
                "job_id": job.id,
                "device_id": job.device_id,
            })
            record_actor_audit_event(
                session,
                job.tenant_id,
                {"id": None, "email": "automation_scheduler"},
                "automation_job_command_blocked",
                "automation_job",
                job.id,
                details,
                blockchain=get_blockchain_connector(),
                outcome="blocked",
            )
            session.commit()
            try:
                await broadcast.publish({
                    "type": "safety_event",
                    "tenant_id": job.tenant_id,
                    "message": evt.message,
                    "severity": evt.severity,
                    "source": "scheduler",
                })
            except Exception:
                logger.exception("Failed to publish safety event")
            return

        job.status = "running"
        session.add(job)
        session.commit()

        log = AutomationExecutionLog(
            job_id=job.id,
            device_id=job.device_id,
            tenant_id=job.tenant_id,
            status="started",
            started_at=datetime.utcnow(),
        )
        session.add(log)
        session.commit()

        payload = {
            "job_id": job.id,
            "command_id": command_id,
            "device_id": job.device_id,
            "tenant_id": job.tenant_id,
            "command": job.command,
            "parameters": job.parameters or {},
            "source": "simulation",
        }
        await realtime.emit_tenant_event(
            "automation:job",
            payload,
            job.tenant_id,
        )
        from backend.audit_utils import record_actor_audit_event
        from backend.blockchain_connector import get_blockchain_connector

        record_actor_audit_event(
            session,
            job.tenant_id,
            {"id": None, "email": "automation_scheduler"},
            "automation_job_command_accepted",
            "automation_job",
            job.id,
            {
                **command_audit_details(
                    session,
                    job.tenant_id,
                    command_id=command_id,
                    command=str(job.command or ""),
                    parameters=job.parameters or {},
                    decision="accepted_for_simulation",
                    confirmation_required=bool(
                        device is not None
                        and command_requires_confirmation(device, str(job.command or ""))
                    ),
                    operator_confirmed=bool(job.operator_confirmed),
                    acknowledgment={
                        "status": "simulation_only",
                        "physical_acknowledgment": "unavailable",
                    },
                ),
                **payload,
            },
            blockchain=get_blockchain_connector(),
            outcome="simulation",
        )
        session.commit()

        # Apply simple effects for jobs that target scene entities (demo automation)
        try:
            if job.device_id:
                # interpret parameters for simple move: {dx, dy, dz}
                dx = (job.parameters or {}).get("dx") or (job.parameters or {}).get("x_delta") or 0
                dy = (job.parameters or {}).get("dy") or (job.parameters or {}).get("y_delta") or 0
                dz = (job.parameters or {}).get("dz") or (job.parameters or {}).get("z_delta") or 0
                ent = session.query(scene_models.SceneEntity).filter(scene_models.SceneEntity.id == job.device_id).first()
                if ent:
                    ent.x = (ent.x or 0) + float(dx)
                    ent.y = (ent.y or 0) + float(dy)
                    ent.z = (ent.z or 0) + float(dz)
                    session.add(ent)
                    session.commit()
                    session.refresh(ent)
                    # broadcast updated entity to clients
                    try:
                        await realtime.emit_tenant_event("scene:entity_update", {
                            "id": ent.id,
                            "name": ent.name,
                            "type": ent.type,
                            "x": ent.x,
                            "y": ent.y,
                            "z": ent.z,
                            "rotation": ent.rotation,
                            "state": ent.state or {},
                            "tenant_id": job.tenant_id,
                        }, job.tenant_id)
                    except Exception:
                        logger.exception("Failed to broadcast entity update after job execution")
        except Exception:
            logger.exception("Failed to apply job effects to scene entity")

        # Simulate doing work
        await asyncio.sleep(2)

        # Mark success
        log.status = "success"
        log.output = (
            f"Simulated execution of '{job.command}' "
            f"(command_id={command_id}; physical acknowledgment unavailable)"
        )
        log.finished_at = datetime.utcnow()
        session.add(log)

        job.status = "completed"
        if job.recurring:
            # Prefer cron expressions when available
            if job.cron and croniter is not None:
                try:
                    base = job.scheduled_at or datetime.utcnow()
                    it = croniter(job.cron, base)
                    job.scheduled_at = it.get_next(datetime)
                    job.status = "pending"
                except Exception:
                    # Fallback to daily recurrence if cron parsing fails
                    job.scheduled_at = (job.scheduled_at or datetime.utcnow()) + timedelta(days=1)
                    job.status = "pending"
            else:
                # Simple recurring behaviour: schedule next occurrence +24h
                job.scheduled_at = (job.scheduled_at or datetime.utcnow()) + timedelta(days=1)
                job.status = "pending"
        session.add(job)
        record_actor_audit_event(
            session,
            job.tenant_id,
            {"id": None, "email": "automation_scheduler"},
            "automation_job_command_simulated",
            "automation_job",
            job.id,
            {
                **command_audit_details(
                    session,
                    job.tenant_id,
                    command_id=command_id,
                    command=str(job.command or ""),
                    parameters=job.parameters or {},
                    decision="simulated",
                    confirmation_required=bool(
                        device is not None
                        and command_requires_confirmation(device, str(job.command or ""))
                    ),
                    operator_confirmed=bool(job.operator_confirmed),
                    acknowledgment={
                        "status": "simulation_only",
                        "physical_acknowledgment": "unavailable",
                    },
                ),
                "job_id": job.id,
                "device_id": job.device_id,
            },
            blockchain=get_blockchain_connector(),
            outcome="simulation",
        )
        session.commit()
        logger.info(f"Job id={job.id} completed")
    except Exception as exc:
        logger.exception("Job execution failed: %s", exc)
        try:
            if log is not None:
                log.status = "failure"
                log.finished_at = datetime.utcnow()
                log.output = f"Simulation failed (command_id={command_id})"
                session.add(log)
            job.status = "failed"
            session.add(job)
            from backend.audit_utils import record_actor_audit_event
            from backend.blockchain_connector import get_blockchain_connector

            record_actor_audit_event(
                session,
                job.tenant_id,
                {"id": None, "email": "automation_scheduler"},
                "automation_job_command_failed",
                "automation_job",
                job.id,
                {
                    **command_audit_details(
                        session,
                        job.tenant_id,
                        command_id=command_id,
                        command=str(job.command or ""),
                        parameters=job.parameters or {},
                        decision="failed",
                        category="execution",
                        reason=str(exc),
                        operator_confirmed=bool(job.operator_confirmed),
                        acknowledgment={"status": "not_available"},
                    ),
                    "job_id": job.id,
                    "device_id": job.device_id,
                },
                blockchain=get_blockchain_connector(),
                outcome="failure",
            )
            session.commit()
        except Exception:
            session.rollback()


async def _poll_loop(stop_event: asyncio.Event):
    """Polling loop that looks for due jobs and executes them."""
    logger.info("Automation scheduler started")
    try:
        while not stop_event.is_set():
            try:
                session = SessionLocal()
                now = datetime.utcnow()
                # First, handle HVAC schedules: create AutomationJob entries for due schedules
                due_schedules = (
                    session.query(HVACSchedule)
                    .filter(HVACSchedule.enabled == True)
                    .filter(HVACSchedule.scheduled_at <= now)
                    .all()
                )
                for sched in due_schedules:
                    try:
                        # Safety check: if estop active or rules violated, create event and skip
                        blocked, reason, rule_id = check_safety_for_tenant(session, sched.tenant_id)
                        if blocked:
                            _block_hvac_schedule(
                                session, sched, "safety", reason, rule_id=rule_id
                            )
                            try:
                                await broadcast.publish({
                                    "type": "safety_event",
                                    "tenant_id": sched.tenant_id,
                                    "message": f"Schedule {sched.id} blocked: {reason}",
                                    "severity": "critical",
                                    "source": "scheduler",
                                })
                            except Exception:
                                logger.exception("Failed to publish schedule safety event")
                            continue

                        zone = session.query(Zone).filter(
                            Zone.id == sched.zone_id,
                            Zone.tenant_id == sched.tenant_id,
                        ).first()
                        if zone is None:
                            _block_hvac_schedule(
                                session,
                                sched,
                                "tenant",
                                "Schedule zone does not belong to this tenant",
                            )
                            continue

                        zone_devices = session.query(AutomationDevice).filter(
                            AutomationDevice.tenant_id == sched.tenant_id,
                            AutomationDevice.zone_id == sched.zone_id,
                        ).order_by(AutomationDevice.id).all()
                        if len(zone_devices) != 1:
                            _block_hvac_schedule(
                                session,
                                sched,
                                "availability",
                                "Zone must have exactly one registered automation device",
                            )
                            continue

                        device = zone_devices[0]
                        from backend.services.device_safety import (
                            command_audit_details,
                            command_block_reason,
                            command_requires_confirmation,
                        )

                        command_block = command_block_reason(
                            session,
                            device,
                            sched.tenant_id,
                            safety_result=(False, "", None),
                            command="set_setpoint",
                            parameters={"setpoint": sched.setpoint},
                        )
                        if command_block is not None:
                            category, block_reason = command_block
                            _block_hvac_schedule(
                                session,
                                sched,
                                category,
                                block_reason,
                                device_id=device.id,
                            )
                            continue
                        if (
                            command_requires_confirmation(device, "set_setpoint")
                            and not sched.operator_confirmed
                        ):
                            _block_hvac_schedule(
                                session,
                                sched,
                                "confirmation",
                                "Operator confirmation was not recorded for this scheduled setpoint",
                                device_id=device.id,
                            )
                            continue

                        job = AutomationJob(
                            tenant_id=sched.tenant_id,
                            device_id=device.id,
                            name=f"HVAC: {sched.name}",
                            command="set_setpoint",
                            parameters={"setpoint": sched.setpoint},
                            scheduled_at=now,
                            recurring=False,
                            operator_confirmed=bool(sched.operator_confirmed),
                            status="pending",
                        )
                        session.add(job)
                        session.flush()
                        command_id = str(uuid4())
                        from backend.audit_utils import record_actor_audit_event
                        from backend.blockchain_connector import get_blockchain_connector

                        record_actor_audit_event(
                            session,
                            sched.tenant_id,
                            {"id": None, "email": "automation_scheduler"},
                            "hvac_schedule_command_scheduled",
                            "automation_job",
                            job.id,
                            {
                                **command_audit_details(
                                    session,
                                    sched.tenant_id,
                                    command_id=command_id,
                                    command="set_setpoint",
                                    parameters={"setpoint": sched.setpoint},
                                    decision="scheduled_for_simulation",
                                    confirmation_required=command_requires_confirmation(
                                        device, "set_setpoint"
                                    ),
                                    operator_confirmed=bool(sched.operator_confirmed),
                                    acknowledgment={"status": "queued"},
                                ),
                                "schedule_id": sched.id,
                                "device_id": device.id,
                            },
                            blockchain=get_blockchain_connector(),
                            outcome="scheduled",
                        )
                        # update next run or disable
                        if sched.recurring and sched.interval_days:
                            sched.scheduled_at = sched.scheduled_at + timedelta(days=sched.interval_days)
                        else:
                            sched.enabled = False
                        session.add(sched)
                        session.commit()
                    except Exception:
                        session.rollback()
                        logger.exception(
                            "Failed to process HVAC schedule id=%s", sched.id
                        )

                from sqlalchemy import or_

                pending_jobs = (
                    session.query(AutomationJob)
                    .filter(AutomationJob.status == "pending")
                    .filter(or_(AutomationJob.scheduled_at == None, AutomationJob.scheduled_at <= now))
                    .all()
                )
                for job in pending_jobs:
                    await _execute_job(session, job)
            except Exception as e:
                logger.exception("Error in scheduler poll loop: %s", e)
            finally:
                try:
                    session.close()
                except Exception:
                    pass

            try:
                await asyncio.wait_for(stop_event.wait(), timeout=5)
            except asyncio.TimeoutError:
                pass

    except asyncio.CancelledError:
        logger.info("Automation scheduler cancelled")


def check_safety_for_tenant(session, tenant_id: int):
    """Return (blocked: bool, reason: str, rule_id: Optional[int])"""
    # Check emergency stop
    est = session.query(EmergencyStop).filter(EmergencyStop.tenant_id == tenant_id).first()
    if est and est.active:
        return True, f"Emergency Stop active: {est.reason}", None

    # Check safety rules
    rules = (
        session.query(SafetyRule)
        .filter(SafetyRule.tenant_id == tenant_id, SafetyRule.enabled == True)
        .order_by(SafetyRule.id)
        .all()
    )
    for rule in rules:
        # Find sensors of matching type for this tenant
        sensors = session.query(models_db.Sensor).filter(models_db.Sensor.tenant_id == tenant_id).filter(models_db.Sensor.type.ilike(f"%{rule.sensor_type}%")).all()
        for s in sensors:
            last = s.last_reading or {}
            # metric path e.g., 'co2.ppm' or 'value'
            parts = rule.metric.split('.')
            val = last
            try:
                for p in parts:
                    if isinstance(val, dict):
                        val = val.get(p)
                    else:
                        val = None
                        break
            except Exception:
                val = None
            if val is None:
                continue
            try:
                v = float(val)
            except Exception:
                continue
            if rule.operator == 'gt' and v > rule.threshold:
                return True, f"Rule '{rule.name}' violated: {rule.metric}={v} > {rule.threshold}", rule.id
            if rule.operator == 'lt' and v < rule.threshold:
                return True, f"Rule '{rule.name}' violated: {rule.metric}={v} < {rule.threshold}", rule.id

    now = datetime.now(timezone.utc)
    twin_devices = session.query(DigitalTwinDevice).filter(
        DigitalTwinDevice.tenant_id == tenant_id,
        DigitalTwinDevice.kind == "sensor",
        DigitalTwinDevice.status == "online",
    ).all()
    rules_by_id = {rule.id: rule for rule in rules}
    for device in twin_devices:
        active_states = (device.state or {}).get("safety_rule_state") or {}
        if not isinstance(active_states, dict):
            continue
        for rule_id, active_state in active_states.items():
            try:
                rule = rules_by_id.get(int(rule_id))
            except (TypeError, ValueError):
                continue
            if (
                rule is None
                or not isinstance(active_state, dict)
                or not active_state.get("active")
                or active_state.get("version") != rule.version
            ):
                continue
            sampled_at = active_state.get("sampled_at")
            if not isinstance(sampled_at, str):
                continue
            try:
                sampled_at = datetime.fromisoformat(sampled_at.replace("Z", "+00:00"))
            except ValueError:
                continue
            if sampled_at.tzinfo is None:
                sampled_at = sampled_at.replace(tzinfo=timezone.utc)
            else:
                sampled_at = sampled_at.astimezone(timezone.utc)
            maximum_age = rule.window_seconds or 300
            sample_age = (now - sampled_at).total_seconds()
            if sample_age < 0 or sample_age > maximum_age:
                continue
            if rule.effective_at:
                effective_at = rule.effective_at
                effective_at = (
                    effective_at.replace(tzinfo=timezone.utc)
                    if effective_at.tzinfo is None
                    else effective_at.astimezone(timezone.utc)
                )
                if now < effective_at:
                    continue
            if rule.expires_at:
                expires_at = rule.expires_at
                expires_at = (
                    expires_at.replace(tzinfo=timezone.utc)
                    if expires_at.tzinfo is None
                    else expires_at.astimezone(timezone.utc)
                )
                if now >= expires_at:
                    continue
            return (
                True,
                f"Rule '{rule.name}' violated on {device.device_id}: "
                f"{active_state.get('observed_value')} {rule.operator} {rule.threshold}",
                rule.id,
            )
    return False, '', None


class AutomationScheduler:
    def __init__(self):
        self._task = None
        self._stop_event = asyncio.Event()

    def start(self):
        if self._task is None:
            self._stop_event = asyncio.Event()
            self._task = asyncio.create_task(_poll_loop(self._stop_event))
        return self._task

    async def stop(self):
        if self._task:
            self._stop_event.set()
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None


_global_scheduler = AutomationScheduler()


def get_scheduler():
    return _global_scheduler
