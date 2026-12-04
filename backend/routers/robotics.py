"""
Aegis Backend - Robotics Router

Exposes backend endpoints for robotic fleet management and control.
"""

import json
import importlib.util
import logging
import os
import sys
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session
from backend.dependencies import get_current_user, get_db, require_permission
from backend.config import settings
from backend.grpc_security import grpc_tls_settings_from_config, is_loopback_host
from backend.blockchain_connector import get_blockchain_connector
from backend.audit_utils import record_actor_audit_event, record_audit_event
from backend import crud, models_db, schemas
from backend.models.digital_twin import DigitalTwinDevice
from backend.services.automation_scheduler import check_safety_for_tenant
from backend.services.device_safety import (
    command_audit_details,
    command_block_reason,
    command_parameters_block_reason,
    command_requires_confirmation,
    reserve_command_slot,
)

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from ai.robotics_connector import OPERATION_TYPE_MAP, RoboticsConnector
from ai.task_scheduler import RoboticTask, TaskScheduler

router = APIRouter(prefix="/api/v1/robotics", tags=["Robotics"])

logger = logging.getLogger(__name__)

_robotics_connector = None

def get_robotics_connector() -> RoboticsConnector:
    global _robotics_connector
    if _robotics_connector is None:
        _robotics_connector = RoboticsConnector(
            host=settings.robotics_host,
            port=settings.robotics_port,
            timeout=settings.robotics_timeout,
            fallback_mode=settings.robotics_fallback_enabled,
            max_workers=settings.grpc_max_workers,
            keepalive_time_ms=settings.grpc_keepalive_time_ms,
            keepalive_timeout_ms=settings.grpc_keepalive_timeout_ms,
            max_concurrent_streams=settings.grpc_max_concurrent_streams,
            compression_enabled=settings.grpc_compression_enabled,
            tls=grpc_tls_settings_from_config(settings),
        )
    return _robotics_connector


_task_scheduler: Optional[TaskScheduler] = None

def get_task_scheduler() -> TaskScheduler:
    global _task_scheduler
    if _task_scheduler is None:
        _task_scheduler = TaskScheduler(get_robotics_connector())
    return _task_scheduler


def _record_robot_audit(db: Session, blockchain, tenant_id: int, event_type: str, metadata: Dict[str, Any]) -> None:
    record_audit_event(db, blockchain, tenant_id, event_type, metadata)


def _record_robot_actor_decision(
    db: Session,
    actor: dict,
    event_type: str,
    robot_id: str,
    details: Dict[str, Any],
    outcome: str,
) -> None:
    record_actor_audit_event(
        db,
        actor["tenant_id"],
        actor,
        event_type,
        "digital_twin_robot",
        robot_id,
        details,
        blockchain=get_blockchain_connector(),
        outcome=outcome,
    )


def _robot_block_category(db: Session, tenant_id: int, exc: HTTPException) -> str:
    if exc.status_code == 423:
        return "safety" if check_safety_for_tenant(db, tenant_id)[0] else "interlock"
    if exc.status_code == 428:
        return "confirmation"
    if exc.status_code == 429:
        return "rate_limit"
    if exc.status_code == 403:
        return "authorization"
    if exc.status_code == 404:
        return "availability"
    if exc.status_code == 409:
        return "authority" if "control mode" in str(exc.detail).lower() else "configuration"
    return "command"


def _ensure_robot_command_safety(
    db: Session,
    tenant_id: int,
    robot_id: str | None = None,
    allowed_control_modes: set[str] | None = None,
) -> DigitalTwinDevice | None:
    safety_result = check_safety_for_tenant(db, tenant_id)
    if safety_result[0]:
        raise HTTPException(
            status_code=423,
            detail=f"Command blocked by safety: {safety_result[1]}",
        )
    if robot_id is None:
        return
    device = _get_tenant_robot_device(db, tenant_id, robot_id)
    block = command_block_reason(
        db,
        device,
        tenant_id,
        allowed_control_modes=allowed_control_modes,
        safety_result=safety_result,
    )
    if block:
        category, reason = block
        raise HTTPException(
            status_code=423 if category in {"interlock", "safety"} else 409,
            detail=reason,
        )
    return device


def _get_tenant_robot_device(
    db: Session,
    tenant_id: int,
    robot_id: str,
) -> DigitalTwinDevice:
    identities = [DigitalTwinDevice.device_id == str(robot_id)]
    if str(robot_id).isdigit():
        identities.append(DigitalTwinDevice.id == int(robot_id))
    device = db.query(DigitalTwinDevice).filter(
        DigitalTwinDevice.tenant_id == tenant_id,
        DigitalTwinDevice.kind == "robot",
        or_(*identities),
    ).first()
    if device is None:
        raise HTTPException(
            status_code=404,
            detail="Robot is not registered to this tenant's digital twin",
        )
    return device


def _numeric_robot_parameters(value: Any, prefix: str = "") -> Dict[str, int | float]:
    parameters: Dict[str, int | float] = {}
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


def _robot_operation_block_reason(device: DigitalTwinDevice, operation: str, parameters: dict):
    normalized = operation.strip().upper()
    if normalized != "NAVIGATE" and normalized not in OPERATION_TYPE_MAP:
        return "command", f"Unsupported robot operation: {normalized or '(empty)'}"
    policy = device.automation_policy if isinstance(device.automation_policy, dict) else {}
    allowed = policy.get("allowed_robot_operations")
    if isinstance(allowed, list) and normalized not in {
            str(item).upper() for item in allowed
    }:
        return "configuration", "Robot operation is not explicitly enabled by device policy"
    if device.adapter_type != "simulation" and not isinstance(allowed, list):
        return "configuration", "Robot operation is not explicitly enabled by device policy"
    bounds_block = command_parameters_block_reason(device, parameters)
    if bounds_block:
        return bounds_block
    return None


def _robot_command_acknowledged(result: Dict[str, Any]) -> bool:
    if result.get("source") == "fallback":
        return False
    status = str(result.get("status", "")).lower()
    return (
        status in {"accepted", "success"}
        and result.get("accepted", True) is True
        and result.get("confirmed", True) is True
    )


def _record_legacy_robot_command_failure(
    db: Session,
    actor: dict,
    robot_id: str,
    command: str,
    result: Dict[str, Any],
    reason: str,
) -> None:
    _record_robot_actor_decision(
        db,
        actor,
        f"robot_{command.lower()}_failed",
        robot_id,
        command_audit_details(
            db,
            actor["tenant_id"],
            command_id=f"{command.lower()}:{uuid.uuid4()}",
            command=command,
            decision="failed",
            category="service_unavailable" if result.get("source") == "fallback" else "invalid_acknowledgment",
            reason=reason,
            acknowledgment={"status": "invalid", "response": result},
        ),
        "failure",
    )


def _require_grpc_connection(connector: RoboticsConnector, operation: str) -> None:
    if not connector.is_connected:
        raise HTTPException(
            status_code=503,
            detail=f"Robotics gRPC service is unavailable; {operation} was not dispatched",
        )

def _numeric_zone_id(zone_id: Optional[str]) -> int:
    return int(zone_id) if zone_id and zone_id.isdecimal() else 0


def _scheduled_task_to_dict(db_task: models_db.ScheduledRoboticTask) -> Dict[str, Any]:
    return {
        "task_id": db_task.task_id,
        "operation_type": db_task.operation_type,
        "requested_robot_id": db_task.requested_robot_id,
        "assigned_robot_id": db_task.assigned_robot_id,
        "zone_id": db_task.zone_id,
        "priority": db_task.priority,
        "task_detail": db_task.task_detail or {},
        "metadata": db_task.task_metadata or {},
        "timeout_seconds": db_task.timeout_seconds,
        "status": db_task.status,
        "operator_confirmed": bool(db_task.operator_confirmed),
        "conflict_reason": db_task.conflict_reason,
        "enqueue_time": db_task.enqueue_time.isoformat() if db_task.enqueue_time else None,
        "assigned_time": db_task.assigned_time.isoformat() if db_task.assigned_time else None,
        "created_at": db_task.created_at.isoformat() if db_task.created_at else None,
        "updated_at": db_task.updated_at.isoformat() if db_task.updated_at else None,
    }


# --- SCHEMAS ---

class RobotIdentityRequest(BaseModel):
    robot_id: str
    robot_type: str = "AEGIS_ROVER"
    firmware_version: Optional[str] = None
    model_year: Optional[int] = None
    capabilities: Optional[Dict[str, str]] = {}
    zone_id: Optional[int] = None

class RobotHealthQuery(BaseModel):
    robot_id: str
    robot_type: Optional[str] = None

class RoboticTaskRequest(BaseModel):
    task_id: str
    robot_id: str
    operation_type: str
    priority: Optional[int] = 5
    task_detail: Optional[Dict[str, Any]] = {}
    timeout_seconds: Optional[int] = 60
    metadata: Optional[Dict[str, str]] = {}
    confirmed: bool = False

class ScheduledTaskRequest(BaseModel):
    task_id: str
    operation_type: str
    robot_id: Optional[str] = None
    zone_id: Optional[str] = None
    priority: Optional[int] = 5
    task_detail: Optional[Dict[str, Any]] = {}
    timeout_seconds: Optional[int] = 60
    metadata: Optional[Dict[str, str]] = {}
    confirmed: bool = False

class SensorDataPayload(BaseModel):
    robot_id: str
    health: Dict[str, Any]
    environment: Dict[str, Any]
    observations: Optional[List[str]] = []
    timestamp_ms: Optional[int] = None
    zone_id: Optional[int] = None

class Coordinate3D(BaseModel):
    x: float
    y: float
    z: float

class NavigationCommandRequest(BaseModel):
    command_id: str
    robot_id: str
    destination: Coordinate3D
    waypoints: Optional[List[Coordinate3D]] = []
    speed_percent: float = Field(default=50.0, ge=0, le=100)
    use_obstacles_map: Optional[bool] = False
    timeout_seconds: Optional[int] = 60
    zone_id: Optional[str] = None
    confirmed: bool = False


class StandardResponse(BaseModel):
    status: str
    message: Optional[str] = None
    data: Optional[Dict[str, Any]] = None


class EstateStateSnapshotRequest(BaseModel):
    label: Optional[str] = None
    snapshot_id: Optional[str] = None


class EstateStateRecoveryRequest(BaseModel):
    snapshot_id: str


# --- ENDPOINTS ---

@router.get("/health", response_model=Dict[str, Any])
async def robotics_health(current_user=Depends(get_current_user)):
    connector = get_robotics_connector()
    healthy = connector.health_check()
    return {
        "status": "connected" if healthy else "disconnected",
        "connected": healthy,
        "source": "simulated_service" if healthy else "unavailable",
        "service_address": connector.address,
    }


@router.get("/integrations", response_model=Dict[str, Any])
def robotics_integrations(current_user=Depends(get_current_user)):
    """Report configured software transports without implying physical readiness."""
    connector = get_robotics_connector()
    from backend.routers.research import get_vryndara_connector

    vryndara_connector = get_vryndara_connector()
    vryndara_connected = vryndara_connector.health_check()
    ros2_available = importlib.util.find_spec("rclpy") is not None
    return {
        "execution_mode": "simulation",
        "fleet_grpc": {
            "address": connector.address,
            "connected": connector.is_connected,
            "status": "connected" if connector.is_connected else "disconnected",
            "transport_security": "loopback_only" if is_loopback_host(settings.robotics_host) else "mutual_tls",
            "description": "Aegis local simulated fleet contract; this is not a hardware connection.",
        },
        "vryndara_grpc": {
            "address": f"{settings.vryndara_host}:{settings.vryndara_port}",
            "connected": vryndara_connected,
            "status": "connected" if vryndara_connected else "offline",
            "description": "Transport health only; authenticated tenant-scoped round trips are not independently verified.",
        },
        "ros2": {
            "runtime_available": ros2_available,
            "hardware_control_enabled": False,
            "status": "awaiting_hardware_profile",
            "reason": "ROS 2 hardware control remains disabled until a robot model, ROS 2 distribution, topics/actions, and safety limits are configured.",
        },
    }

@router.post("/register", response_model=StandardResponse)
async def register_robot(request: RobotIdentityRequest, current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    connector = get_robotics_connector()
    _require_grpc_connection(connector, "robot registration")
    result = connector.register_robot(
        robot_id=request.robot_id,
        robot_type=request.robot_type,
        firmware_version=request.firmware_version,
        model_year=request.model_year,
        capabilities=request.capabilities,
        tenant_id=current_user["tenant_id"],
        zone_id=request.zone_id or 0,
    )
    if result.get("authenticated") is not True:
        raise HTTPException(status_code=502, detail="Robotics service did not authenticate the robot")
    blockchain = get_blockchain_connector()
    _record_robot_audit(
        db,
        blockchain,
        current_user["tenant_id"],
        "robot_registration",
        {
            "robot_id": request.robot_id,
            "robot_type": request.robot_type,
            "firmware_version": request.firmware_version,
            "model_year": request.model_year,
            "capabilities": request.capabilities,
            "result": result,
        },
    )
    return {
        "status": "success",
        "message": "Robot registration processed",
        "data": result,
    }

@router.post("/status", response_model=Dict[str, Any])
async def get_robot_status(request: RobotHealthQuery, current_user=Depends(get_current_user)):
    connector = get_robotics_connector()
    _require_grpc_connection(connector, "robot status lookup")
    result = connector.get_robot_health(
        robot_id=request.robot_id,
        robot_type=request.robot_type,
        tenant_id=current_user["tenant_id"],
    )
    if result.get("source") == "fallback":
        raise HTTPException(status_code=503, detail="Robotics status is unavailable")
    return result

@router.post("/tasks", response_model=StandardResponse)
async def send_robot_task(
    request: RoboticTaskRequest,
    current_user=Depends(require_permission("devices.control")),
    db: Session = Depends(get_db),
):
    operation = request.operation_type.strip().upper()
    device = None
    confirmation_required = False
    try:
        device = _ensure_robot_command_safety(
            db,
            current_user["tenant_id"],
            request.robot_id,
            allowed_control_modes={"manual"},
        )
        if device is None:
            raise HTTPException(status_code=404, detail="A registered robot is required")
        confirmation_required = command_requires_confirmation(device, operation)
        operation_block = _robot_operation_block_reason(
            device,
            operation,
            _numeric_robot_parameters(request.task_detail or {}),
        )
        if operation_block:
            category, reason = operation_block
            raise HTTPException(
                status_code=422 if category in {"command", "bounds"} else 409,
                detail=reason,
            )
        if confirmation_required and not request.confirmed:
            raise HTTPException(
                status_code=428,
                detail="Operator confirmation is required for this robot task",
            )
        rate_block = reserve_command_slot(
            db, device, current_user["tenant_id"], operation
        )
        if rate_block:
            raise HTTPException(status_code=429, detail=rate_block[1])
    except HTTPException as exc:
        category = _robot_block_category(db, current_user["tenant_id"], exc)
        _record_robot_actor_decision(
            db,
            current_user,
            "robot_task_command_blocked",
            request.robot_id,
            {
                **command_audit_details(
                    db,
                    current_user["tenant_id"],
                    command_id=request.task_id,
                    command=operation,
                    parameters=request.task_detail or {},
                    decision="blocked",
                    category=category,
                    reason=str(exc.detail),
                    confirmation_required=confirmation_required,
                    operator_confirmed=request.confirmed,
                    rule_id=(
                        check_safety_for_tenant(db, current_user["tenant_id"])[2]
                        if category == "safety"
                        else None
                    ),
                ),
                "task_id": request.task_id,
                "operation_type": operation,
            },
            "blocked",
        )
        raise

    connector = get_robotics_connector()
    try:
        _require_grpc_connection(connector, "robot task")
    except HTTPException as exc:
        _record_robot_actor_decision(
            db,
            current_user,
            "robot_task_command_failed",
            request.robot_id,
            {
                **command_audit_details(
                    db,
                    current_user["tenant_id"],
                    command_id=request.task_id,
                    command=operation,
                    parameters=request.task_detail or {},
                    decision="failed",
                    category="service_unavailable",
                    reason=str(exc.detail),
                    confirmation_required=confirmation_required,
                    operator_confirmed=request.confirmed,
                ),
                "task_id": request.task_id,
                "operation_type": operation,
            },
            "failure",
        )
        raise
    navigation = (request.task_detail or {}).get("navigation")
    result = connector.send_task(
        task_id=request.task_id,
        robot_id=request.robot_id,
        operation_type=operation,
        priority=request.priority,
        task_detail=request.task_detail,
        timeout_seconds=request.timeout_seconds,
        metadata=request.metadata,
        tenant_id=current_user["tenant_id"],
        zone_id=_numeric_zone_id(
            (navigation.get("zone_id") if isinstance(navigation, dict) else None)
            or (request.metadata or {}).get("zone_id")
        ),
    )
    if (
        result.get("source") == "fallback"
        or result.get("task_id") != request.task_id
        or result.get("result") != "SUCCESS"
    ):
        _record_robot_actor_decision(
            db,
            current_user,
            "robot_task_command_failed",
            request.robot_id,
            {
                **command_audit_details(
                    db,
                    current_user["tenant_id"],
                    command_id=request.task_id,
                    command=operation,
                    parameters=request.task_detail or {},
                    decision="failed",
                    category="invalid_acknowledgment",
                    reason="Robotics service returned an unsuccessful or mismatched task result",
                    confirmation_required=confirmation_required,
                    operator_confirmed=request.confirmed,
                    acknowledgment={"status": "invalid", "response": result},
                ),
                "task_id": request.task_id,
                "operation_type": operation,
                "response": result,
            },
            "failure",
        )
        raise HTTPException(status_code=502, detail="Robotics service did not accept the task")
    _record_robot_actor_decision(
        db,
        current_user,
        "robot_task_dispatched",
        request.robot_id,
        {
            **command_audit_details(
                db,
                current_user["tenant_id"],
                command_id=request.task_id,
                command=operation,
                parameters=request.task_detail or {},
                decision="accepted",
                confirmation_required=confirmation_required,
                operator_confirmed=request.confirmed,
                acknowledgment=result,
            ),
            "task_id": request.task_id,
            "operation_type": operation,
            "priority": request.priority,
            "task_detail": request.task_detail,
            "timeout_seconds": request.timeout_seconds,
            "metadata": request.metadata,
            "result": result,
        },
        "success",
    )
    return {
        "status": "accepted",
        "message": "Task accepted by the configured gRPC service; physical execution is not implied",
        "data": result,
    }

@router.post("/schedule/enqueue", response_model=StandardResponse)
async def enqueue_robot_task(
    request: ScheduledTaskRequest,
    current_user=Depends(require_permission("devices.control")),
    db: Session = Depends(get_db),
):
    operation = request.operation_type.strip().upper()
    device = None
    confirmation_required = request.robot_id is None
    try:
        if operation not in OPERATION_TYPE_MAP:
            raise HTTPException(
                status_code=422,
                detail=f"Unsupported robot operation: {operation}",
            )
        if request.robot_id:
            device = _ensure_robot_command_safety(
                db,
                current_user["tenant_id"],
                request.robot_id,
                allowed_control_modes={"automation"},
            )
            if device and (
                device.adapter_type != "simulation" or not device.simulation_enabled
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Legacy scheduled robotics tasks are restricted to simulation devices",
                )
        if device:
            confirmation_required = command_requires_confirmation(device, operation)
            operation_block = _robot_operation_block_reason(
                device,
                operation,
                _numeric_robot_parameters(request.task_detail or {}),
            )
            if operation_block:
                category, reason = operation_block
                raise HTTPException(
                    status_code=422 if category in {"command", "bounds"} else 409,
                    detail=reason,
                )
        if confirmation_required and not request.confirmed:
            raise HTTPException(
                status_code=428,
                detail="Operator confirmation is required for this scheduled robot task",
            )
    except HTTPException as exc:
        category = _robot_block_category(db, current_user["tenant_id"], exc)
        _record_robot_actor_decision(
            db,
            current_user,
            "robot_task_schedule_blocked",
            request.robot_id or request.task_id,
            {
                **command_audit_details(
                    db,
                    current_user["tenant_id"],
                    command_id=request.task_id,
                    command=operation,
                    parameters=request.task_detail or {},
                    decision="blocked",
                    category=category,
                    reason=str(exc.detail),
                    confirmation_required=confirmation_required,
                    operator_confirmed=request.confirmed,
                    rule_id=(
                        check_safety_for_tenant(db, current_user["tenant_id"])[2]
                        if category == "safety"
                        else None
                    ),
                ),
                "task_id": request.task_id,
                "operation_type": operation,
            },
            "blocked",
        )
        raise
    scheduled_request = schemas.ScheduledTaskCreate(
        task_id=request.task_id,
        operation_type=operation,
        requested_robot_id=request.robot_id,
        zone_id=request.zone_id,
        priority=request.priority or 5,
        task_detail=request.task_detail or {},
        metadata=request.metadata or {},
        timeout_seconds=request.timeout_seconds or 60,
        status="pending",
        operator_confirmed=request.confirmed,
    )
    try:
        db_task = crud.create_scheduled_task(db, scheduled_request, current_user["tenant_id"])
    except ValueError as err:
        _record_robot_actor_decision(
            db,
            current_user,
            "robot_task_schedule_blocked",
            request.robot_id or request.task_id,
            {
                **command_audit_details(
                    db,
                    current_user["tenant_id"],
                    command_id=request.task_id,
                    command=operation,
                    parameters=request.task_detail or {},
                    decision="blocked",
                    category="availability",
                    reason=str(err),
                    confirmation_required=confirmation_required,
                    operator_confirmed=request.confirmed,
                ),
                "task_id": request.task_id,
            },
            "blocked",
        )
        raise HTTPException(status_code=409, detail=str(err))

    scheduler = get_task_scheduler()
    scheduler.enqueue_task(
        RoboticTask(
            task_id=db_task.task_id,
            operation_type=db_task.operation_type,
            robot_id=db_task.requested_robot_id,
            zone_id=db_task.zone_id,
            priority=db_task.priority,
            task_detail=db_task.task_detail or {},
            metadata=db_task.task_metadata or {},
            timeout_seconds=db_task.timeout_seconds,
        )
    )

    blockchain = get_blockchain_connector()
    record_actor_audit_event(
        db,
        current_user["tenant_id"],
        current_user,
        "robot_task_scheduled",
        "robot_task",
        db_task.task_id,
        {
            **command_audit_details(
                db,
                current_user["tenant_id"],
                command_id=db_task.task_id,
                command=operation,
                parameters=db_task.task_detail or {},
                decision="queued",
                confirmation_required=confirmation_required,
                operator_confirmed=db_task.operator_confirmed,
                acknowledgment={"status": "queued"},
            ),
            "task_id": db_task.task_id,
            "operation_type": db_task.operation_type,
            "requested_robot_id": db_task.requested_robot_id,
            "zone_id": db_task.zone_id,
            "priority": db_task.priority,
            "task_detail": db_task.task_detail,
            "metadata": db_task.task_metadata,
        },
        blockchain=blockchain,
        outcome="success",
    )

    queue_length = len(crud.list_scheduled_tasks(db, current_user["tenant_id"]))
    return {
        "status": "success",
        "message": "Task enqueued for scheduling",
        "data": {
            "task_id": db_task.task_id,
            "command_id": db_task.task_id,
            "queue_length": queue_length,
        },
    }

@router.get("/schedule/queue", response_model=StandardResponse)
async def get_scheduled_task_queue(current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    db_tasks = crud.list_scheduled_tasks(db, current_user["tenant_id"])
    queue = [_scheduled_task_to_dict(task) for task in db_tasks]
    assigned = [task for task in queue if task["status"] == "assigned"]
    conflicted = [task for task in queue if task["status"] == "conflicted"]
    return {
        "status": "success",
        "message": "Task queue fetched",
        "data": {
            "queue_length": len(queue),
            "assigned": len(assigned),
            "conflicted": len(conflicted),
            "tasks": queue,
        },
    }

@router.post("/schedule/assign", response_model=StandardResponse)
async def assign_scheduled_tasks(
    current_user=Depends(require_permission("devices.control")),
    db: Session = Depends(get_db),
):
    db_tasks = crud.list_scheduled_tasks(db, current_user["tenant_id"], status="pending")
    dispatchable_tasks = []
    for db_task in db_tasks:
        block_reason = None
        block_category = None
        robot = None
        confirmation_required = not bool(db_task.requested_robot_id)
        if not db_task.requested_robot_id:
            block_reason = "A registered simulation robot must be selected before assignment"
            block_category = "availability"
        elif db_task.operation_type.upper() not in OPERATION_TYPE_MAP:
            block_reason = f"Unsupported robot operation: {db_task.operation_type}"
            block_category = "command"
        else:
            try:
                robot = _ensure_robot_command_safety(
                    db,
                    current_user["tenant_id"],
                    db_task.requested_robot_id,
                    allowed_control_modes={"automation"},
                )
            except HTTPException as exc:
                block_reason = str(exc.detail)
                block_category = _robot_block_category(
                    db, current_user["tenant_id"], exc
                )
        if block_reason is None and robot is not None:
            if robot.adapter_type != "simulation" or not robot.simulation_enabled:
                block_reason = "Legacy scheduled robotics tasks are restricted to simulation devices"
                block_category = "configuration"
            else:
                confirmation_required = command_requires_confirmation(
                    robot, db_task.operation_type
                )
                operation_block = _robot_operation_block_reason(
                    robot,
                    db_task.operation_type,
                    _numeric_robot_parameters(db_task.task_detail or {}),
                )
                if operation_block:
                    block_category, block_reason = operation_block
                elif confirmation_required and not db_task.operator_confirmed:
                    block_category = "confirmation"
                    block_reason = (
                        "Operator confirmation was not recorded for this scheduled robot task"
                    )
                else:
                    rate_block = reserve_command_slot(
                        db,
                        robot,
                        current_user["tenant_id"],
                        db_task.operation_type,
                    )
                    if rate_block:
                        block_category, block_reason = rate_block
        if block_reason:
            db_task.status = "conflicted"
            db_task.conflict_reason = block_reason[:255]
            db_task.updated_at = datetime.utcnow()
            db.add(db_task)
            record_actor_audit_event(
                db,
                current_user["tenant_id"],
                current_user,
                "robot_task_assignment_blocked",
                "robot_task",
                db_task.task_id,
                {
                    **command_audit_details(
                        db,
                        current_user["tenant_id"],
                        command_id=db_task.task_id,
                        command=db_task.operation_type,
                        parameters=db_task.task_detail or {},
                        decision="blocked",
                        category=block_category or "availability",
                        reason=block_reason,
                        confirmation_required=confirmation_required,
                        operator_confirmed=bool(db_task.operator_confirmed),
                        rule_id=(
                            check_safety_for_tenant(db, current_user["tenant_id"])[2]
                            if block_category == "safety"
                            else None
                        ),
                    ),
                    "task_id": db_task.task_id,
                    "robot_id": db_task.requested_robot_id,
                    "operation_type": db_task.operation_type,
                },
                blockchain=get_blockchain_connector(),
                outcome="blocked",
            )
        else:
            dispatchable_tasks.append(db_task)
    db.commit()

    task_map: Dict[str, models_db.ScheduledRoboticTask] = {}
    scheduler = TaskScheduler(get_robotics_connector())
    scheduler.queue = []

    for db_task in dispatchable_tasks:
        robot_task = RoboticTask(
            task_id=db_task.task_id,
            operation_type=db_task.operation_type,
            robot_id=db_task.requested_robot_id,
            zone_id=db_task.zone_id,
            priority=db_task.priority,
            task_detail=db_task.task_detail or {},
            metadata=db_task.task_metadata or {},
            timeout_seconds=db_task.timeout_seconds,
            status=db_task.status,
            enqueue_time=db_task.enqueue_time,
        )
        scheduler.queue.append(robot_task)
        task_map[robot_task.task_id] = db_task

    assigned = scheduler.assign_pending_tasks()

    for updated_task in scheduler.get_queue():
        db_task = task_map.get(updated_task.task_id)
        if not db_task:
            continue
        assigned_robot_id = updated_task.robot_id if updated_task.status == "assigned" else None
        crud.update_scheduled_task_status(
            db,
            db_task,
            updated_task.status,
            assigned_robot_id=assigned_robot_id,
            conflict_reason=updated_task.conflict_reason,
        )
        was_assigned = updated_task.status == "assigned"
        _record_robot_actor_decision(
            db,
            current_user,
            "robot_task_assigned" if was_assigned else "robot_task_assignment_blocked",
            updated_task.robot_id or db_task.requested_robot_id or db_task.task_id,
            {
                **command_audit_details(
                    db,
                    current_user["tenant_id"],
                    command_id=updated_task.task_id,
                    command=updated_task.operation_type,
                    parameters=updated_task.task_detail or {},
                    decision="assigned" if was_assigned else "blocked",
                    category=None if was_assigned else "availability",
                    reason=None if was_assigned else updated_task.conflict_reason,
                    confirmation_required=command_requires_confirmation(
                        db.query(DigitalTwinDevice).filter(
                            DigitalTwinDevice.tenant_id == current_user["tenant_id"],
                            DigitalTwinDevice.device_id == (
                                updated_task.robot_id or db_task.requested_robot_id
                            ),
                            DigitalTwinDevice.kind == "robot",
                        ).first(),
                        updated_task.operation_type,
                    ) if (updated_task.robot_id or db_task.requested_robot_id) else True,
                    operator_confirmed=bool(db_task.operator_confirmed),
                    acknowledgment={
                        "status": "assigned" if was_assigned else "not_dispatched"
                    },
                ),
                "task_id": updated_task.task_id,
                "robot_id": updated_task.robot_id,
            },
            "success" if was_assigned else "blocked",
        )

    assigned_task_ids = [
        task["task_id"] for task in assigned if task.get("status") == "assigned"
    ]
    queue_length = len(crud.list_scheduled_tasks(db, current_user["tenant_id"]))
    record_actor_audit_event(
        db,
        current_user["tenant_id"],
        current_user,
        "robot_task_assignment",
        "robot_task_batch",
        "scheduled",
        {
            "assigned_tasks": assigned_task_ids,
            "queue_length": queue_length,
            "attempts": assigned,
            "decision": "accepted" if assigned_task_ids else "blocked",
        },
        blockchain=get_blockchain_connector(),
        outcome="success" if assigned_task_ids else "blocked",
    )
    return {
        "status": "success",
        "message": "Pending scheduled tasks assigned",
        "data": {
            "assigned_count": len(assigned_task_ids),
            "assigned_tasks": assigned,
            "queue_length": queue_length,
        },
    }

@router.delete("/schedule/cancel/{task_id}", response_model=StandardResponse)
async def cancel_scheduled_task(task_id: str, current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    """Cancel a scheduled task if it's still pending."""
    # Check if task exists and belongs to tenant
    db_task = crud.get_scheduled_task_by_task_id(db, current_user["tenant_id"], task_id)
    if not db_task:
        raise HTTPException(status_code=404, detail="Scheduled task not found")

    # Only allow canceling pending tasks
    if db_task.status != "pending":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot cancel task with status '{db_task.status}'. Only pending tasks can be cancelled."
        )

    # Delete the task
    deleted = crud.delete_scheduled_task(db, current_user["tenant_id"], task_id)
    if not deleted:
        raise HTTPException(status_code=500, detail="Failed to cancel scheduled task")

    blockchain = get_blockchain_connector()
    _record_robot_audit(
        db,
        blockchain,
        current_user["tenant_id"],
        "robot_task_cancelled",
        {
            "task_id": task_id,
            "operation_type": db_task.operation_type,
            "reason": "user_cancelled",
        },
    )

    return {
        "status": "success",
        "message": "Scheduled task cancelled",
        "data": {
            "task_id": task_id,
            "operation_type": db_task.operation_type,
        },
    }

@router.post("/navigate", response_model=StandardResponse)
async def navigate_robot(
    request: NavigationCommandRequest,
    current_user=Depends(require_permission("devices.control")),
    db: Session = Depends(get_db),
):
    parameters = {
        "destination": request.destination.model_dump(),
        "waypoints": [waypoint.model_dump() for waypoint in request.waypoints or []],
        "speed_percent": request.speed_percent,
    }
    device = None
    confirmation_required = False
    try:
        device = _ensure_robot_command_safety(
            db,
            current_user["tenant_id"],
            request.robot_id,
            allowed_control_modes={"manual"},
        )
        if device is None:
            raise HTTPException(status_code=404, detail="A registered robot is required")
        confirmation_required = command_requires_confirmation(device, "NAVIGATE")
        operation_block = _robot_operation_block_reason(
            device,
            "NAVIGATE",
            _numeric_robot_parameters(parameters),
        )
        if operation_block:
            category, reason = operation_block
            raise HTTPException(
                status_code=422 if category in {"command", "bounds"} else 409,
                detail=reason,
            )
        if confirmation_required and not request.confirmed:
            raise HTTPException(
                status_code=428,
                detail="Operator confirmation is required for this navigation command",
            )
        rate_block = reserve_command_slot(
            db, device, current_user["tenant_id"], "NAVIGATE"
        )
        if rate_block:
            raise HTTPException(status_code=429, detail=rate_block[1])
    except HTTPException as exc:
        category = _robot_block_category(db, current_user["tenant_id"], exc)
        _record_robot_actor_decision(
            db,
            current_user,
            "robot_navigation_command_blocked",
            request.robot_id,
            {
                **command_audit_details(
                    db,
                    current_user["tenant_id"],
                    command_id=request.command_id,
                    command="NAVIGATE",
                    parameters=parameters,
                    decision="blocked",
                    category=category,
                    reason=str(exc.detail),
                    confirmation_required=confirmation_required,
                    operator_confirmed=request.confirmed,
                    rule_id=(
                        check_safety_for_tenant(db, current_user["tenant_id"])[2]
                        if category == "safety"
                        else None
                    ),
                ),
            },
            "blocked",
        )
        raise

    connector = get_robotics_connector()
    try:
        _require_grpc_connection(connector, "navigation command")
    except HTTPException as exc:
        _record_robot_actor_decision(
            db,
            current_user,
            "robot_navigation_command_failed",
            request.robot_id,
            {
                **command_audit_details(
                    db,
                    current_user["tenant_id"],
                    command_id=request.command_id,
                    command="NAVIGATE",
                    parameters=parameters,
                    decision="failed",
                    category="service_unavailable",
                    reason=str(exc.detail),
                    confirmation_required=confirmation_required,
                    operator_confirmed=request.confirmed,
                ),
            },
            "failure",
        )
        raise
    result = connector.navigate_to(
        command_id=request.command_id,
        robot_id=request.robot_id,
        destination=request.destination.dict(),
        waypoints=[waypoint.dict() for waypoint in request.waypoints or []],
        speed_percent=request.speed_percent,
        use_obstacles_map=request.use_obstacles_map,
        timeout_seconds=request.timeout_seconds,
        zone_id=request.zone_id,
        tenant_id=current_user["tenant_id"],
    )
    if result.get("source") == "fallback" or result.get("command_id") != request.command_id:
        _record_robot_actor_decision(
            db,
            current_user,
            "robot_navigation_command_failed",
            request.robot_id,
            {
                **command_audit_details(
                    db,
                    current_user["tenant_id"],
                    command_id=request.command_id,
                    command="NAVIGATE",
                    parameters=parameters,
                    decision="failed",
                    category="invalid_acknowledgment",
                    reason="Robotics service returned an unsuccessful or mismatched navigation result",
                    confirmation_required=confirmation_required,
                    operator_confirmed=request.confirmed,
                    acknowledgment={"status": "invalid", "response": result},
                ),
                "response": result,
            },
            "failure",
        )
        raise HTTPException(status_code=503, detail="Navigation command was not dispatched")
    _record_robot_actor_decision(
        db,
        current_user,
        "robot_navigation_command",
        request.robot_id,
        {
            **command_audit_details(
                db,
                current_user["tenant_id"],
                command_id=request.command_id,
                command="NAVIGATE",
                parameters=parameters,
                decision="accepted",
                confirmation_required=confirmation_required,
                operator_confirmed=request.confirmed,
                acknowledgment=result,
            ),
            "destination": request.destination.dict(),
            "waypoints": [waypoint.dict() for waypoint in request.waypoints or []],
            "speed_percent": request.speed_percent,
            "use_obstacles_map": request.use_obstacles_map,
            "timeout_seconds": request.timeout_seconds,
            "zone_id": request.zone_id,
            "result": result,
        },
        "success",
    )
    return {
        "status": "accepted",
        "message": "Navigation command accepted by the configured gRPC service; physical execution is not implied",
        "data": result,
    }

@router.get("/navigation-status/{robot_id}", response_model=List[Dict[str, Any]])
async def get_navigation_status(robot_id: str, robot_type: Optional[str] = None, current_user=Depends(get_current_user)):
    connector = get_robotics_connector()
    _require_grpc_connection(connector, "navigation status lookup")
    result = connector.get_navigation_status(
        robot_id=robot_id,
        robot_type=robot_type,
        tenant_id=current_user["tenant_id"],
    )
    _require_grpc_connection(connector, "navigation status lookup")
    return result

@router.post("/sensor-data", response_model=StandardResponse)
async def report_sensor_data(
    request: SensorDataPayload,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    connector = get_robotics_connector()
    _require_grpc_connection(connector, "robot telemetry report")
    result = connector.report_sensor_data(
        robot_id=request.robot_id,
        health=request.health,
        environment=request.environment,
        observations=request.observations,
        timestamp_ms=request.timestamp_ms,
        tenant_id=current_user["tenant_id"],
        zone_id=request.zone_id or 0,
    )
    if result.get("source") == "fallback":
        raise HTTPException(status_code=503, detail="Robot telemetry was not delivered")
    _record_robot_audit(
        db,
        get_blockchain_connector(),
        current_user["tenant_id"],
        "robot_telemetry_reported",
        {
            "robot_id": request.robot_id,
            "zone_id": request.zone_id,
            "timestamp_ms": request.timestamp_ms,
            "result": result,
        },
    )
    return {
        "status": "accepted",
        "message": result.get("message", "Sensor data reported"),
    }

@router.post("/emergency-stop", response_model=StandardResponse)
async def emergency_stop(
    request: RobotHealthQuery,
    current_user=Depends(require_permission("devices.control")),
    db: Session = Depends(get_db),
):
    _get_tenant_robot_device(db, current_user["tenant_id"], request.robot_id)
    connector = get_robotics_connector()
    _require_grpc_connection(connector, "emergency stop")
    result = connector.emergency_stop(
        robot_id=request.robot_id,
        robot_type=request.robot_type,
        tenant_id=current_user["tenant_id"],
    )
    if not _robot_command_acknowledged(result):
        reason = "Emergency stop was not confirmed by the robotics service"
        _record_legacy_robot_command_failure(
            db, current_user, request.robot_id, "emergency_stop", result, reason
        )
        status_code = 503 if result.get("source") == "fallback" else 502
        detail = (
            "Emergency stop was not delivered; use the local physical emergency stop"
            if status_code == 503
            else reason
        )
        raise HTTPException(status_code=status_code, detail=detail)
    _record_robot_audit(
        db,
        get_blockchain_connector(),
        current_user["tenant_id"],
        "robot_emergency_stop_requested",
        {"robot_id": request.robot_id, "result": result},
    )
    return {
        "status": "accepted",
        "message": "Emergency-stop request accepted by the configured gRPC service; physical stop confirmation is not implied",
    }

@router.post("/cancel-task", response_model=StandardResponse)
async def cancel_task(
    request: RobotHealthQuery,
    current_user=Depends(require_permission("devices.control")),
    db: Session = Depends(get_db),
):
    _get_tenant_robot_device(db, current_user["tenant_id"], request.robot_id)
    connector = get_robotics_connector()
    _require_grpc_connection(connector, "task cancellation")
    result = connector.cancel_task(
        robot_id=request.robot_id,
        robot_type=request.robot_type,
        tenant_id=current_user["tenant_id"],
    )
    if not _robot_command_acknowledged(result):
        reason = "Task cancellation was not confirmed by the robotics service"
        _record_legacy_robot_command_failure(
            db, current_user, request.robot_id, "cancel_task", result, reason
        )
        status_code = 503 if result.get("source") == "fallback" else 502
        detail = "Task cancellation was not delivered" if status_code == 503 else reason
        raise HTTPException(status_code=status_code, detail=detail)
    _record_robot_audit(
        db,
        get_blockchain_connector(),
        current_user["tenant_id"],
        "robot_task_cancellation_requested",
        {"robot_id": request.robot_id, "result": result},
    )
    return {
        "status": "accepted",
        "message": result.get("message", "Task cancellation issued"),
    }

@router.get("/active", response_model=List[Dict[str, Any]])
async def list_active_robots(current_user=Depends(get_current_user)):
    connector = get_robotics_connector()
    _require_grpc_connection(connector, "active robot lookup")
    result = connector.list_active_robots(tenant_id=current_user["tenant_id"])
    _require_grpc_connection(connector, "active robot lookup")
    return result


@router.post("/fleet/coordinate", response_model=schemas.FleetCoordinationResponse)
async def fleet_coordinate_task(request: schemas.FleetCoordinationRequest, current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    _ensure_robot_command_safety(db, current_user["tenant_id"])
    connector = get_robotics_connector()
    _require_grpc_connection(connector, "fleet coordination")
    result = connector.coordinate_fleet_task(
        task_type=request.task_type,
        zone_id=request.zone_id,
        priority=request.priority,
        robot_count=request.robot_count,
        task_parameters=request.task_parameters,
    )
    if result.get("source") == "fallback":
        raise HTTPException(status_code=503, detail="Fleet coordination is unavailable")
    blockchain = get_blockchain_connector()
    _record_robot_audit(
        db,
        blockchain,
        current_user["tenant_id"],
        "fleet_coordination",
        {
            "task_type": request.task_type,
            "zone_id": request.zone_id,
            "priority": request.priority,
            "robot_count": request.robot_count,
            "task_parameters": request.task_parameters,
            "result": result,
        },
    )
    return result


@router.post("/fleet/optimize", response_model=schemas.FleetOptimizationResponse)
async def fleet_optimize_deployment(request: schemas.FleetOptimizationRequest, current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    connector = get_robotics_connector()
    _require_grpc_connection(connector, "fleet optimization")
    result = connector.optimize_fleet_deployment(
        zone_id=request.zone_id,
        optimization_criteria=request.optimization_criteria,
    )
    if result.get("source") == "fallback":
        raise HTTPException(status_code=503, detail="Fleet optimization is unavailable")
    blockchain = get_blockchain_connector()
    _record_robot_audit(
        db,
        blockchain,
        current_user["tenant_id"],
        "fleet_optimization",
        {
            "zone_id": request.zone_id,
            "optimization_criteria": request.optimization_criteria,
            "result": result,
        },
    )
    return result


@router.get("/fleet/status", response_model=schemas.FleetStatusResponse)
async def fleet_status(zone_id: Optional[str] = None, current_user=Depends(get_current_user)):
    connector = get_robotics_connector()
    _require_grpc_connection(connector, "fleet status lookup")
    return connector.get_fleet_status(zone_id=zone_id)


@router.post("/fleet/emergency-stop", response_model=schemas.EmergencyFleetStopResponse)
async def fleet_emergency_stop(request: schemas.EmergencyFleetStopRequest, current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    connector = get_robotics_connector()
    _require_grpc_connection(connector, "fleet emergency stop")
    result = connector.emergency_fleet_stop(
        zone_id=request.zone_id,
        reason=request.reason,
    )
    if result.get("source") == "fallback" or result.get("emergency_stop_issued") is not True:
        raise HTTPException(status_code=503, detail="Fleet emergency stop was not confirmed by the service")
    blockchain = get_blockchain_connector()
    _record_robot_audit(
        db,
        blockchain,
        current_user["tenant_id"],
        "fleet_emergency_stop",
        {
            "zone_id": request.zone_id,
            "reason": request.reason,
            "result": result,
        },
    )
    return result


@router.post("/emergency/events", response_model=schemas.EmergencyEventResponse)
async def create_emergency_event(
    request: schemas.EmergencyEventCreate,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    event = crud.create_emergency_event(db, request, current_user["tenant_id"], triggered_by_user=current_user["id"])
    _record_robot_audit(
        db,
        get_blockchain_connector(),
        current_user["tenant_id"],
        "emergency_event_created",
        {
            "event_id": event.event_id,
            "event_type": event.event_type,
            "severity": event.severity,
        },
    )
    return event


@router.get("/emergency/events", response_model=List[schemas.EmergencyEventResponse])
async def list_emergency_events(status: Optional[str] = None, current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    events = crud.list_emergency_events(db, current_user["tenant_id"], status=status, limit=200)
    return events


@router.post("/emergency/events/{event_id}/responses", response_model=schemas.EmergencyResponseResponse)
async def add_emergency_response(
    event_id: str,
    request: schemas.EmergencyResponseCreate,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    event = crud.get_emergency_event(db, current_user["tenant_id"], event_id)
    if not event:
        raise HTTPException(status_code=404, detail="Emergency event not found")
    response = crud.create_emergency_response(db, event.id, request)
    _record_robot_audit(
        db,
        get_blockchain_connector(),
        current_user["tenant_id"],
        "emergency_response_created",
        {
            "event_id": event.event_id,
            "action_type": request.action_type,
            "action_name": request.action_name,
        },
    )
    return response


@router.post("/emergency/events/{event_id}/responses/{response_id}/complete", response_model=schemas.EmergencyResponseResponse)
async def complete_emergency_response(
    event_id: str,
    response_id: int,
    request: schemas.EmergencyResponseCompleteRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    event = crud.get_emergency_event(db, current_user["tenant_id"], event_id)
    if not event:
        raise HTTPException(status_code=404, detail="Emergency event not found")
    response = crud.update_emergency_response_status(
        db,
        response_id,
        status="completed",
        success=request.success,
        error_message=request.error_message,
        result_data=request.result_data,
    )
    if request.success and event.status != "resolved":
        event.status = "resolved"
        event.resolution_timestamp = datetime.utcnow()
        db.commit()
        db.refresh(event)

    return response


@router.get("/emergency/events/{event_id}/status", response_model=schemas.EmergencyStatusResponse)
async def emergency_status(event_id: str, current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    event = crud.get_emergency_event(db, current_user["tenant_id"], event_id)
    if not event:
        raise HTTPException(status_code=404, detail="Emergency event not found")
    responses = db.query(models_db.EmergencyResponse).filter(models_db.EmergencyResponse.event_id == event.id).all()
    backup_states = crud.list_backup_power_states(db, current_user["tenant_id"], limit=50)
    active_backup = any(state.is_active for state in backup_states)
    recovery_in_progress = any(state.recovery_status == "in_progress" for state in backup_states)
    return schemas.EmergencyStatusResponse(
        event_id=event.event_id,
        event_type=event.event_type,
        severity=event.severity,
        status=event.status,
        response_count=len(responses),
        active_responses=[resp.action_name for resp in responses if resp.status != "completed"],
        backup_power_active=active_backup,
        recovery_in_progress=recovery_in_progress,
        estimated_recovery_time_minutes=next((state.recovery_eta_seconds for state in backup_states if state.recovery_status == "in_progress"), None),
        affected_systems_count=len(event.affected_systems or []),
        timestamp=datetime.utcnow(),
    )


@router.post("/emergency/power-state", response_model=schemas.BackupPowerStateResponse)
async def create_power_state(
    request: schemas.BackupPowerStateCreate,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    power_state = crud.create_backup_power_state(db, current_user["tenant_id"], request)
    return power_state


@router.get("/emergency/power-state", response_model=List[schemas.BackupPowerStateResponse])
async def list_power_states(current_user=Depends(get_current_user), db: Session = Depends(get_db), limit: int = 100):
    return crud.list_backup_power_states(db, current_user["tenant_id"], limit=limit)


@router.post("/emergency/manual-override", response_model=schemas.ManualOverrideResponse)
async def manual_override(
    request: schemas.ManualOverrideRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    event = crud.create_emergency_event(
        db,
        schemas.EmergencyEventCreate(
            event_type="manual_override",
            severity="critical",
            description=f"Manual override requested: {request.reason}",
            triggered_by="manual_override",
            affected_systems=request.target_systems or [],
            metadata={"force": request.force},
        ),
        current_user["tenant_id"],
        triggered_by_user=current_user["id"],
    )
    response = crud.create_emergency_response(
        db,
        event.id,
        schemas.EmergencyResponseCreate(
            action_type=request.action_type,
            action_name=f"Manual override: {request.action_type}",
            description=request.reason,
            priority=100,
            affected_robots=request.target_systems or [],
            affected_zones=request.target_systems or [],
        ),
    )
    response = crud.update_emergency_response_status(
        db,
        response.id,
        status="completed",
        success=True,
        result_data={"target_systems": request.target_systems, "force": request.force},
    )
    override_id = f"override-{response.id}"
    return schemas.ManualOverrideResponse(
        override_id=override_id,
        action_type=request.action_type,
        status=response.status,
        executed_at=response.completed_at or datetime.utcnow(),
        affected_count=len(request.target_systems or []),
        confirmation_required=False,
    )


@router.post("/sync/backups", response_model=schemas.DataBackupSnapshotResponse)
async def create_data_backup_snapshot(
    request: schemas.DataBackupSnapshotCreate,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    snapshot = crud.create_data_backup_snapshot(db, current_user["tenant_id"], request)
    _record_robot_audit(
        db,
        get_blockchain_connector(),
        current_user["tenant_id"],
        "data_backup_snapshot_created",
        {
            "snapshot_id": snapshot.snapshot_id,
            "source": snapshot.source,
            "record_count": snapshot.record_count,
            "storage_uri": snapshot.storage_uri,
        },
    )
    return snapshot


@router.get("/sync/backups", response_model=List[schemas.DataBackupSnapshotResponse])
async def list_data_backup_snapshots(current_user=Depends(get_current_user), db: Session = Depends(get_db), limit: int = 100):
    return crud.list_data_backup_snapshots(db, current_user["tenant_id"], limit=limit)


@router.post("/sync/backups/{snapshot_id}/verify", response_model=schemas.DataBackupSnapshotResponse)
async def verify_data_backup_snapshot(
    snapshot_id: str,
    verification: schemas.DataBackupSnapshotVerifyRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    snapshot = crud.verify_data_backup_snapshot(
        db,
        current_user["tenant_id"],
        snapshot_id,
        verification_hash=verification.verification_hash,
        verification_notes=verification.verification_notes,
        status=verification.status or "verified",
    )
    if not snapshot:
        raise HTTPException(status_code=404, detail="Backup snapshot not found")
    return snapshot


@router.post("/sync/jobs", response_model=schemas.DataSyncJobResponse)
async def create_data_sync_job(
    request: schemas.DataSyncJobCreate,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = crud.create_data_sync_job(db, current_user["tenant_id"], request)
    _record_robot_audit(
        db,
        get_blockchain_connector(),
        current_user["tenant_id"],
        "data_sync_job_created",
        {
            "sync_id": job.sync_id,
            "source_system": job.source_system,
            "target_system": job.target_system,
        },
    )
    return job


@router.get("/sync/jobs", response_model=List[schemas.DataSyncJobResponse])
async def list_data_sync_jobs(current_user=Depends(get_current_user), db: Session = Depends(get_db), limit: int = 100):
    return crud.list_data_sync_jobs(db, current_user["tenant_id"], limit=limit)


@router.post("/sync/state-snapshot", response_model=schemas.DataBackupSnapshotResponse)
async def create_estate_state_snapshot(
    request: EstateStateSnapshotRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = current_user["tenant_id"]
    snapshot_id = request.snapshot_id or f"estate-{tenant_id}-{int(datetime.utcnow().timestamp() * 1000)}"

    zones = []
    for zone in db.query(models_db.Zone).filter(models_db.Zone.tenant_id == tenant_id).all():
        zones.append({
            "id": zone.id,
            "name": zone.name,
            "location": zone.location,
            "description": zone.description,
            "coordinates": json.loads(zone.coordinates) if zone.coordinates and isinstance(zone.coordinates, str) else (zone.coordinates or {}),
            "tenant_id": zone.tenant_id,
        })

    sensors = []
    for sensor in db.query(models_db.Sensor).filter(models_db.Sensor.tenant_id == tenant_id).all():
        sensors.append({
            "id": sensor.id,
            "name": sensor.name,
            "type": sensor.type,
            "location": sensor.location,
            "zone_id": sensor.zone_id,
            "status": "active" if sensor.last_reading else "idle",
            "tenant_id": sensor.tenant_id,
            "last_reading": sensor.last_reading,
        })

    payload = {
        "tenant_id": tenant_id,
        "label": request.label,
        "generated_at": datetime.utcnow().isoformat(),
        "zones": zones,
        "sensors": sensors,
    }
    payload_json = json.dumps(payload, sort_keys=True, default=str)
    payload_hash = __import__("hashlib").sha256(payload_json.encode("utf-8")).hexdigest()

    snapshot = crud.create_data_backup_snapshot(
        db,
        tenant_id,
        schemas.DataBackupSnapshotCreate(
            snapshot_id=snapshot_id,
            source="estate_state_snapshot",
            record_count=len(zones) + len(sensors),
            data_hash=payload_hash,
            storage_uri=f"snapshot://estate/{snapshot_id}.json",
            status="verified",
            integrity_verified=True,
            verification_hash=payload_hash,
            verification_notes=payload_json,
            verified_at=datetime.utcnow(),
        ),
    )

    _record_robot_audit(
        db,
        get_blockchain_connector(),
        tenant_id,
        "estate_state_snapshot_created",
        {
            "snapshot_id": snapshot.snapshot_id,
            "source": snapshot.source,
            "record_count": snapshot.record_count,
            "data_hash": snapshot.data_hash,
        },
    )
    return snapshot


@router.get("/sync/state-snapshots", response_model=List[schemas.DataBackupSnapshotResponse])
async def list_estate_state_snapshots(current_user=Depends(get_current_user), db: Session = Depends(get_db), limit: int = 100):
    snapshots = crud.list_data_backup_snapshots(db, current_user["tenant_id"], limit=limit)
    return [snapshot for snapshot in snapshots if snapshot.source == "estate_state_snapshot"]


def _restore_snapshot_payload(db: Session, tenant_id: int, snapshot: models_db.DataBackupSnapshot) -> Dict[str, Any]:
    payload = json.loads(snapshot.verification_notes or "{}") if snapshot.verification_notes and snapshot.verification_notes.startswith("{") else {"zones": [], "sensors": []}
    zones_rebuilt = 0
    devices_rebuilt = 0

    for zone_data in payload.get("zones", []):
        zone_name = zone_data.get("name")
        if not zone_name:
            continue
        zone = db.query(models_db.Zone).filter(models_db.Zone.tenant_id == tenant_id, models_db.Zone.name == zone_name).first()
        if zone is None:
            zone = models_db.Zone(
                tenant_id=tenant_id,
                name=zone_name,
                location=zone_data.get("location") or "Recovered",
                description=zone_data.get("description") or "Recovered from snapshot",
                coordinates=json.dumps(zone_data.get("coordinates") or {"x": 0.0, "y": 0.0, "z": 0.0}),
            )
            db.add(zone)
            db.commit()
            db.refresh(zone)
        else:
            zone.location = zone_data.get("location") or zone.location
            zone.description = zone_data.get("description") or zone.description
            if zone_data.get("coordinates") is not None:
                zone.coordinates = json.dumps(zone_data["coordinates"])
            db.add(zone)
            db.commit()
        zones_rebuilt += 1

    for sensor_data in payload.get("sensors", []):
        sensor_name = sensor_data.get("name")
        if not sensor_name:
            continue
        sensor = db.query(models_db.Sensor).filter(models_db.Sensor.tenant_id == tenant_id, models_db.Sensor.name == sensor_name).first()
        if sensor is None:
            sensor = models_db.Sensor(
                tenant_id=tenant_id,
                zone_id=sensor_data.get("zone_id"),
                name=sensor_name,
                type=sensor_data.get("type") or "temperature",
                location=sensor_data.get("location") or "Recovered",
                last_reading=sensor_data.get("last_reading") or {"value": 0.0, "unit": "C", "timestamp": datetime.utcnow().isoformat()},
            )
            db.add(sensor)
            db.commit()
            db.refresh(sensor)
        else:
            sensor.zone_id = sensor_data.get("zone_id", sensor.zone_id)
            sensor.type = sensor_data.get("type") or sensor.type
            sensor.location = sensor_data.get("location") or sensor.location
            sensor.last_reading = sensor_data.get("last_reading") or sensor.last_reading
            db.add(sensor)
            db.commit()
        devices_rebuilt += 1

    _record_robot_audit(
        db,
        get_blockchain_connector(),
        tenant_id,
        "estate_state_recovery_completed",
        {
            "snapshot_id": snapshot.snapshot_id,
            "zones_rebuilt": zones_rebuilt,
            "devices_rebuilt": devices_rebuilt,
            "source": snapshot.source,
        },
    )

    return {
        "snapshot_id": snapshot.snapshot_id,
        "recovered": True,
        "status": "verified",
        "zones_rebuilt": zones_rebuilt,
        "devices_rebuilt": devices_rebuilt,
        "source": snapshot.source,
        "tenant_id": tenant_id,
    }


@router.post("/sync/recover", response_model=Dict[str, Any])
async def recover_estate_state(
    request: EstateStateRecoveryRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = current_user["tenant_id"]
    snapshot = (
        db.query(models_db.DataBackupSnapshot)
        .filter(models_db.DataBackupSnapshot.tenant_id == tenant_id)
        .filter(models_db.DataBackupSnapshot.snapshot_id == request.snapshot_id)
        .first()
    )
    if not snapshot:
        raise HTTPException(status_code=404, detail="Estate snapshot not found")

    return _restore_snapshot_payload(db, tenant_id, snapshot)


@router.post("/sync/recover/bootstrap", response_model=Dict[str, Any])
async def bootstrap_estate_recovery(
    request: EstateStateRecoveryRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    snapshot = (
        db.query(models_db.DataBackupSnapshot)
        .filter(models_db.DataBackupSnapshot.snapshot_id == request.snapshot_id)
        .first()
    )
    if not snapshot:
        raise HTTPException(status_code=404, detail="Estate snapshot not found")

    tenant_id = snapshot.tenant_id
    if tenant_id != current_user["tenant_id"]:
        raise HTTPException(status_code=404, detail="Estate snapshot not found")
    return _restore_snapshot_payload(db, tenant_id, snapshot)


@router.post("/sync/jobs/{sync_id}/complete", response_model=schemas.DataSyncJobResponse)
async def complete_data_sync_job(
    sync_id: str,
    request: schemas.DataSyncJobCompleteRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = crud.complete_data_sync_job(
        db,
        current_user["tenant_id"],
        sync_id,
        success=request.success,
        result_summary=request.result_summary,
        payload_hash=request.payload_hash,
    )
    if not job:
        raise HTTPException(status_code=404, detail="Data sync job not found")
    _record_robot_audit(
        db,
        get_blockchain_connector(),
        current_user["tenant_id"],
        "data_sync_job_completed",
        {
            "sync_id": job.sync_id,
            "status": job.status,
            "result_summary": job.result_summary,
        },
    )
    return job


# ============================================================================
# MONITORING ENDPOINTS
# ============================================================================

@router.get("/monitoring/real-time-status", response_model=schemas.RealTimeStatusResponse)
async def get_real_time_status(current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    """Get comprehensive real-time system status for monitoring dashboard."""
    connector = get_robotics_connector()
    _require_grpc_connection(connector, "real-time fleet status")
    tenant_id = current_user["tenant_id"]

    # Get fleet status
    fleet_status = connector.get_fleet_status()

    # Get recent robot health snapshots
    robot_health_snapshots = crud.get_recent_robot_health_snapshots(db, tenant_id, hours=1)

    # Convert snapshots to response format
    robot_health = []
    for snapshot in robot_health_snapshots:
        robot_health.append(schemas.RobotHealthStatus(
            robot_id=snapshot.robot_id,
            status=snapshot.status,
            battery_level=snapshot.battery_level,
            cpu_usage_percent=snapshot.cpu_usage_percent,
            memory_usage_percent=snapshot.memory_usage_percent,
            temperature_c=snapshot.temperature_c,
            last_seen=snapshot.last_seen,
            uptime_seconds=snapshot.uptime_seconds,
            error_count=snapshot.error_count,
            warning_count=snapshot.warning_count,
            position=snapshot.position,
            current_task=snapshot.current_task,
            firmware_version=snapshot.firmware_version,
        ))

    # Get active alerts
    active_alerts = crud.list_system_alerts(db, tenant_id, acknowledged=False, limit=50)
    alert_responses = []
    for alert in active_alerts:
        alert_responses.append(schemas.SystemAlertResponse(
            id=alert.id,
            tenant_id=alert.tenant_id,
            alert_type=alert.alert_type,
            severity=alert.severity,
            title=alert.title,
            message=alert.message,
            source=alert.source,
            data=alert.data,
            acknowledged=alert.acknowledged,
            acknowledged_by=alert.acknowledged_by,
            acknowledged_at=alert.acknowledged_at,
            created_at=alert.created_at,
            updated_at=alert.updated_at,
        ))

    # Get recent performance metrics
    performance_metrics = crud.get_system_performance_metrics(db, tenant_id, hours=1)
    perf_dict = {}
    for metric in performance_metrics:
        key = f"{metric.metric_category}.{metric.metric_name}"
        perf_dict[key] = {
            "value": metric.value,
            "unit": metric.unit,
            "timestamp": metric.timestamp.isoformat(),
            "context": metric.context_data,
        }

    # Determine overall system health
    system_health = "healthy"
    if any(robot.status in ["critical", "offline"] for robot in robot_health):
        system_health = "critical"
    elif any(robot.status == "warning" for robot in robot_health):
        system_health = "degraded"
    elif any(alert.severity in ["high", "critical"] for alert in active_alerts):
        system_health = "degraded"

    return schemas.RealTimeStatusResponse(
        timestamp=datetime.utcnow(),
        system_health=system_health,
        fleet_status=fleet_status,
        robot_health=robot_health,
        active_alerts=alert_responses,
        performance_metrics=perf_dict,
        last_updated=datetime.utcnow(),
    )


@router.get("/monitoring/alerts", response_model=List[schemas.SystemAlertResponse])
async def list_alerts(
    acknowledged: Optional[bool] = None,
    severity: Optional[str] = None,
    alert_type: Optional[str] = None,
    limit: int = 100,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List system alerts with optional filtering."""
    alerts = crud.list_system_alerts(
        db,
        current_user["tenant_id"],
        acknowledged=acknowledged,
        severity=severity,
        alert_type=alert_type,
        limit=limit
    )

    return [
        schemas.SystemAlertResponse(
            id=alert.id,
            tenant_id=alert.tenant_id,
            alert_type=alert.alert_type,
            severity=alert.severity,
            title=alert.title,
            message=alert.message,
            source=alert.source,
            data=alert.data,
            acknowledged=alert.acknowledged,
            acknowledged_by=alert.acknowledged_by,
            acknowledged_at=alert.acknowledged_at,
            created_at=alert.created_at,
            updated_at=alert.updated_at,
        )
        for alert in alerts
    ]


@router.post("/monitoring/alerts/{alert_id}/acknowledge", response_model=schemas.SystemAlertResponse)
async def acknowledge_alert(
    alert_id: int,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Acknowledge a system alert."""
    alert = crud.acknowledge_system_alert(db, alert_id, current_user["tenant_id"], current_user["id"])
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")

    return schemas.SystemAlertResponse(
        id=alert.id,
        tenant_id=alert.tenant_id,
        alert_type=alert.alert_type,
        severity=alert.severity,
        title=alert.title,
        message=alert.message,
        source=alert.source,
        data=alert.data,
        acknowledged=alert.acknowledged,
        acknowledged_by=alert.acknowledged_by,
        acknowledged_at=alert.acknowledged_at,
        created_at=alert.created_at,
        updated_at=alert.updated_at,
    )


@router.get("/monitoring/robot-health/{robot_id}", response_model=List[schemas.RobotHealthStatus])
async def get_robot_health_history(
    robot_id: str,
    hours: int = 24,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get health history for a specific robot."""
    snapshots = crud.get_recent_robot_health_snapshots(db, current_user["tenant_id"], robot_id=robot_id, hours=hours)

    return [
        schemas.RobotHealthStatus(
            robot_id=snapshot.robot_id,
            status=snapshot.status,
            battery_level=snapshot.battery_level,
            cpu_usage_percent=snapshot.cpu_usage_percent,
            memory_usage_percent=snapshot.memory_usage_percent,
            temperature_c=snapshot.temperature_c,
            last_seen=snapshot.last_seen,
            uptime_seconds=snapshot.uptime_seconds,
            error_count=snapshot.error_count,
            warning_count=snapshot.warning_count,
            position=snapshot.position,
            current_task=snapshot.current_task,
            firmware_version=snapshot.firmware_version,
        )
        for snapshot in snapshots
    ]


@router.post("/monitoring/health-snapshot", response_model=StandardResponse)
async def record_health_snapshot(
    robot_health: schemas.RobotHealthStatus,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Record a robot health snapshot (typically called by robots or monitoring systems)."""
    crud.create_robot_health_snapshot(db, current_user["tenant_id"], robot_health)

    # Check for anomalies and create alerts
    await _check_health_anomalies(db, current_user["tenant_id"], robot_health)

    return StandardResponse(
        status="success",
        message="Health snapshot recorded successfully",
        data={"robot_id": robot_health.robot_id}
    )


@router.get("/monitoring/dashboard", response_model=schemas.MonitoringDashboardResponse)
async def get_monitoring_dashboard(current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    """Get comprehensive monitoring dashboard data."""
    # Get real-time status
    real_time_status = await get_real_time_status(current_user, db)

    # Get historical data (last 7 days)
    historical_alerts = crud.list_system_alerts(db, current_user["tenant_id"], limit=1000)
    historical_metrics = crud.get_system_performance_metrics(db, current_user["tenant_id"], hours=168)  # 7 days

    # Generate alerts summary
    alerts_summary = {
        "total_alerts": len(historical_alerts),
        "active_alerts": len([a for a in historical_alerts if not a.acknowledged]),
        "acknowledged_alerts": len([a for a in historical_alerts if a.acknowledged]),
        "by_severity": {
            "low": len([a for a in historical_alerts if a.severity == "low"]),
            "medium": len([a for a in historical_alerts if a.severity == "medium"]),
            "high": len([a for a in historical_alerts if a.severity == "high"]),
            "critical": len([a for a in historical_alerts if a.severity == "critical"]),
        },
        "by_type": {}
    }

    for alert in historical_alerts:
        alerts_summary["by_type"][alert.alert_type] = alerts_summary["by_type"].get(alert.alert_type, 0) + 1

    # Generate recommendations based on current status
    recommendations = []
    if real_time_status.system_health == "critical":
        recommendations.append("Immediate attention required: Critical system issues detected")
    elif real_time_status.system_health == "degraded":
        recommendations.append("System performance degraded - review active alerts")

    if len(real_time_status.active_alerts) > 10:
        recommendations.append("High alert volume - consider reviewing alert thresholds")

    offline_robots = [r for r in real_time_status.robot_health if r.status == "offline"]
    if offline_robots:
        recommendations.append(f"{len(offline_robots)} robots offline - investigate connectivity issues")

    return schemas.MonitoringDashboardResponse(
        real_time_status=real_time_status,
        historical_data={
            "alerts_last_7_days": len(historical_alerts),
            "metrics_last_7_days": len(historical_metrics),
            "performance_metrics": [
                {
                    "category": metric.metric_category,
                    "name": metric.metric_name,
                    "value": metric.value,
                    "unit": metric.unit,
                    "timestamp": metric.timestamp.isoformat(),
                }
                for metric in historical_metrics
            ],
        },
        alerts_summary=alerts_summary,
        recommendations=recommendations,
    )


async def _check_health_anomalies(db: Session, tenant_id: int, robot_health: schemas.RobotHealthStatus):
    """Check for health anomalies and create alerts if needed."""
    alerts_created = []

    # Battery level alerts
    if robot_health.battery_level is not None:
        if robot_health.battery_level < 10:
            alert = crud.create_system_alert(db, schemas.SystemAlertCreate(
                tenant_id=tenant_id,
                alert_type="robot_health",
                severity="critical",
                title=f"Critical Battery Level: {robot_health.robot_id}",
                message=f"Robot {robot_health.robot_id} battery level is critically low at {robot_health.battery_level}%",
                source=robot_health.robot_id,
                data={"battery_level": robot_health.battery_level, "robot_id": robot_health.robot_id}
            ))
            alerts_created.append(alert)
        elif robot_health.battery_level < 20:
            alert = crud.create_system_alert(db, schemas.SystemAlertCreate(
                tenant_id=tenant_id,
                alert_type="robot_health",
                severity="high",
                title=f"Low Battery Warning: {robot_health.robot_id}",
                message=f"Robot {robot_health.robot_id} battery level is low at {robot_health.battery_level}%",
                source=robot_health.robot_id,
                data={"battery_level": robot_health.battery_level, "robot_id": robot_health.robot_id}
            ))
            alerts_created.append(alert)

    # Temperature alerts
    if robot_health.temperature_c is not None:
        if robot_health.temperature_c > 80:
            alert = crud.create_system_alert(db, schemas.SystemAlertCreate(
                tenant_id=tenant_id,
                alert_type="robot_health",
                severity="high",
                title=f"High Temperature: {robot_health.robot_id}",
                message=f"Robot {robot_health.robot_id} temperature is critically high at {robot_health.temperature_c}°C",
                source=robot_health.robot_id,
                data={"temperature_c": robot_health.temperature_c, "robot_id": robot_health.robot_id}
            ))
            alerts_created.append(alert)
        elif robot_health.temperature_c > 60:
            alert = crud.create_system_alert(db, schemas.SystemAlertCreate(
                tenant_id=tenant_id,
                alert_type="robot_health",
                severity="medium",
                title=f"Elevated Temperature: {robot_health.robot_id}",
                message=f"Robot {robot_health.robot_id} temperature is elevated at {robot_health.temperature_c}°C",
                source=robot_health.robot_id,
                data={"temperature_c": robot_health.temperature_c, "robot_id": robot_health.robot_id}
            ))
            alerts_created.append(alert)

    # Error count alerts
    if robot_health.error_count is not None and robot_health.error_count > 10:
        alert = crud.create_system_alert(db, schemas.SystemAlertCreate(
            tenant_id=tenant_id,
            alert_type="robot_health",
            severity="high",
            title=f"High Error Count: {robot_health.robot_id}",
            message=f"Robot {robot_health.robot_id} has accumulated {robot_health.error_count} errors",
            source=robot_health.robot_id,
            data={"error_count": robot_health.error_count, "robot_id": robot_health.robot_id}
        ))
        alerts_created.append(alert)

    # Offline status alert
    if robot_health.status == "offline":
        alert = crud.create_system_alert(db, schemas.SystemAlertCreate(
            tenant_id=tenant_id,
            alert_type="robot_health",
            severity="critical",
            title=f"Robot Offline: {robot_health.robot_id}",
            message=f"Robot {robot_health.robot_id} is offline and not responding",
            source=robot_health.robot_id,
            data={"status": robot_health.status, "robot_id": robot_health.robot_id}
        ))
        alerts_created.append(alert)

    return alerts_created
