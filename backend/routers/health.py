"""
Aegis Backend - Health Check Router
System status and real-time threat monitoring endpoints.
"""

from datetime import datetime, timezone
import logging
import shutil
import time
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

logger = logging.getLogger(__name__)

# Try to import web3, but make it optional for development
try:
    from web3 import Web3
except Exception as e:
    logger.info("Web3 not installed; blockchain checks will be disabled: %s", e)
    Web3 = None

from backend.config import settings
from backend.realtime import simulation_worker_health
from backend.services.digital_twin_retention import retention_job_health
from backend.grpc_security import grpc_tls_settings_from_config
from backend.dependencies import get_current_admin, get_db, get_current_user
from backend.middleware import get_request_metrics
from backend.models_db import Sensor, ScheduledRoboticTask
from backend.device_adapters import adapter_registry
from ai.vryndara_connector import VryndaraConnector

router = APIRouter(prefix="/api/v1", tags=["health"])

# --- SCHEMAS ---

class HealthResponse(BaseModel):
    status: str
    backend: str
    database: str
    execution_mode: str
    vryndara: str
    blockchain: str
    uptime_seconds: int
    timestamp: str

class DetailedHealthResponse(HealthResponse):
    database_latency_ms: float = 0.0
    vryndara_latency_ms: float = 0.0
    simulation_worker_status: Literal["not_running", "starting", "healthy", "stale", "degraded"]
    simulation_last_success_age_seconds: float | None
    retention_last_run_status: Literal["not_run", "completed", "partial", "failed"]
    retention_last_success_age_seconds: float | None
    request_count: int = 0
    error_count: int = 0
    request_latency_ms_avg: float = Field(
        default=0.0,
        description="Average HTTP latency since this worker process started.",
    )
    request_latency_ms_p95: float = Field(
        default=0.0,
        description="Nearest-rank p95 across up to 256 recent requests in this worker.",
    )
    request_latency_sample_count: int = Field(
        default=0,
        description="Number of requests in the recent p95 latency sample.",
    )
    media_filesystem_capacity_status: Literal["available", "unavailable"] = Field(
        default="unavailable",
        description="Whether capacity was measured at the media path or its nearest existing ancestor.",
    )
    media_filesystem_total_bytes: int | None = Field(
        default=None,
        description="Filesystem total at the media path or nearest existing ancestor; not an object-store quota.",
    )
    media_filesystem_free_bytes: int | None = Field(
        default=None,
        description="Filesystem free space at the media path or nearest existing ancestor; not an object-store quota.",
    )
    robot_task_queue_status: Literal["available", "unavailable"]
    robot_task_queue_pending_count: int | None = None
    robot_task_queue_active_count: int | None = None
    backup_status: Literal["not_configured", "healthy", "stale", "failed"] = Field(
        default="not_configured",
    )
    backup_last_success_age_seconds: float | None = Field(default=None)
    version: str

class SystemStatusResponse(BaseModel):
    """Day 19: Real-time Threat Status Schema"""
    status: str
    threat_count: int
    uptime: str
    vryndara_version: str

# Track uptime
start_time = time.time()
DETAILED_HEALTH_CHECK_VRYNDARA_TIMEOUT_SECONDS = 0.5
QUICK_HEALTH_CHECK_VRYNDARA_TIMEOUT_SECONDS = 0.1


def _execution_mode() -> str:
    if not settings.physical_control_enabled:
        return "simulation_only"
    physical_adapters = [
        adapter_type
        for adapter_type in adapter_registry.available_adapter_types()
        if adapter_type != "simulation"
    ]
    return "hardware_enabled" if physical_adapters else "simulation_only"


def _check_vryndara_connection(timeout_seconds=QUICK_HEALTH_CHECK_VRYNDARA_TIMEOUT_SECONDS) -> bool:
    connector = VryndaraConnector(
        kernel_address=f"{settings.vryndara_host}:{settings.vryndara_port}",
        fallback_mode=settings.vryndara_fallback_enabled,
        timeout=max(
            0.1,
            min(settings.vryndara_timeout, timeout_seconds),
        ),
        tls=grpc_tls_settings_from_config(settings),
    )
    try:
        return connector.health_check()
    finally:
        connector.close()


def _media_filesystem_usage():
    path = Path(settings.digital_twin_media_dir).expanduser()
    while not path.exists():
        parent = path.parent
        if parent == path:
            raise OSError("No existing filesystem path for media storage")
        path = parent
    return shutil.disk_usage(path)


def _backup_health() -> tuple[str, float | None]:
    if not settings.backup_heartbeat_path:
        return "not_configured", None
    try:
        heartbeat = Path(settings.backup_heartbeat_path).expanduser()
        if not heartbeat.is_file():
            return "failed", None
        timestamp = datetime.fromisoformat(heartbeat.read_text(encoding="utf-8").strip())
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - timestamp).total_seconds()
        if age < 0:
            return "failed", None
        return ("healthy" if age <= 26 * 60 * 60 else "stale"), age
    except (OSError, RuntimeError, ValueError):
        return "failed", None


# --- ENDPOINTS ---

@router.get("/status", response_model=SystemStatusResponse)
async def get_system_status(
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    """
    Day 19: Active Sector Monitoring.
    Scans live telemetry for threshold violations (Thermal Anomalies).
    """
    # Fetch all sensors for the user's tenant
    sensors = db.query(Sensor).filter(Sensor.tenant_id == current_user["tenant_id"]).all()
    
    overall_status = "HEALTHY"
    threats = 0
    
    for s in sensors:
        # Scan for thermal anomaly (threshold: 23.5°C)
        if s.last_reading and s.last_reading.get("value", 0) > 23.5:
            overall_status = "WARNING"
            threats += 1
            
    return SystemStatusResponse(
        status=overall_status,
        threat_count=threats,
        uptime=f"{int((time.time() - start_time) / 3600)}h {int(((time.time() - start_time) % 3600) / 60)}m",
        vryndara_version="3.1-Flash"
    )

@router.get("/health/live")
def health_liveness():
    """Return a lightweight process liveness response for service probes."""
    return {"status": "ok", "backend": "running"}


@router.get("/health/ready")
def health_readiness(db: Session = Depends(get_db)):
    """Return readiness only when the required database dependency is reachable."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.warning("Readiness check failed because the database is unavailable")
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    return {"status": "ready", "execution_mode": _execution_mode()}


@router.get("/health", response_model=HealthResponse)
async def health_check(db: Session = Depends(get_db)):
    """Standard connectivity check."""
    uptime_seconds = int(time.time() - start_time)
    timestamp = datetime.utcnow().isoformat() + "Z"

    # Check database
    try:
        db.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception:
        db_status = "disconnected"

    # Check Vryndara
    try:
        vryndara_status = (
            "connected" if await run_in_threadpool(_check_vryndara_connection) else "disconnected"
        )
    except Exception:
        vryndara_status = "disconnected"

    # Check blockchain
    blockchain_status = "disconnected"
    try:
        if Web3 is not None:
            # Note: Using a short timeout for health check
            w3 = Web3(Web3.HTTPProvider("http://localhost:8545", request_kwargs={'timeout': 1}))
            blockchain_status = "connected" if w3.is_connected() else "disconnected"
    except Exception:
        blockchain_status = "disconnected"

    overall_status = "healthy"
    if db_status != "connected" or vryndara_status == "disconnected" or blockchain_status != "connected":
        overall_status = "degraded"

    return HealthResponse(
        status=overall_status,
        backend="running",
        database=db_status,
        execution_mode=_execution_mode(),
        vryndara=vryndara_status,
        blockchain=blockchain_status,
        uptime_seconds=uptime_seconds,
        timestamp=timestamp,
    )

@router.get("/health/detailed", response_model=DetailedHealthResponse)
async def health_check_detailed(
    current_admin=Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Detailed health check for Admin dashboard."""
    uptime_seconds = int(time.time() - start_time)
    timestamp = datetime.utcnow().isoformat() + "Z"

    # Database latency
    t0 = time.time()
    try:
        db.execute(text("SELECT 1"))
        db_latency = (time.time() - t0) * 1000
        db_status = "connected"
    except Exception:
        db_latency = 0.0
        db_status = "disconnected"

    # Vryndara latency
    t1 = time.time()
    try:
        vryndara_ok = await run_in_threadpool(
            _check_vryndara_connection,
            DETAILED_HEALTH_CHECK_VRYNDARA_TIMEOUT_SECONDS,
        )
        vryndara_latency = (time.time() - t1) * 1000
        vryndara_status = "connected" if vryndara_ok else "disconnected"
    except Exception:
        vryndara_latency = 0.0
        vryndara_status = "disconnected"

    # Blockchain connectivity
    blockchain_status = "disconnected"
    try:
        if Web3 is not None:
            w3 = Web3(
                Web3.HTTPProvider(
                    "http://localhost:8545",
                    request_kwargs={"timeout": 1},
                )
            )
            blockchain_status = "connected" if w3.is_connected() else "disconnected"
    except Exception:
        blockchain_status = "disconnected"

    try:
        media_filesystem_usage = _media_filesystem_usage()
        media_capacity_status = "available"
        media_filesystem_total_bytes = media_filesystem_usage.total
        media_filesystem_free_bytes = media_filesystem_usage.free
    except (OSError, ValueError) as exc:
        logger.warning(
            "Detailed health media filesystem probe failed: %s",
            type(exc).__name__,
        )
        media_capacity_status = "unavailable"
        media_filesystem_total_bytes = None
        media_filesystem_free_bytes = None

    try:
        task_status = ScheduledRoboticTask.status
        queue_counts = dict(
            db.query(task_status, func.count())
            .filter(task_status.in_(("pending", "assigned", "in_progress")))
            .group_by(task_status)
            .all()
        )
        robot_task_queue_status = "available"
        robot_task_queue_pending_count = queue_counts.get("pending", 0)
        robot_task_queue_active_count = queue_counts.get("assigned", 0) + queue_counts.get("in_progress", 0)
    except SQLAlchemyError:
        logger.warning("Detailed health robot-task queue probe failed")
        robot_task_queue_status = "unavailable"
        robot_task_queue_pending_count = None
        robot_task_queue_active_count = None

    backup_status, backup_last_success_age = _backup_health()

    overall_status = (
        "healthy"
        if db_status == "connected"
        and vryndara_status == "connected"
        and blockchain_status == "connected"
        and robot_task_queue_status == "available"
        and backup_status not in {"failed", "stale"}
        else "degraded"
    )
    (
        request_count,
        error_count,
        request_latency_ms_avg,
        request_latency_ms_p95,
        request_latency_sample_count,
    ) = get_request_metrics()
    simulation_status, simulation_success_age = simulation_worker_health()
    retention_status, retention_success_age = retention_job_health()

    return DetailedHealthResponse(
        status=overall_status,
        backend="running",
        database=db_status,
        execution_mode=_execution_mode(),
        vryndara=vryndara_status,
        blockchain=blockchain_status,
        uptime_seconds=uptime_seconds,
        timestamp=timestamp,
        database_latency_ms=db_latency,
        vryndara_latency_ms=vryndara_latency,
        simulation_worker_status=simulation_status,
        simulation_last_success_age_seconds=simulation_success_age,
        retention_last_run_status=retention_status,
        retention_last_success_age_seconds=retention_success_age,
        request_count=request_count,
        error_count=error_count,
        request_latency_ms_avg=request_latency_ms_avg,
        request_latency_ms_p95=request_latency_ms_p95,
        request_latency_sample_count=request_latency_sample_count,
        media_filesystem_capacity_status=media_capacity_status,
        media_filesystem_total_bytes=media_filesystem_total_bytes,
        media_filesystem_free_bytes=media_filesystem_free_bytes,
        robot_task_queue_status=robot_task_queue_status,
        robot_task_queue_pending_count=robot_task_queue_pending_count,
        robot_task_queue_active_count=robot_task_queue_active_count,
        backup_status=backup_status,
        backup_last_success_age_seconds=backup_last_success_age,
        version=settings.app_version,
    )
