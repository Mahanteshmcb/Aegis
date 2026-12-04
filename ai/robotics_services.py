"""Local robotics gRPC service used by the software-first Phase 2 demo."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import grpc

from ai.protos import robotics_pb2, robotics_pb2_grpc
from google.protobuf import empty_pb2
from backend.config import settings
from backend.grpc_security import GrpcTlsSettings, bind_grpc_server, grpc_tls_settings_from_config


class DemoRoboticFleetService(robotics_pb2_grpc.RoboticFleetServiceServicer):
    """Deterministic fleet service that exercises the production protobuf contract."""

    def __init__(self):
        self.robots: dict[tuple[int, str], robotics_pb2.RobotIdentity] = {}
        self.health: dict[tuple[int, str], robotics_pb2.RobotHealth] = {}
        self.positions: dict[tuple[int, str], robotics_pb2.Coordinate3D] = {}
        self.tasks: dict[tuple[int, str], robotics_pb2.TaskResult] = {}
        self.navigation_commands: dict[tuple[int, str], robotics_pb2.NavigationStatus] = {}

    @staticmethod
    def _validate_metadata(request, context):
        if request.schema_version not in {0, 1}:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Unsupported robotics schema version")
        correlation_id = getattr(request, "correlation_id", "")
        trace_id = getattr(request, "trace_id", "")
        if request.schema_version == 1 and (not correlation_id or not trace_id):
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Version 1 robotics requests require correlation metadata")

    @staticmethod
    def _robot_key(request):
        return request.tenant_id, request.robot_id

    def _require_robot_scope(self, key, zone_id, context):
        identity = self.robots.get(key)
        if identity is None:
            context.abort(grpc.StatusCode.NOT_FOUND, "Robot is not registered")
        if zone_id and identity.zone_id != zone_id:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, "Robot is not authorized for this zone")

    def RegisterRobot(self, request, context):
        self._validate_metadata(request, context)
        key = self._robot_key(request)
        identity = robotics_pb2.RobotIdentity()
        identity.CopyFrom(request)
        self.robots[key] = identity
        self.health.setdefault(
            key,
            robotics_pb2.RobotHealth(
                status=robotics_pb2.IDLE,
                battery_percent=86,
                cpu_temp_celsius=42.0,
                motor_health_percent=98,
                uptime_seconds=1,
                last_heartbeat_timestamp_ms=int(time.time() * 1000),
                schema_version=1,
                tenant_id=request.tenant_id,
                correlation_id=request.correlation_id,
                trace_id=request.trace_id,
                robot_id=request.robot_id,
            ),
        )
        self.positions.setdefault(key, robotics_pb2.Coordinate3D())
        return robotics_pb2.RobotAuthResponse(
            authenticated=True,
            auth_token=f"demo-token-{request.robot_id}",
            token_expires_in_seconds=3600,
            authorized_operations=["NAVIGATE", "TASK", "SENSOR_UPLOAD"],
            authorized_zones=["Main Lab Zone", "Field A", "Power Shed"],
        )

    def GetRobotHealth(self, request, context):
        self._validate_metadata(request, context)
        key = self._robot_key(request)
        self._require_robot_scope(key, request.zone_id, context)
        health = self.health[key]
        health.last_heartbeat_timestamp_ms = int(time.time() * 1000)
        response = robotics_pb2.RobotHealth()
        response.CopyFrom(health)
        response.correlation_id = request.correlation_id
        response.trace_id = request.trace_id
        return response

    def SendTask(self, request, context):
        self._validate_metadata(request, context)
        key = self._robot_key(request)
        self._require_robot_scope(key, request.zone_id, context)
        if request.HasField("navigation"):
            self._validate_metadata(request.navigation, context)
            if request.navigation.tenant_id != request.tenant_id:
                context.abort(grpc.StatusCode.PERMISSION_DENIED, "Task and navigation tenant identities differ")
        task_key = (request.tenant_id, request.idempotency_key or request.task_id)
        cached_result = self.tasks.get(task_key)
        if cached_result is not None:
            result = robotics_pb2.TaskResult()
            result.CopyFrom(cached_result)
            result.correlation_id = request.correlation_id
            result.trace_id = request.trace_id
            return result
        result = robotics_pb2.TaskResult(
            task_id=request.task_id,
            result=robotics_pb2.SUCCESS,
            status_message="Task accepted by the software-first fleet simulator",
            completion_percent=100,
            execution_time_ms=25,
            metrics={"mode": "simulated", "robot_id": request.robot_id},
            schema_version=1,
            tenant_id=request.tenant_id,
            correlation_id=request.correlation_id,
            trace_id=request.trace_id,
        )
        self.tasks[task_key] = result
        self.health[key].status = robotics_pb2.IDLE
        return result

    def NavigateTo(self, request, context):
        self._validate_metadata(request, context)
        key = self._robot_key(request)
        navigation_zone = int(request.zone_id) if request.zone_id.isdecimal() else 0
        self._require_robot_scope(key, navigation_zone, context)
        command_key = (request.tenant_id, request.idempotency_key or request.command_id)
        cached_status = self.navigation_commands.get(command_key)
        if cached_status is not None:
            status = robotics_pb2.NavigationStatus()
            status.CopyFrom(cached_status)
            status.correlation_id = request.correlation_id
            status.trace_id = request.trace_id
            return status
        destination = robotics_pb2.Coordinate3D()
        if request.HasField("target"):
            destination.CopyFrom(request.target.destination)
        stored_position = robotics_pb2.Coordinate3D()
        stored_position.CopyFrom(destination)
        self.positions[key] = stored_position
        status = robotics_pb2.NavigationStatus(
            command_id=request.command_id,
            current_position=destination,
            distance_to_target_m=0.0,
            heading_degrees=0.0,
            speed_mps=0.0,
            schema_version=1,
            tenant_id=request.tenant_id,
            correlation_id=request.correlation_id,
            trace_id=request.trace_id,
        )
        self.navigation_commands[command_key] = status
        return status

    def GetNavigationStatus(self, request, context):
        self._validate_metadata(request, context)
        key = self._robot_key(request)
        self._require_robot_scope(key, request.zone_id, context)
        position = self.positions[key]
        yield robotics_pb2.NavigationStatus(
            command_id="latest",
            current_position=position,
            distance_to_target_m=0.0,
            heading_degrees=0.0,
            speed_mps=0.0,
        )

    def ReportSensorData(self, request, context):
        self._validate_metadata(request, context)
        key = self._robot_key(request)
        self._require_robot_scope(key, request.zone_id, context)
        if request.health.tenant_id not in {0, request.tenant_id}:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, "Robot health tenant identity differs")
        if request.HasField("health"):
            self.health[key].CopyFrom(request.health)
        return empty_pb2.Empty()

    def EmergencyStop(self, request, context):
        self._validate_metadata(request, context)
        key = self._robot_key(request)
        self._require_robot_scope(key, request.zone_id, context)
        self.health[key].status = robotics_pb2.OFFLINE
        return empty_pb2.Empty()

    def CancelTask(self, request, context):
        self._validate_metadata(request, context)
        self._require_robot_scope(self._robot_key(request), request.zone_id, context)
        return empty_pb2.Empty()

    def ListActiveRobots(self, request, context):
        self._validate_metadata(request, context)
        for (tenant_id, _robot_id), health in self.health.items():
            if tenant_id == request.tenant_id:
                yield health


def create_robotics_server(
    host: str = "127.0.0.1",
    port: int = 50052,
    tls: GrpcTlsSettings | None = None,
):
    """Create a loopback demo server or an mTLS-protected remote server."""
    server = grpc.server(ThreadPoolExecutor(max_workers=10))
    robotics_pb2_grpc.add_RoboticFleetServiceServicer_to_server(DemoRoboticFleetService(), server)
    bound_port = bind_grpc_server(
        server,
        host,
        port,
        tls=tls or grpc_tls_settings_from_config(settings),
    )
    server.bound_port = bound_port
    return server
