import asyncio
import logging
from datetime import datetime, timezone

from backend import models_db
from backend.database import SessionLocal, Zone
from backend.models.digital_twin import DigitalTwinDevice
from backend.models.safety import SafetyEvent, SafetyRule
from backend.services.automation_scheduler import check_safety_for_tenant
from backend.services.device_safety import (
    command_block_reason,
    command_parameters_block_reason,
    command_requires_confirmation,
    reserve_command_slot,
)
from ai.robotics_connector import OPERATION_TYPE_MAP

logger = logging.getLogger(__name__)


def _record_task_audit(db, task, robot, event_type, outcome, decision, block=None):
    from backend.audit_utils import record_actor_audit_event
    from backend.blockchain_connector import get_blockchain_connector

    details = {
        "task_id": task.task_id,
        "command_id": task.task_id,
        "operation_type": task.operation_type,
        "robot_id": robot.device_id if robot else task.requested_robot_id,
        "decision": decision,
        "confirmation_required": bool(
            robot is None
            or command_requires_confirmation(robot, str(task.operation_type or ""))
        ),
        "operator_confirmed": bool(task.operator_confirmed),
        "input_references": list((task.task_metadata or {}).get("input_references") or []),
        "acknowledgment": {
            "status": "not_dispatched" if block else "simulation_only"
        },
    }
    if block:
        category, reason = block
        details.update({"block_category": category, "block_reason": reason})
        if category == "safety":
            rule_id = check_safety_for_tenant(db, task.tenant_id)[2]
            if rule_id is not None:
                rule = db.query(SafetyRule).filter(
                    SafetyRule.id == rule_id,
                    SafetyRule.tenant_id == task.tenant_id,
                ).first()
                details["rule_id"] = rule_id
                if rule:
                    details["rule_version"] = rule.version
                event = db.query(SafetyEvent).filter(
                    SafetyEvent.tenant_id == task.tenant_id,
                    SafetyEvent.rule_id == rule_id,
                    SafetyEvent.rule_version == rule.version if rule else True,
                ).order_by(SafetyEvent.created_at.desc()).first()
                if event and event.input_reference:
                    details["input_references"].append(event.input_reference)

    record_actor_audit_event(
        db,
        task.tenant_id,
        {"id": None, "email": "robot_task_worker"},
        event_type,
        "scheduled_robotic_task",
        task.task_id,
        details,
        blockchain=get_blockchain_connector(),
        outcome=outcome,
    )


def _resolve_robot(db, task) -> tuple[DigitalTwinDevice | None, str | None]:
    operation = str(task.operation_type or "").strip().upper()
    if operation not in OPERATION_TYPE_MAP:
        return None, f"command: Unsupported robot operation: {operation or '(empty)'}"

    robots = (
        db.query(DigitalTwinDevice)
        .filter(
            DigitalTwinDevice.tenant_id == task.tenant_id,
            DigitalTwinDevice.kind == "robot",
            DigitalTwinDevice.simulation_enabled.is_(True),
        )
        .order_by(DigitalTwinDevice.id)
        .all()
    )
    requested_id = str(task.requested_robot_id).strip() if task.requested_robot_id else None
    if requested_id:
        robots = [
            robot for robot in robots
            if robot.device_id == requested_id or str(robot.id) == requested_id
        ]

    blocked_reason = None
    for robot in robots:
        state = robot.state or {}
        if state.get("active_task_id"):
            continue
        block = _robot_task_block_reason(db, robot, task)
        if block:
            blocked_reason = f"{block[0]}: {block[1]}"
            continue
        if command_requires_confirmation(robot, operation) and not task.operator_confirmed:
            blocked_reason = (
                "confirmation: Operator confirmation was not recorded for this robot task"
            )
            continue
        rate_block = reserve_command_slot(
            db, robot, task.tenant_id, operation
        )
        if rate_block:
            blocked_reason = f"{rate_block[0]}: {rate_block[1]}"
            continue
        return robot, None
    return None, blocked_reason


def _robot_task_block_reason(db, robot, task):
    block = command_block_reason(
        db,
        robot,
        task.tenant_id,
        allowed_control_modes={"automation"},
    )
    if block:
        return block
    operation = str(task.operation_type or "").strip().upper()
    if operation not in OPERATION_TYPE_MAP:
        return "command", f"Unsupported robot operation: {operation or '(empty)'}"
    policy = robot.automation_policy if isinstance(robot.automation_policy, dict) else {}
    allowed_operations = policy.get("allowed_robot_operations")
    if isinstance(allowed_operations, list) and operation not in {
        str(item).upper() for item in allowed_operations
    }:
        return "configuration", "Robot operation is not enabled by device policy"
    return command_parameters_block_reason(
        robot, _numeric_robot_parameters(task.task_detail or {})
    )


def _numeric_robot_parameters(value, prefix: str = "") -> dict[str, int | float]:
    parameters: dict[str, int | float] = {}
    if isinstance(value, dict):
        for key, child in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            parameters.update(_numeric_robot_parameters(child, path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            path = f"{prefix}.{index}" if prefix else str(index)
            parameters.update(_numeric_robot_parameters(child, path))
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if prefix:
            parameters[prefix] = value
    return parameters


def _task_target_zone(db, task):
    if not task.zone_id:
        return None
    try:
        zone_id = int(task.zone_id)
    except (TypeError, ValueError):
        return None
    return db.query(Zone).filter(
        Zone.id == zone_id,
        Zone.tenant_id == task.tenant_id,
    ).first()


def _robot_snapshot(robot: DigitalTwinDevice) -> dict:
    return {
        "id": robot.id,
        "device_id": robot.device_id,
        "tenant_id": robot.tenant_id,
        "zone_id": robot.zone_id,
        "name": robot.name,
        "kind": robot.kind,
        "device_type": robot.device_type,
        "status": robot.status,
        "control_mode": robot.control_mode,
        "position": robot.position or {"x": 0.0, "y": 0.0, "z": 0.0},
        "state": robot.state or {},
        "last_updated": robot.last_updated.isoformat() if robot.last_updated else datetime.utcnow().isoformat(),
    }


async def _emit_transition(event_payload: dict, robot_payload: dict | None) -> None:
    from backend.realtime import emit_tenant_event

    await emit_tenant_event("robot:task_update", event_payload, event_payload["tenant_id"])
    if robot_payload:
        await emit_tenant_event(
            "digital_twin:device_update",
            robot_payload,
            robot_payload["tenant_id"],
        )


def _transition_task(db, task_id: int, expected_status: str, new_status: str):
    task = db.query(models_db.ScheduledRoboticTask).filter(
        models_db.ScheduledRoboticTask.id == task_id,
        models_db.ScheduledRoboticTask.status == expected_status,
    ).first()
    if task is None:
        return None

    robot = None
    if new_status == "assigned":
        robot, blocked_reason = _resolve_robot(db, task)
        if robot is None:
            task.status = "conflicted"
            task.conflict_reason = blocked_reason or (
                f"No available tenant-owned simulated robot matches {task.requested_robot_id!r}."
            )
            reason_category = task.conflict_reason.partition(":")[0]
            category = reason_category if reason_category in {
                "authority", "availability", "command", "configuration",
                "confirmation", "freshness", "interlock", "rate_limit", "safety",
                "tenant",
            } else "availability"
            _record_task_audit(
                db, task, None, "robot_task_assignment_blocked", "blocked",
                "blocked", (category, task.conflict_reason),
            )
            db.commit()
            return task, None
        task.assigned_robot_id = robot.device_id
        task.assigned_time = datetime.utcnow()
        robot_state = dict(robot.state or {})
        robot_state.update({
            "active_task_id": task.task_id,
            "activity": "assigned",
            "task": {
                "task_id": task.task_id,
                "operation_type": task.operation_type,
                "zone_id": task.zone_id,
                "status": "assigned",
            },
        })
        robot.state = robot_state
    elif task.assigned_robot_id:
        robot = db.query(DigitalTwinDevice).filter(
            DigitalTwinDevice.tenant_id == task.tenant_id,
            DigitalTwinDevice.device_id == task.assigned_robot_id,
            DigitalTwinDevice.kind == "robot",
        ).first()
        if robot is None:
            task.status = "conflicted"
            task.conflict_reason = "The assigned simulated robot is no longer available."
            _record_task_audit(
                db, task, None, "robot_task_transition_blocked", "blocked",
                "blocked", ("availability", task.conflict_reason),
            )
            db.commit()
            return task, None
        robot_state = dict(robot.state or {})
        if new_status in {"in_progress", "completed"} and robot_state.get("active_task_id") != task.task_id:
            task.status = "conflicted"
            task.conflict_reason = "The robot stopped or no longer owns this task."
            _record_task_audit(
                db, task, robot, "robot_task_transition_blocked", "blocked",
                "blocked", ("ownership", task.conflict_reason),
            )
            db.commit()
            return task, None
        if new_status in {"in_progress", "completed"}:
            block = _robot_task_block_reason(db, robot, task)
            if block:
                task.status = "conflicted"
                task.conflict_reason = block[1]
                robot_state.pop("active_task_id", None)
                robot_state["activity"] = "stopped"
                robot_state["command_blocked_reason"] = block[1]
                robot.state = robot_state
                task.updated_at = datetime.utcnow()
                robot.last_updated = datetime.utcnow()
                _record_task_audit(
                    db, task, robot, "robot_task_transition_blocked", "blocked",
                    "blocked", block,
                )
                db.commit()
                db.refresh(robot)
                db.refresh(task)
                return task, robot
            operation = str(task.operation_type or "").strip().upper()
            if command_requires_confirmation(robot, operation) and not task.operator_confirmed:
                task.status = "conflicted"
                task.conflict_reason = "Operator confirmation is no longer valid for this robot task."
                robot_state.pop("active_task_id", None)
                robot_state["activity"] = "stopped"
                robot.state = robot_state
                task.updated_at = datetime.utcnow()
                robot.last_updated = datetime.utcnow()
                _record_task_audit(
                    db, task, robot, "robot_task_transition_blocked", "blocked",
                    "blocked", ("confirmation", task.conflict_reason),
                )
                db.commit()
                db.refresh(robot)
                db.refresh(task)
                return task, robot
            timeout_start = task.assigned_time or task.enqueue_time
            if timeout_start is not None:
                now = datetime.now(timezone.utc).replace(tzinfo=None)
                if timeout_start.tzinfo is not None:
                    timeout_start = timeout_start.astimezone(timezone.utc).replace(
                        tzinfo=None
                    )
                timeout_seconds = max(int(task.timeout_seconds or 60), 1)
                if (now - timeout_start).total_seconds() >= timeout_seconds:
                    reason = f"Robot task exceeded its {timeout_seconds}-second timeout."
                    task.status = "timed_out"
                    task.conflict_reason = reason
                    task.updated_at = now
                    timed_out_task = {
                        **dict(robot_state.get("task") or {}),
                        "task_id": task.task_id,
                        "operation_type": task.operation_type,
                        "zone_id": task.zone_id,
                        "status": "timed_out",
                    }
                    robot_state.pop("active_task_id", None)
                    robot_state.pop("task", None)
                    robot_state["activity"] = "stopped"
                    robot_state["command_blocked_reason"] = reason
                    robot_state["last_task"] = timed_out_task
                    robot.state = robot_state
                    robot.last_updated = now
                    _record_task_audit(
                        db,
                        task,
                        robot,
                        "robot_task_timed_out",
                        "timeout",
                        "timed_out",
                        ("timeout", reason),
                    )
                    db.commit()
                    db.refresh(robot)
                    db.refresh(task)
                    return task, robot
        robot_state["task"] = {
            **dict(robot_state.get("task") or {}),
            "task_id": task.task_id,
            "operation_type": task.operation_type,
            "zone_id": task.zone_id,
            "status": new_status,
        }
        if new_status == "in_progress":
            robot_state["activity"] = "working"
        elif new_status == "completed":
            robot_state.pop("active_task_id", None)
            robot_state["activity"] = "stationary"
            robot_state["last_task"] = robot_state.pop("task")
            zone = _task_target_zone(db, task)
            if zone:
                robot.zone_id = zone.id
                spatial_position = dict(zone.spatial_position or {})
                if all(axis in spatial_position for axis in ("x", "y", "z")):
                    robot.position = spatial_position
        robot.state = robot_state

    task.status = new_status
    task.updated_at = datetime.utcnow()
    if robot:
        robot.last_updated = datetime.utcnow()
    _record_task_audit(
        db,
        task,
        robot,
        "robot_task_" + new_status,
        "simulation",
        new_status,
    )
    db.commit()
    if robot:
        db.refresh(robot)
    db.refresh(task)
    return task, robot


def _task_event(task) -> dict:
    return {
        "task_id": task.task_id,
        "status": task.status,
        "assigned_robot_id": task.assigned_robot_id,
        "tenant_id": task.tenant_id,
        "operation_type": task.operation_type,
        "timestamp": datetime.utcnow().isoformat(),
    }


async def robot_task_worker(poll_interval: float = 2.0):
    """Execute queued tasks only on persisted, available robots in the task tenant."""
    while True:
        try:
            with SessionLocal() as db:
                pending_ids = [
                    row[0] for row in db.query(models_db.ScheduledRoboticTask.id)
                    .filter(models_db.ScheduledRoboticTask.status == "pending")
                    .order_by(models_db.ScheduledRoboticTask.priority.desc(),
                              models_db.ScheduledRoboticTask.enqueue_time.asc())
                    .all()
                ]

            for task_id in pending_ids:
                with SessionLocal() as db:
                    result = _transition_task(db, task_id, "pending", "assigned")
                    if result is None:
                        continue
                    task, robot = result
                    assigned_event = _task_event(task)
                    robot_snapshot = _robot_snapshot(robot) if robot else None
                await _emit_transition(assigned_event, robot_snapshot)
                if not robot:
                    continue

                await asyncio.sleep(0.25)
                with SessionLocal() as db:
                    result = _transition_task(db, task_id, "assigned", "in_progress")
                    if result is None:
                        continue
                    task, robot = result
                    progress_event = _task_event(task)
                    robot_snapshot = _robot_snapshot(robot) if robot else None
                await _emit_transition(progress_event, robot_snapshot)

                await asyncio.sleep(0.5)
                with SessionLocal() as db:
                    result = _transition_task(db, task_id, "in_progress", "completed")
                    if result is None:
                        continue
                    task, robot = result
                    completed_event = _task_event(task)
                    robot_snapshot = _robot_snapshot(robot) if robot else None
                await _emit_transition(completed_event, robot_snapshot)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Error in robot task worker cycle")

        await asyncio.sleep(poll_interval)
