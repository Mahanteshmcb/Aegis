# Vryndara Connector for Aegis
# Bridge between Aegis audit engine and Vryndara's multi-agent orchestration platform
#
# Purpose: Connect Aegis to Vryndara Researcher, Coder, and Brain agents
# Enables: Compliance framework research, audit script generation, data analysis
#
# Date: March 19, 2026
# Status: Versioned client; live interoperability requires a compatible kernel

import json
import threading
import uuid
import logging
import time
from typing import Dict, Optional, Any, List
from queue import Empty, Queue
from datetime import datetime
from backend.grpc_security import GrpcTlsSettings, create_client_channel

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

import grpc
from ai.protos import vryndara_pb2, vryndara_pb2_grpc


class VryndaraUnavailableError(RuntimeError):
    """The Vryndara kernel cannot accept or complete this request."""


class VryndaraRequestError(RuntimeError):
    """The Vryndara kernel rejected a request or returned an invalid response."""

# ═══════════════════════════════════════════════════════════════════
# VRYNDARA CONNECTOR FOR AEGIS
# ═══════════════════════════════════════════════════════════════════

class VryndaraConnector:
    SYNCHRONOUS_AGENT_IDS = {
        "researcher-1",
        "coder-alpha",
        "Kernel-Orchestrator",
        "media-director",
    }

    AGENT_IDS = {
        "researcher-agent": "researcher-1",
        "researcher-1": "researcher-1",
        "coder-1": "coder-alpha",
        "brain-1": "Kernel-Orchestrator",
        "media-director": "media-director",
    }

    """
    Synchronous wrapper around gRPC client for Aegis audit operations.
    
    Handles communication with Vryndara agents:
    - Researcher Agent: Compliance framework research
    - Coder Agent: Generate audit validation scripts
    - Brain Agent: Data analysis and decision support
    - Media Director: Screenplay generation only; no video rendering
    
    Features:
    - Correlated request/response over the checked-in Vryndara gRPC contract
    - Bounded request deadlines and listener reconnects
    - Explicit errors instead of fabricated offline results
    
    Example:
        connector = VryndaraConnector(
            app_id="aegis-audit-engine",
            kernel_address="localhost:50051"
        )
        
        # Research compliance framework
        findings = connector.research_compliance_framework(
            standard="ISO27001",
            project_id="AUD-2024-001"
        )
        
        # Generate validation script
        script = connector.generate_audit_script(
            framework="GDPR",
            check_type="data_processing_agreement"
        )
    """
    MAX_REQUEST_TIMEOUT_SECONDS = 120.0
    
    def __init__(self, 
                 app_id: str = "aegis-audit-engine",
                 kernel_address: str = "localhost:50051",
                 fallback_mode: bool = True,
                 timeout: float = 5.0,
                 tls: GrpcTlsSettings = GrpcTlsSettings()):
        """
        Initialize Vryndara connector for Aegis.
        
        Args:
            app_id: Unique identifier for Aegis in Vryndara
            kernel_address: Vryndara kernel address (host:port)
            fallback_mode: Kept for settings compatibility; unavailable results
                are never synthesized.
        """
        
        self.app_id = app_id
        self.kernel_address = kernel_address
        self.fallback_mode = fallback_mode
        self.timeout = timeout
        self.tls = tls
        self.is_connected = False
        self._closed = threading.Event()
        self._state_lock = threading.Lock()
        self._response_lock = threading.Lock()
        self._subscription_ready = threading.Event()
        self._subscription_call = None
        
        # gRPC connection
        self.channel = None
        self.stub = None
        
        # Response queues for each request ID
        self.response_queues: Dict[str, Queue] = {}
        self._listener_thread: threading.Thread | None = None
        
        logger.info(f"✅ VryndaraConnector initialized: {app_id} → {kernel_address}")
        
        # Initialize gRPC connection
        self._init_grpc()
        
        if self.stub is not None:
            self._start_listener()
    
    def _init_grpc(self):
        """Initialize gRPC connection to Vryndara kernel."""
        try:
            host, port = self.kernel_address.rsplit(":", 1)
            self.channel = create_client_channel(host, int(port), tls=self.tls)
            self.stub = vryndara_pb2_grpc.KernelStub(self.channel)
            self.is_connected = self._register_agent()
            if not self.is_connected:
                raise VryndaraUnavailableError("Vryndara kernel rejected agent registration")
            logger.info(f"✅ Connected to Vryndara kernel at {self.kernel_address}")
        except (grpc.RpcError, ValueError, VryndaraUnavailableError) as e:
            logger.warning("Vryndara connection failed at %s: %s", self.kernel_address, e)
            self.is_connected = False

    def _agent_info(self):
        return vryndara_pb2.AgentInfo(
            id=self.app_id,
            capabilities=[
                "audit.research",
                "audit.analysis",
                "audit.code_generation",
                "media.screenplay",
            ],
            status="active",
            schema_version="v1",
        )

    def _register_agent(self) -> bool:
        if self.stub is None:
            return False
        acknowledgement = self.stub.Register(self._agent_info(), timeout=self.timeout)
        if not acknowledgement.success:
            logger.warning("Vryndara registration rejected: %s", acknowledgement.error)
            return False
        return True
    
    def _start_listener(self):
        """Start gRPC listener in background thread."""
        
        def listener_thread():
            retry_delay = 0.25
            while not self._closed.is_set():
                stub = self.stub
                if stub is None:
                    self._closed.wait(retry_delay)
                    retry_delay = min(retry_delay * 2, 5.0)
                    continue
                try:
                    if not self.is_connected and not self._register_agent():
                        raise VryndaraUnavailableError("Vryndara agent registration failed")
                    call = stub.Subscribe(self._agent_info())
                    with self._state_lock:
                        self._subscription_call = call
                        self.is_connected = True
                    retry_delay = 0.25
                    for signal in call:
                        if signal.type == "SUBSCRIBED":
                            self._subscription_ready.set()
                            continue
                        with self._response_lock:
                            response_key = signal.correlation_id or signal.id
                            response_queue = self.response_queues.get(response_key)
                        if response_queue is not None:
                            response_queue.put(signal)
                    if not self._closed.is_set():
                        logger.warning("Vryndara subscription ended; reconnecting")
                except (grpc.RpcError, VryndaraUnavailableError) as exc:
                    if not self._closed.is_set():
                        logger.warning("Vryndara subscription failed: %s", exc)
                finally:
                    with self._state_lock:
                        self._subscription_call = None
                        self._subscription_ready.clear()
                        if not self._closed.is_set():
                            self.is_connected = False
                if not self._closed.is_set():
                    self._closed.wait(retry_delay)
                    retry_delay = min(retry_delay * 2, 5.0)

        self._listener_thread = threading.Thread(
            target=listener_thread,
            name=f"vryndara-listener-{self.app_id}",
            daemon=True,
        )
        self._listener_thread.start()
    
    def _send_request_and_wait(self,
                               agent_id: str,
                               payload: Dict[str, Any],
                               timeout: int = 30,
                               tenant_id: Optional[int] = None) -> Dict[str, Any]:
        """Send a request to an agent and wait for response."""
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        request_timeout = min(float(timeout), self.MAX_REQUEST_TIMEOUT_SECONDS)
        if not self.is_connected or self.stub is None:
            raise VryndaraUnavailableError("Vryndara kernel is disconnected")
        if not self._subscription_ready.wait(timeout=min(self.timeout, request_timeout)):
            raise VryndaraUnavailableError("Vryndara response subscription is not ready")

        request_id = str(uuid.uuid4())
        target_agent_id = self.AGENT_IDS.get(agent_id)
        if target_agent_id is None:
            raise VryndaraRequestError(f"Vryndara agent {agent_id!r} is not configured")
        task = payload.get("query") or payload.get("task") or json.dumps(payload, sort_keys=True)
        prompt = (
            f"Aegis task: {payload.get('context', {}).get('task_type', 'analysis')}\n"
            f"Tenant ID: {tenant_id if tenant_id is not None else 'unspecified'}\n"
            f"Input: {task}\n"
            f"Context: {json.dumps(payload, sort_keys=True)}\n"
            "Return only the requested result. Do not claim physical actions were performed."
        )
        response_queue: Queue = Queue(maxsize=1)
        with self._response_lock:
            self.response_queues[request_id] = response_queue
        try:
            signal = vryndara_pb2.Signal(
                id=request_id,
                source_agent_id=self.app_id,
                target_agent_id=target_agent_id,
                type="TASK_REQUEST",
                payload=prompt,
                timestamp=int(time.time() * 1000),
                schema_version="v1",
                tenant_id=tenant_id if tenant_id is not None else 0,
                correlation_id=request_id,
                trace_id=request_id,
            )
            publish_timeout = (
                request_timeout
                if target_agent_id in self.SYNCHRONOUS_AGENT_IDS
                else min(request_timeout, self.timeout)
            )
            acknowledgement = self.stub.Publish(signal, timeout=publish_timeout)
            if not acknowledgement.success:
                raise VryndaraRequestError(
                    f"Vryndara rejected the request: {acknowledgement.error or 'no reason given'}"
                )
            if target_agent_id == "Kernel-Orchestrator":
                content = acknowledgement.error.strip()
                if not content:
                    raise VryndaraRequestError("Vryndara kernel returned an empty analysis")
                return {"content": content, "status": "completed"}
            try:
                response = response_queue.get(timeout=request_timeout)
            except Empty as exc:
                raise VryndaraUnavailableError(
                    f"Vryndara agent {target_agent_id} did not respond before the {request_timeout:g}s deadline"
                ) from exc
            if response.type != "TASK_RESULT" or not response.payload.strip():
                raise VryndaraRequestError("Vryndara returned an invalid task result")
            try:
                result = json.loads(response.payload)
            except json.JSONDecodeError:
                result = {"content": response.payload}
            if not isinstance(result, dict):
                result = {"content": response.payload}
            if (
                not response.id
                or response.source_agent_id != target_agent_id
                or response.target_agent_id != self.app_id
                or response.correlation_id != request_id
                or response.tenant_id != (tenant_id or 0)
                or response.trace_id != request_id
            ):
                raise VryndaraRequestError("Vryndara response identity or correlation did not match")
            return self._normalize_response(result)
        except grpc.RpcError as exc:
            if exc.code() == grpc.StatusCode.UNAVAILABLE:
                self.is_connected = False
            raise VryndaraUnavailableError(f"Vryndara gRPC request failed: {exc.code().name}") from exc
        finally:
            with self._response_lock:
                self.response_queues.pop(request_id, None)

    @staticmethod
    def _normalize_response(result: Dict[str, Any]) -> Dict[str, Any]:
        if result:
            return result
        raise VryndaraRequestError("Vryndara returned an empty response object")
    
    # ─────────────────────────────────────────────────────────────
    # RESEARCH OPERATIONS
    # ─────────────────────────────────────────────────────────────
    
    def research_compliance_framework(self, 
                                     standard: str, 
                                     project_id: str,
                                     include_controls: bool = True,
                                     timeout: int = 30,
                                     tenant_id: Optional[int] = None,
                                     query: Optional[str] = None) -> Dict[str, Any]:
        """
        Research a compliance framework using Vryndara Researcher agent.
        
        Args:
            standard: Framework name (ISO27001, GDPR, SOC2, PCI-DSS, HIPAA, etc.)
            project_id: Aegis audit project ID for tracking
            include_controls: Include detailed control information
            timeout: Max wait time in seconds
        
        Returns:
            {
              framework: str,
              description: str,
              controls: List[Dict],
              applicability: Dict,
              references: List[str],
              updated: datetime
            }
        """
        
        payload = {
            "query": query or f"Provide detailed {standard} compliance framework with all controls and requirements",
            "context": {
                "source_app": "aegis",
                "project_id": project_id,
                "task_type": "compliance_research",
                "include_details": include_controls
            },
            "timestamp": datetime.utcnow().isoformat()
        }
        
        return self._send_request_and_wait(
            agent_id="researcher-1",
            payload=payload,
            timeout=timeout,
            tenant_id=tenant_id,
        )
    
    def research_specific_requirement(self,
                                     standard: str,
                                     requirement_id: str,
                                     project_id: str,
                                     timeout: int = 20,
                                     tenant_id: Optional[int] = None) -> Dict[str, Any]:
        """
        Research a specific control or requirement within a framework.
        
        Args:
            standard: Framework (ISO27001, etc.)
            requirement_id: Specific requirement ID (e.g., "A.5.1")
            project_id: Audit project ID
            timeout: Max wait time
        
        Returns:
            {requirement_id, title, description, scope, implementation_guidance, ...}
        """
        
        payload = {
            "query": f"Explain {standard} requirement {requirement_id} in detail",
            "context": {
                "source_app": "aegis",
                "project_id": project_id,
                "task_type": "requirement_research",
                "standard": standard,
                "requirement": requirement_id
            },
            "timestamp": datetime.utcnow().isoformat()
        }
        
        return self._send_request_and_wait(
            agent_id="researcher-1",
            payload=payload,
            timeout=timeout,
            tenant_id=tenant_id,
        )
    
    # ─────────────────────────────────────────────────────────────
    # CODE GENERATION OPERATIONS
    # ─────────────────────────────────────────────────────────────
    
    def generate_audit_script(self,
                             framework: str,
                             check_type: str,
                             zone_id: Optional[str] = None,
                             timeout: int = 30,
                             tenant_id: Optional[int] = None) -> Dict[str, Any]:
        """
        Generate Python audit validation script using Vryndara Coder agent.
        
        Args:
            framework: Compliance framework (ISO27001, GDPR, etc.)
            check_type: Type of check (data_processing, access_control, encryption, etc.)
            zone_id: Optional zone to audit (for multi-zone systems)
            timeout: Max wait time
        
        Returns:
            {
              code: str,           # Python code
              imports: List[str],
              functions: List[str],
              class_definitions: List[str],
              usage_example: str,
              test_cases: List[str]
            }
        
        Example:
            script = connector.generate_audit_script(
                framework="GDPR",
                check_type="data_processing_agreement"
            )
            
            # Save and execute
            with open("audit_gdpr.py", "w") as f:
                f.write(script['code'])
        """
        
        payload = {
            "task": f"Generate Python audit script for {framework} {check_type}",
            "context": {
                "source_app": "aegis",
                "task_type": "audit_script_generation",
                "framework": framework,
                "check_type": check_type,
                "zone_id": zone_id
            },
            "timestamp": datetime.utcnow().isoformat()
        }
        
        return self._send_request_and_wait(
            agent_id="coder-1",
            payload=payload,
            timeout=timeout,
            tenant_id=tenant_id,
        )
    
    def generate_remediation_code(self,
                                 issue: str,
                                 framework: str,
                                 timeout: int = 30,
                                 tenant_id: Optional[int] = None) -> Dict[str, Any]:
        """
        Generate remediation/fix code for a compliance issue.
        
        Args:
            issue: Description of the compliance issue
            framework: Applicable compliance framework
            timeout: Max wait time
        
        Returns:
            {code: str, explanation: str, deployment_notes: str, ...}
        """
        
        payload = {
            "task": f"Generate Python code to remediate: {issue} (for {framework})",
            "context": {
                "source_app": "aegis",
                "task_type": "remediation_generation",
                "issue": issue,
                "framework": framework
            },
            "timestamp": datetime.utcnow().isoformat()
        }
        
        return self._send_request_and_wait(
            agent_id="coder-1",
            payload=payload,
            timeout=timeout,
            tenant_id=tenant_id,
        )

    def generate_screenplay(self,
                            context: str,
                            timeout: int = 60,
                            tenant_id: Optional[int] = None) -> Dict[str, Any]:
        """Generate a screenplay through Vryndara without attempting video rendering."""
        if not isinstance(context, str) or not context.strip():
            raise ValueError("Screenplay context must be a non-empty string")

        payload = {
            "query": context.strip(),
            "context": {
                "source_app": "aegis",
                "task_type": "screenplay_generation",
            },
        }
        return self._send_request_and_wait(
            agent_id="media-director",
            payload=payload,
            timeout=timeout,
            tenant_id=tenant_id,
        )

    def send_robotic_command(self,
                             robot_type: str,
                             action: str,
                             parameters: Dict[str, str],
                             security_token: Optional[str] = None,
                             timeout: int = 30,
                             tenant_id: Optional[int] = None) -> Dict[str, Any]:
        """
        Dispatch a robotic command through the Vryndara orchestration layer.

        Args:
            robot_type: Type of robotic asset (AegisRover, CanopyDrone, AgriSwarmBot)
            action: Command action (navigate, inspect, harvest, charge, standby)
            parameters: Command parameters as key/value pairs
            security_token: Optional signed token for secure routing
            timeout: Max wait time

        Returns:
            Command execution acknowledgement and metadata.
        """
        raise VryndaraRequestError(
            "Vryndara AI cannot actuate robots; use the authorized robotics adapter"
        )
    
    # ─────────────────────────────────────────────────────────────
    # ANALYSIS OPERATIONS
    # ─────────────────────────────────────────────────────────────
    
    def analyze_audit_logs(self,
                          logs: List[Dict[str, Any]],
                          zone_id: str,
                          project_id: str,
                          timeout: int = 30,
                          tenant_id: Optional[int] = None) -> Dict[str, Any]:
        """
        Analyze audit logs using Vryndara Brain agent.
        
        Args:
            logs: List of audit log entries
            zone_id: Zone being analyzed
            project_id: Project ID
            timeout: Max wait time
        
        Returns:
            {
              anomalies: List[Dict],
              patterns: List[str],
              risk_assessment: Dict,
              recommendations: List[str]
            }
        """
        
        payload = {
            "query": f"Analyze these audit logs for anomalies and patterns",
            "logs": logs,
            "context": {
                "source_app": "aegis",
                "project_id": project_id,
                "zone_id": zone_id,
                "task_type": "log_analysis"
            },
            "timestamp": datetime.utcnow().isoformat()
        }
        
        return self._send_request_and_wait(
            agent_id="brain-1",
            payload=payload,
            timeout=timeout,
            tenant_id=tenant_id,
        )
    
    def assess_compliance_gap(self,
                             standard: str,
                             current_controls: Dict[str, bool],
                             zone_id: str,
                             timeout: int = 30,
                             tenant_id: Optional[int] = None) -> Dict[str, Any]:
        """
        Assess compliance gaps using Vryndara Brain agent.
        
        Args:
            standard: Framework (ISO27001, etc.)
            current_controls: Dict of implemented controls {control_id: is_implemented}
            zone_id: Zone being assessed
            timeout: Max wait time
        
        Returns:
            {
              gap_summary: str,
              missing_controls: List[str],
              impact: str,
              priority_items: List[str],
              estimated_effort: str
            }
        """
        
        payload = {
            "query": f"Assess {standard} compliance gaps for these controls",
            "controls": current_controls,
            "context": {
                "source_app": "aegis",
                "zone_id": zone_id,
                "task_type": "compliance_gap_assessment"
            },
            "timestamp": datetime.utcnow().isoformat()
        }
        
        return self._send_request_and_wait(
            agent_id="brain-1",
            payload=payload,
            timeout=timeout,
            tenant_id=tenant_id,
        )
    
    # ─────────────────────────────────────────────────────────────
    # UTILITIES
    # ─────────────────────────────────────────────────────────────
    
    def health_check(self) -> bool:
        """Check the channel and verify connectivity using the contract's Register RPC."""
        if self.channel is None or self.stub is None:
            return False
        try:
            grpc.channel_ready_future(self.channel).result(timeout=self.timeout)
            registered = self._register_agent()
            healthy = registered and self._subscription_ready.wait(timeout=self.timeout)
            self.is_connected = healthy
            return healthy
        except (grpc.FutureTimeoutError, grpc.RpcError, VryndaraUnavailableError) as e:
            self.is_connected = False
            logger.warning("Vryndara health check failed: %s", e)
            return False

    def close(self) -> None:
        """Stop the listener and close the gRPC channel during application shutdown."""
        closed = getattr(self, "_closed", None)
        if closed is not None:
            closed.set()
        self.is_connected = False
        subscription = getattr(self, "_subscription_call", None)
        if subscription is not None:
            subscription.cancel()
        self._subscription_call = None
        channel = self.channel
        self.channel = None
        self.stub = None
        listener = self._listener_thread
        try:
            if channel is not None:
                channel.close()
        finally:
            if listener is not None and listener is not threading.current_thread():
                listener.join(timeout=min(max(self.timeout, 0.1), 2.0))
            self._listener_thread = None
            with self._response_lock:
                self.response_queues.clear()

    def disconnect(self) -> None:
        """Disconnect from the Vryndara kernel."""
        self.close()
    
    def get_registered_agents(self) -> List[str]:
        """List all Vryndara agents available to Aegis."""
        return [
            "researcher-1",      # Web research, compliance frameworks
            "coder-1",           # Code generation
            "brain-1",           # Reasoning and analysis
            "engineer-1",        # Infrastructure planning
            "director-1"         # Workflow orchestration
        ]


# ═══════════════════════════════════════════════════════════════════
# FASTAPI INTEGRATION
# ═══════════════════════════════════════════════════════════════════

"""
To use VryndaraConnector in Aegis FastAPI backend:

# backend/routers/research.py
from fastapi import APIRouter, HTTPException
from services.vryndara_connector import VryndaraConnector

router = APIRouter(prefix="/api/v1/research", tags=["research"])
connector = VryndaraConnector()

@router.get("/framework/{standard}")
async def research_framework(standard: str, project_id: str):
    '''Research a compliance framework'''
    result = connector.research_compliance_framework(standard, project_id)
    if not result:
        raise HTTPException(status_code=503, detail="Vryndara unavailable")
    return result

@router.post("/audit-script")
async def generate_script(framework: str, check_type: str):
    '''Generate audit validation script'''
    result = connector.generate_audit_script(framework, check_type)
    return result

@router.post("/analyze-logs")
async def analyze_logs(logs: List[Dict], zone_id: str):
    '''Analyze audit logs for anomalies'''
    result = connector.analyze_audit_logs(logs, zone_id, "project-001")
    return result
"""

# ═══════════════════════════════════════════════════════════════════
# WEEK 2 INTEGRATION CHECKLIST
# ═══════════════════════════════════════════════════════════════════

"""
✓ Day 8 (FastAPI Scaffolding):
  - Import VryndaraConnector in backend/main.py
  - Create routers/research.py with research endpoints
  - Create routers/analysis.py with analysis endpoints

✓ Day 9 (Database Setup):
  - Create database models for audit findings
  - Store Vryndara responses in SQLite

✓ Day 10 (Authentication):
  - Add JWT middleware
  - Protect Vryndara endpoints with RBAC

✓ Day 11 (Health Check):
  - Add Vryndara health check to startup
  - Report connectivity status in /health endpoint

✓ Day 12-13 (Testing):
  - Unit tests for Vryndara requests
  - Integration tests with mock responses
  - Error handling tests

✓ Day 14 (Documentation):
  - Document all Vryndara endpoints
  - Add examples to API docs
"""
