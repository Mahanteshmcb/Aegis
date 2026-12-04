import httpx
import pytest

from scripts.probe_pilot import canonical_origin, observed_hsts_max_age, probe_pilot


ORIGIN = "https://pilot.example.com"


@pytest.mark.parametrize("origin", [
    "http://pilot.example.com", "https://user@pilot.example.com",
    "https://pilot.example.com/path", "https://pilot.example.com?token=t",
])
def test_pilot_probe_requires_an_https_origin(origin):
    with pytest.raises(ValueError):
        canonical_origin(origin)


def test_pilot_probe_sends_credentials_only_to_authenticated_https_routes():
    def handle(request):
        if request.url.scheme == "http":
            assert "Authorization" not in request.headers
            return httpx.Response(308, headers={"Location": ORIGIN + request.url.path})
        if request.url.path.startswith("/api/v1/health/"):
            assert "Authorization" not in request.headers
            return httpx.Response(
                200, headers={"Strict-Transport-Security": "max-age=86400"},
                json={"execution_mode": "simulation_only"},
            )
        assert request.url.host == "pilot.example.com"
        assert request.headers["Authorization"] == "Bearer fixture-token"
        assert request.method == "GET"
        return httpx.Response(200, json={})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        report = probe_pilot(client, ORIGIN, seconds=0, device_id=5, token="fixture-token")
    assert report["passed"]
    assert report["readiness_hsts_max_age_seconds"] == 86400
    assert report["requests"] == 4
    assert "fixture-token" not in str(report)


def test_pilot_probe_rejects_wrong_mode_and_does_not_follow_redirects():
    def handle(request):
        assert request.url.host == "pilot.example.com"
        if request.url.scheme == "http":
            return httpx.Response(308, headers={"Location": "https://other.invalid"})
        if request.url.path.endswith("/ready"):
            return httpx.Response(200, json={"execution_mode": "hardware_enabled"})
        if request.url.path.endswith("/history"):
            return httpx.Response(302, headers={"Location": "https://other.invalid"})
        return httpx.Response(200, json={})

    with httpx.Client(transport=httpx.MockTransport(handle), follow_redirects=True) as client:
        report = probe_pilot(client, ORIGIN, seconds=0, device_id=5, token="fixture-token")
    assert not report["passed"]
    assert not report["http_redirect"]
    assert report["errors"] == 2


@pytest.mark.parametrize(("fields", "expected"), [
    ([], None),
    (["includeSubDomains"], None),
    (['includeSubDomains; Max-Age="600"'], 600),
    (["max-age=0"], 0),
    (["max-age=-1"], None),
    (["max-age=600; max-age=0"], None),
    (["max-age=600", "max-age=0"], 600),
])
def test_hsts_probe_observes_the_first_response_field(fields, expected):
    headers = httpx.Headers([("Strict-Transport-Security", field) for field in fields])
    assert observed_hsts_max_age(headers) == expected


def test_pilot_probe_reports_tls_connection_failure_without_exception_text():
    def handle(request):
        if request.url.scheme == "http":
            return httpx.Response(308, headers={"Location": ORIGIN + request.url.path})
        raise httpx.ConnectError("synthetic certificate diagnostic", request=request)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        report = probe_pilot(client, ORIGIN, seconds=0)

    assert not report["passed"]
    assert report["http_redirect"]
    assert report["readiness_hsts_max_age_seconds"] is None
    assert report["endpoints"]["/api/v1/health/ready"]["failures"] == {"ConnectError": 1}
    assert "synthetic certificate diagnostic" not in str(report)


def test_pilot_probe_handles_zero_elapsed_smoke_check(monkeypatch):
    monkeypatch.setattr("scripts.probe_pilot.monotonic", lambda: 1.0)

    def handle(request):
        if request.url.scheme == "http":
            return httpx.Response(308, headers={"Location": ORIGIN + request.url.path})
        return httpx.Response(200, json={"execution_mode": "simulation_only"})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        report = probe_pilot(client, ORIGIN, seconds=0)

    assert report["passed"]
    assert report["elapsed_seconds"] == 0
    assert report["throughput_per_second"] == 0


@pytest.mark.parametrize(("detailed_mode", "passed"), [("simulation_only", True), ("hardware_enabled", False)])
def test_pilot_probe_collects_allowlisted_metrics_from_local_admin_endpoint(client, monkeypatch, detailed_mode, passed):
    monkeypatch.setattr("backend.routers.health._check_vryndara_connection", lambda *_: False)
    monkeypatch.setattr("backend.routers.health.Web3", None)
    monkeypatch.setattr("backend.config.settings.backup_heartbeat_path", None)
    detailed_calls = []

    def handle(request):
        if request.url.scheme == "http":
            assert "Authorization" not in request.headers
            return httpx.Response(308, headers={"Location": ORIGIN + request.url.path})
        if request.url.path.endswith("/detailed"):
            detailed_calls.append(request)
            assert request.url.host == "pilot.example.com"
            assert request.headers["Authorization"] == "Bearer test-token"
            response = client.get(request.url.path, headers={"Authorization": "Bearer test-token"})
            assert response.status_code == 200
            payload = response.json()
            payload["fixture_extra"] = "untrusted field value"
            payload["execution_mode"] = detailed_mode
            payload["robot_task_queue_status"] = "unavailable"
            payload["robot_task_queue_pending_count"] = None
            payload["robot_task_queue_active_count"] = None
            return httpx.Response(200, json=payload)
        assert "Authorization" not in request.headers
        return httpx.Response(200, json={"execution_mode": "simulation_only"})

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        report = probe_pilot(http, ORIGIN, seconds=0, token="test-token", operations=True)

    assert len(detailed_calls) == 1
    assert report["passed"] is passed
    assert report["operations"]["collected"]
    metrics = report["operations"]["metrics"]
    assert metrics["database"] == "connected"
    assert metrics["robot_task_queue_status"] == "unavailable"
    assert metrics["robot_task_queue_pending_count"] is None
    assert metrics["backup_status"] == "not_configured"
    assert "untrusted field value" not in str(report)
    assert "test-token" not in str(report)


@pytest.mark.parametrize(("status", "expected"), [
    (302, {"collected": False, "http_status": 302}),
    (403, {"collected": False, "http_status": 403}),
    (200, {"collected": False, "error": "invalid_health_sample"}),
])
def test_operations_sample_reports_failure_without_following_redirects_or_echoing_body(status, expected):
    def handle(request):
        assert request.url.host == "pilot.example.com"
        if request.url.scheme == "http":
            return httpx.Response(308, headers={"Location": ORIGIN + request.url.path})
        if request.url.path.endswith("/detailed"):
            return httpx.Response(
                status, headers={"Location": "https://other.invalid/"},
                json={"database": "synthetic private diagnostic"},
            )
        return httpx.Response(200, json={"execution_mode": "simulation_only"})

    with httpx.Client(transport=httpx.MockTransport(handle), follow_redirects=True) as http:
        report = probe_pilot(http, ORIGIN, seconds=0, token="test-token", operations=True)

    assert not report["passed"]
    assert report["operations"] == expected
    assert "synthetic private diagnostic" not in str(report)
