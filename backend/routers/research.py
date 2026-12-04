"""
Aegis Backend - Research Router
Vryndara integration for compliance research and AI log analysis.
"""

import threading
import time
from typing import Any, Dict, List, Optional
from uuid import uuid4
from fastapi import APIRouter, Depends, Body, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from backend.models_db import AuditLog, Sensor
from backend.dependencies import get_db, get_current_user, require_permission
from backend.config import settings
from backend.grpc_security import grpc_tls_settings_from_config
from backend.services.device_safety import command_audit_details

from ai.vryndara_connector import (
    VryndaraConnector,
    VryndaraRequestError,
    VryndaraUnavailableError,
)
from ai.resource_admission import (
    ResourceAdmissionError,
    async_resource_lease,
)

router = APIRouter(prefix="/api/v1/research", tags=["AI"])

# Lazy connector initialization to avoid multiple reconnections on hot-reload
_vryndara_connector = None
_vryndara_connector_lock = threading.Lock()

def get_vryndara_connector():
    """Get or create VryndaraConnector (lazy initialization)."""
    global _vryndara_connector
    with _vryndara_connector_lock:
        if _vryndara_connector is None:
            _vryndara_connector = VryndaraConnector(
                kernel_address=f"{settings.vryndara_host}:{settings.vryndara_port}",
                fallback_mode=settings.vryndara_fallback_enabled,
                timeout=settings.vryndara_timeout,
                tls=grpc_tls_settings_from_config(settings),
            )
        return _vryndara_connector


async def _call_vryndara(method, *args, **kwargs):
    try:
        async with async_resource_lease(
            workload_type="kernel_ai_request",
            estimated_ram_mb=256,
            estimated_gpu_memory_mb=2048,
            requires_gpu=True,
        ):
            return await run_in_threadpool(method, *args, **kwargs)
    except ResourceAdmissionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except VryndaraUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except VryndaraRequestError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


# --- SCHEMAS ---

class ResearchRequest(BaseModel):
    framework: str 
    query: str = ""

class ResearchResponse(BaseModel):
    framework: str
    findings: List[Dict[str, Any]] = []
    summary: str = ""
    status: str

class GenerateScriptRequest(BaseModel):
    framework: str
    check_type: str
    zone_id: Optional[str] = None

class GenerateScreenplayRequest(BaseModel):
    context: str

class RobotCommandRequest(BaseModel):
    robot_type: str
    action: str
    parameters: Dict[str, str] = {}
    security_token: Optional[str] = None

class AuditScriptResponse(BaseModel):
    status: str
    message: str = ""
    script: str = ""

class ScreenplayResponse(BaseModel):
    status: str
    screenplay: str
    video: Dict[str, str]

class AnalyzeLogsResponse(BaseModel):
    status: str
    findings: List[str] = []
    message: str = ""

class VryndaraHealthResponse(BaseModel):
    status: str
    connected: bool

class RobotCommandResponse(BaseModel):
    status: str
    message: str = ""
    result: Dict[str, Any] = {}

# --- ENDPOINTS ---

@router.get("/health", response_model=VryndaraHealthResponse)
async def vryndara_health(current_user=Depends(get_current_user)):
    """Return the current Vryndara connection status."""
    connector = get_vryndara_connector()
    healthy = await run_in_threadpool(connector.health_check)
    return {
        "status": "connected" if healthy else "disconnected",
        "connected": healthy,
    }

@router.post("/analysis/logs", response_model=AnalyzeLogsResponse)
async def analyze_logs(
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Vryndara Brain: Analyzes the last 50 audit logs for tenant-specific anomalies.
    """
    logs = (
        db.query(AuditLog)
        .join(Sensor, AuditLog.sensor_id == Sensor.id)
        .filter(Sensor.tenant_id == current_user["tenant_id"])
        .order_by(AuditLog.created_at.desc())
        .limit(50)
        .all()
    )

    if not logs:
        return {"status": "idle", "message": "No telemetry data found to analyze.", "findings": []}

    payload_logs = [
        {
            "event_type": log.event_type,
            "sensor_id": log.sensor_id,
            "timestamp": log.created_at.isoformat(),
            "data_hash": log.data_hash,
        }
        for log in logs
    ]

    connector = get_vryndara_connector()
    result = await _call_vryndara(
        connector.analyze_audit_logs,
        logs=payload_logs,
        zone_id=str(current_user["tenant_id"]),
        project_id=f"tenant-{current_user['tenant_id']}-{int(time.time())}",
        tenant_id=current_user["tenant_id"],
    )

    findings = result.get("anomalies")
    if findings is None and isinstance(result.get("content"), str):
        findings = [result["content"]]
    if not isinstance(findings, list):
        raise HTTPException(status_code=502, detail="Vryndara response is missing an anomaly list")
    risk_assessment = result.get("risk_assessment", {})
    summary = risk_assessment.get("summary", "Vryndara processed logs.") if isinstance(risk_assessment, dict) else ""

    return {
        "status": result.get("status", "completed"),
        "findings": [str(finding) for finding in findings],
        "message": summary,
    }

@router.post("/research/framework", response_model=ResearchResponse)
async def research_framework(
    request: ResearchRequest = Body(..., example={"framework": "ISO27001", "query": "Access controls"}),
    current_user=Depends(get_current_user),
):
    """Query Vryndara for compliance framework research."""
    project_id = f"tenant-{current_user['tenant_id']}-{int(time.time())}"
    connector = get_vryndara_connector()
    result = await _call_vryndara(
        connector.research_compliance_framework,
        request.framework,
        project_id,
        tenant_id=current_user["tenant_id"],
        query=request.query or None,
    )
    controls = result.get("controls")
    description = result.get("description")
    if controls is None and isinstance(result.get("content"), str):
        controls = [{"summary": result["content"]}]
    if not isinstance(controls, list):
        raise HTTPException(status_code=502, detail="Vryndara framework response is incomplete")
    if not isinstance(description, str):
        description = str(result.get("content", ""))
    return {
        "framework": result.get("framework", request.framework),
        "findings": controls,
        "summary": description,
        "status": result.get("status", "completed"),
    }

@router.post("/generate/audit-script", response_model=AuditScriptResponse)
async def generate_audit_script(
    request: GenerateScriptRequest,
    current_user=Depends(get_current_user),
):
    """Generate an automated audit validation script."""
    connector = get_vryndara_connector()
    result = await _call_vryndara(
        connector.generate_audit_script,
        framework=request.framework,
        check_type=request.check_type,
        zone_id=request.zone_id,
        tenant_id=current_user["tenant_id"],
    )
    code = result.get("code", result.get("content"))
    if not isinstance(code, str) or not code.strip():
        raise HTTPException(status_code=502, detail="Vryndara did not return an audit script")
    return {
        "status": result.get("status", "completed"),
        "message": result.get("message", "Vryndara returned an audit script."),
        "script": code,
    }

@router.post("/generate/screenplay", response_model=ScreenplayResponse)
async def generate_screenplay(
    request: GenerateScreenplayRequest,
    current_user=Depends(get_current_user),
):
    """Generate a screenplay; video rendering is explicitly unavailable."""
    if not request.context.strip():
        raise HTTPException(status_code=422, detail="Screenplay context must not be empty")

    connector = get_vryndara_connector()
    result = await _call_vryndara(
        connector.generate_screenplay,
        request.context,
        tenant_id=current_user["tenant_id"],
    )
    screenplay = result.get("screenplay")
    video = result.get("video")
    if result.get("status") != "completed":
        raise HTTPException(
            status_code=502,
            detail=result.get("error", "Vryndara could not generate a screenplay"),
        )
    if (
        not isinstance(screenplay, str)
        or not screenplay.strip()
        or not isinstance(video, dict)
        or video.get("status") != "unavailable"
    ):
        raise HTTPException(status_code=502, detail="Vryndara screenplay response is incomplete")
    return {
        "status": "completed",
        "screenplay": screenplay,
        "video": video,
    }

@router.post("/robotic/command", response_model=RobotCommandResponse)
async def robotic_command(
    request: RobotCommandRequest,
    current_user=Depends(require_permission("devices.manage")),
    db: Session = Depends(get_db),
):
    """Reject direct Vryndara actuation until it uses the governed command path."""
    from backend.audit_utils import record_actor_audit_event
    from backend.blockchain_connector import get_blockchain_connector
    command_id = str(uuid4())
    record_actor_audit_event(
        db,
        current_user["tenant_id"],
        current_user,
        "robotic_command_blocked",
        "robot_command",
        command_id,
        {
            **command_audit_details(
                db,
                current_user["tenant_id"],
                command_id=command_id,
                command=request.action,
                parameters=request.parameters,
                decision="blocked",
                category="ungoverned_dispatch",
                reason="Direct Vryndara actuation is disabled until it uses the governed command pipeline",
                confirmation_required=True,
                operator_confirmed=False,
            ),
            "robot_type": request.robot_type,
        },
        blockchain=get_blockchain_connector(),
        outcome="blocked",
    )
    db.commit()
    raise HTTPException(
        status_code=410,
        detail="Direct Vryndara robotic commands are disabled; use a governed device-control endpoint",
    )

@router.get("/test/connector", response_model=ResearchResponse)
async def test_connector(current_user=Depends(get_current_user)):
    """Test a tenant-scoped round trip through the configured Vryndara kernel."""
    connector = get_vryndara_connector()
    result = await _call_vryndara(
        connector.research_compliance_framework,
        "ISO27001",
        f"tenant-{current_user['tenant_id']}-connector-test",
        tenant_id=current_user["tenant_id"],
    )
    controls = result.get("controls")
    description = result.get("description")
    if controls is None and isinstance(result.get("content"), str):
        controls = [{"summary": result["content"]}]
    if not isinstance(controls, list):
        raise HTTPException(status_code=502, detail="Vryndara framework response is incomplete")
    if not isinstance(description, str):
        description = str(result.get("content", ""))
    return {
        "framework": "ISO27001",
        "findings": controls,
        "summary": description,
        "status": result.get("status", "completed"),
    }
