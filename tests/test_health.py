"""
Aegis Backend - Health Endpoint Tests
"""
from datetime import datetime, timedelta, timezone
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock
import asyncio

import pytest
from sqlalchemy.exc import SQLAlchemyError

from backend import realtime
from backend.dependencies import get_db
from backend.models_db import ScheduledRoboticTask
from backend.routers.health import _backup_health
from backend.services import digital_twin_retention


def test_health_check(client):
    """Test health check endpoint."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ["ok", "healthy", "degraded", "unhealthy"]
    assert data["backend"] == "running"
    assert data["database"] in ["connected", "disconnected"]
    assert data["execution_mode"] == "simulation_only"
    assert data["vryndara"] in ["connected", "disconnected", "fallback"]
    assert data["uptime_seconds"] >= 0
    assert data["timestamp"] is not None


def test_liveness_check_does_not_probe_dependencies(client, monkeypatch):
    vryndara_probe = Mock()
    monkeypatch.setattr(
        "backend.routers.health._check_vryndara_connection",
        vryndara_probe,
    )

    response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "backend": "running"}
    vryndara_probe.assert_not_called()


def test_readiness_check_reports_simulation_mode_when_database_is_available(client):
    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "execution_mode": "simulation_only",
    }


def test_readiness_is_not_blocked_by_vryndara_outage(client, monkeypatch):
    vryndara_probe = Mock(side_effect=RuntimeError("kernel offline"))
    monkeypatch.setattr(
        "backend.routers.health._check_vryndara_connection",
        vryndara_probe,
    )

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    vryndara_probe.assert_not_called()


def test_readiness_mode_reflects_physical_control_gate(client, monkeypatch):
    from backend.config import settings
    from backend.device_adapters import AdapterRegistry, GrpcAdapter

    registry = AdapterRegistry()
    registry.register(GrpcAdapter(lambda device_id: lambda request: None))
    monkeypatch.setattr("backend.routers.health.adapter_registry", registry)
    monkeypatch.setattr(settings, "physical_control_enabled", False)

    disabled = client.get("/api/v1/health/ready")
    assert disabled.json()["execution_mode"] == "simulation_only"

    monkeypatch.setattr(settings, "physical_control_enabled", True)
    enabled = client.get("/api/v1/health/ready")
    assert enabled.json()["execution_mode"] == "hardware_enabled"


def test_readiness_check_fails_when_database_query_fails(client, monkeypatch):
    class UnavailableSession:
        def execute(self, *_args, **_kwargs):
            raise SQLAlchemyError("database unavailable")

    monkeypatch.setitem(
        client.app.dependency_overrides,
        get_db,
        lambda: UnavailableSession(),
    )

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json()["detail"] == "Database unavailable"


def test_detailed_health_reports_vryndara_outage_as_degraded(client, monkeypatch):
    observed_timeouts = []

    def disconnected_vryndara(timeout_seconds):
        observed_timeouts.append(timeout_seconds)
        return False

    monkeypatch.setattr(
        "backend.routers.health._check_vryndara_connection",
        disconnected_vryndara,
    )
    monkeypatch.setattr("backend.routers.health.Web3", None)

    response = client.get(
        "/api/v1/health/detailed",
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200
    assert response.json()["vryndara"] == "disconnected"
    assert response.json()["status"] == "degraded"
    assert observed_timeouts == [0.5]


def test_detailed_health_reports_observed_request_and_error_counts(client, monkeypatch):
    monkeypatch.setattr(
        "backend.routers.health._check_vryndara_connection",
        lambda *_args: False,
    )
    monkeypatch.setattr("backend.routers.health.Web3", None)
    headers = {"Authorization": "Bearer test-token"}

    before = client.get("/api/v1/health/detailed", headers=headers).json()
    assert client.get("/").status_code == 200
    assert client.get("/missing-health-metrics-route").status_code == 404
    after = client.get("/api/v1/health/detailed", headers=headers).json()

    assert after["request_count"] - before["request_count"] == 3
    assert after["error_count"] - before["error_count"] == 1
    assert after["request_latency_ms_avg"] >= 0
    assert after["request_latency_ms_p95"] >= 0
    assert 0 < after["request_latency_sample_count"] <= 256


def test_detailed_health_detects_a_stale_simulation_worker(client, monkeypatch):
    monkeypatch.setattr("backend.routers.health._check_vryndara_connection", lambda *_args: False)
    monkeypatch.setattr("backend.routers.health.Web3", None)
    monkeypatch.setattr(realtime, "_simulation_tick", ("healthy", monotonic() - 30))
    monkeypatch.setattr(digital_twin_retention, "_last_run", ("failed", monotonic() - 60))

    response = client.get(
        "/api/v1/health/detailed",
        headers={"Authorization": "Bearer test-token"},
    )
    assert response.status_code == 200
    assert response.json()["simulation_worker_status"] == "stale"
    assert response.json()["simulation_last_success_age_seconds"] >= 30
    assert response.json()["retention_last_run_status"] == "failed"
    assert response.json()["retention_last_success_age_seconds"] >= 60
    assert client.get("/api/v1/health/ready").status_code == 200


@pytest.mark.asyncio
async def test_retention_worker_records_full_partial_and_failed_runs(monkeypatch):
    async def stop_after_one_cycle(_interval):
        raise asyncio.CancelledError

    monkeypatch.setattr(
        digital_twin_retention, "asyncio",
        SimpleNamespace(to_thread=asyncio.to_thread, sleep=stop_after_one_cycle),
    )
    monkeypatch.setattr(digital_twin_retention, "_last_run", ("not_run", None))
    result = {"telemetry": 0, "media": 0, "media_skipped": 0, "recommendation_feedback": 0}
    cleanup = Mock(return_value=result)
    monkeypatch.setattr(digital_twin_retention, "cleanup_expired_digital_twin_data", cleanup)

    with pytest.raises(asyncio.CancelledError):
        await digital_twin_retention.retention_cleanup_loop()
    completed = digital_twin_retention._last_run
    assert completed[0] == "completed"
    assert completed[1] is not None

    result["media_skipped"] = 1
    with pytest.raises(asyncio.CancelledError):
        await digital_twin_retention.retention_cleanup_loop()
    assert digital_twin_retention._last_run == ("partial", completed[1])

    cleanup.side_effect = RuntimeError("cleanup failed")
    with pytest.raises(asyncio.CancelledError):
        await digital_twin_retention.retention_cleanup_loop()
    assert digital_twin_retention._last_run == ("failed", completed[1])


def test_detailed_health_reports_media_filesystem_capacity(client, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        "backend.routers.health._check_vryndara_connection",
        lambda *_args: False,
    )
    monkeypatch.setattr("backend.routers.health.Web3", None)
    monkeypatch.setattr(
        "backend.routers.health.shutil.disk_usage",
        lambda _path: SimpleNamespace(total=1000, free=400),
    )

    response = client.get(
        "/api/v1/health/detailed",
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200
    assert response.json()["media_filesystem_capacity_status"] == "available"
    assert response.json()["media_filesystem_total_bytes"] == 1000
    assert response.json()["media_filesystem_free_bytes"] == 400


def test_detailed_health_surfaces_media_capacity_probe_failure(client, monkeypatch):
    monkeypatch.setattr(
        "backend.routers.health._check_vryndara_connection",
        lambda *_args: False,
    )
    monkeypatch.setattr("backend.routers.health.Web3", None)
    monkeypatch.setattr(
        "backend.routers.health.shutil.disk_usage",
        Mock(side_effect=OSError("storage unavailable")),
    )

    response = client.get(
        "/api/v1/health/detailed",
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200
    assert response.json()["media_filesystem_capacity_status"] == "unavailable"
    assert response.json()["media_filesystem_total_bytes"] is None
    assert response.json()["media_filesystem_free_bytes"] is None


def test_detailed_health_reports_robot_queue_and_backup_heartbeat(client, test_db, monkeypatch, tmp_path):
    monkeypatch.setattr(
        "backend.routers.health._check_vryndara_connection",
        lambda *_args: False,
    )
    monkeypatch.setattr("backend.routers.health.Web3", None)
    heartbeat = tmp_path / "backup-heartbeat"
    heartbeat.write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
    monkeypatch.setattr(
        "backend.config.settings.backup_heartbeat_path",
        str(heartbeat),
    )
    with test_db() as db:
        db.add_all(
            ScheduledRoboticTask(tenant_id=1, task_id=f"queue-{status}", operation_type="inspect", status=status)
            for status in ("pending", "assigned", "in_progress", "completed")
        )
        db.commit()

    response = client.get(
        "/api/v1/health/detailed",
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["backup_status"] == "healthy"
    assert payload["robot_task_queue_status"] == "available"
    assert payload["robot_task_queue_pending_count"] == 1
    assert payload["robot_task_queue_active_count"] == 2


def test_detailed_health_reports_queue_query_failure_without_fake_counts(client, monkeypatch, caplog):
    db = Mock()
    db.query.side_effect = SQLAlchemyError("queue probe fixture diagnostic")
    monkeypatch.setitem(client.app.dependency_overrides, get_db, lambda: db)
    monkeypatch.setattr("backend.routers.health._check_vryndara_connection", lambda *_args: True)
    web3 = Mock()
    web3.return_value.is_connected.return_value = True
    monkeypatch.setattr("backend.routers.health.Web3", web3)
    monkeypatch.setattr("backend.config.settings.backup_heartbeat_path", None)

    response = client.get("/api/v1/health/detailed", headers={"Authorization": "Bearer test-token"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["database"] == "connected"
    assert payload["robot_task_queue_status"] == "unavailable"
    assert payload["robot_task_queue_pending_count"] is None
    assert payload["robot_task_queue_active_count"] is None
    assert "queue probe fixture diagnostic" not in response.text
    assert "queue probe fixture diagnostic" not in caplog.text


@pytest.mark.parametrize(("hours_from_now", "expected"), [(-27, "stale"), (-1, "healthy"), (1, "failed")])
def test_backup_heartbeat_checks_recorded_age(monkeypatch, tmp_path, hours_from_now, expected):
    heartbeat = tmp_path / "backup-heartbeat"
    timestamp = datetime.now(timezone.utc) + timedelta(hours=hours_from_now)
    heartbeat.write_text(timestamp.isoformat(), encoding="utf-8")
    monkeypatch.setattr("backend.config.settings.backup_heartbeat_path", str(heartbeat))

    status, age = _backup_health()

    assert status == expected
    if expected == "failed":
        assert age is None
    else:
        assert age == pytest.approx(-hours_from_now * 3600, abs=5)


def test_root_endpoint(client):
    """Test root endpoint."""
    response = client.get("/")
    assert response.status_code == 200
    
    data = response.json()
    assert data["name"] == "Aegis"
    assert data["status"] == "running"
    assert data["docs"] == "/docs"
    assert data["health"] == "/api/v1/health"


def test_swagger_docs(client):
    """Test OpenAPI documentation endpoint."""
    response = client.get("/docs")
    assert response.status_code == 200
    assert "swagger" in response.text.lower()
