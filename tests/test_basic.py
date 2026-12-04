import pytest
from backend.models_db import AuditLog, Session as UserSession


def test_backend_health():
    # Placeholder test
    assert True


def test_login_creates_audit_log(client):
    email = "auditlogin@example.com"
    password = "auditpass"
    tenant_name = "Audit Login Tenant"

    client.post("/api/v1/tenants", json={"name": tenant_name})
    client.post("/api/v1/auth/register", json={
        "email": email,
        "password": password,
        "tenant_id": 1,
        "role": "admin",
    })

    login_resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login_resp.status_code == 200, login_resp.text
    token = login_resp.json()["access_token"]

    audit_resp = client.get("/api/v1/audit", headers={"Authorization": f"Bearer {token}"})
    assert audit_resp.status_code == 200, audit_resp.text
    logs = audit_resp.json()
    assert any(log.get("event_type") in {"login_success", "user_login", "auth_login"} for log in logs)


def test_logout_revokes_session_and_records_session_duration(client, test_db):
    email = "logout-audit@example.com"
    password = "auditpass"
    tenant_response = client.post("/api/v1/tenants", json={"name": "Logout Audit Tenant"})
    tenant_id = tenant_response.json()["id"]
    register_response = client.post("/api/v1/auth/register", json={
        "email": email,
        "password": password,
        "tenant_id": tenant_id,
        "role": "admin",
    })
    assert register_response.status_code == 200

    login_response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login_response.status_code == 200
    token = login_response.json()["access_token"]
    logout_response = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})

    assert logout_response.status_code == 200
    assert logout_response.json()["session_duration_seconds"] >= 0
    db = test_db()
    try:
        session = db.query(UserSession).filter_by(
            user_id=register_response.json()["id"],
            token_type="access",
        ).one()
        refresh_session = db.query(UserSession).filter_by(
            user_id=register_response.json()["id"],
            token_type="refresh",
        ).one()
        audit = db.query(AuditLog).filter_by(event_type="user_logout", actor_user_id=session.user_id).one()
        assert session.revoked is True
        assert refresh_session.revoked is True
        assert audit.actor_email == email
        assert audit.entity_type == "session"
        assert audit.outcome == "success"
        assert audit.details["session_duration_seconds"] >= 0
    finally:
        db.close()


def auth_headers(client, email="user@example.com", password="testpass", tenant_name="Test Tenant"):
    # Register tenant
    client.post("/api/v1/tenants", json={"name": tenant_name})
    # Register user
    user_data = {
        "email": email,
        "password": password,
        "tenant_id": 1,
        "role": "admin"
    }
    client.post("/api/v1/auth/register", json=user_data)
    # Login user
    login_data = {"email": email, "password": password, "tenant_id": 1, "role": "admin"}
    resp = client.post("/api/v1/auth/login", json=login_data)
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}

def test_create_zone(client, test_db):
    headers = auth_headers(client)
    zone_data = {
        "name": "Zone 1",
        "description": "Test zone",
        "location": "Building A",
        "tenant_id": 1
    }
    response = client.post("/api/v1/zones", json=zone_data, headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == zone_data["name"]
    assert data["tenant_id"] == zone_data["tenant_id"]

    update_response = client.put(f"/api/v1/zones/{data['id']}", json={"name": "Updated Zone"}, headers=headers)
    assert update_response.status_code == 200
    assert update_response.json()["name"] == "Updated Zone"

    delete_response = client.delete(f"/api/v1/zones/{data['id']}", headers=headers)
    assert delete_response.status_code == 200
    db = test_db()
    try:
        zone_logs = db.query(AuditLog).filter(AuditLog.entity_type == "zone", AuditLog.entity_id == str(data["id"])).all()
        assert {log.event_type for log in zone_logs} >= {"zone_created", "zone_updated", "zone_deleted"}
    finally:
        db.close()

def test_create_and_get_sensor(client):
    headers = auth_headers(client)
    # Create a sensor
    sensor_data = {"tenant_id": 1, "type": "temperature", "location": "Room 101"}
    response = client.post("/api/v1/sensors", json=sensor_data, headers=headers)
    assert response.status_code == 200
    sensor = response.json()
    # Ingest sensor data
    ingest_data = {"sensor_id": sensor["id"], "value": 23.5, "unit": "C", "timestamp": "2026-03-22T10:00:00Z"}
    ingest_response = client.post("/api/v1/sensors/data", json=ingest_data, headers=headers)
    assert ingest_response.status_code == 200
    ingest_result = ingest_response.json()
    assert ingest_result["value"] == 23.5
    # Get sensor data
    get_response = client.get(f"/api/v1/sensors/{sensor['id']}/data", headers=headers)
    assert get_response.status_code == 200
    get_result = get_response.json()
    assert get_result["value"] == 23.5


def test_sensor_list_returns_name_type_and_location(client):
    headers = auth_headers(client, email="sensorlist@example.com", password="pass123", tenant_name="Sensor List Tenant")

    zone_response = client.post(
        "/api/v1/zones",
        json={"name": "Lab Zone", "description": "Test zone", "location": "Building A"},
        headers=headers,
    )
    assert zone_response.status_code == 200, zone_response.text
    zone_id = zone_response.json()["id"]

    sensor_response = client.post(
        "/api/v1/sensors",
        json={"name": "Lab Temperature Sensor", "type": "temperature", "location": "Room 101", "zone_id": zone_id},
        headers=headers,
    )
    assert sensor_response.status_code == 200, sensor_response.text

    list_response = client.get("/api/v1/sensors", headers=headers)
    assert list_response.status_code == 200, list_response.text
    payload = list_response.json()
    assert any(
        item.get("name") == "Lab Temperature Sensor"
        and item.get("type") == "temperature"
        and item.get("location") == "Room 101"
        for item in payload
    )


def test_ai_orchestrator():

    # Placeholder test
    assert True

def test_unauthorized_access(client):
    # No token
    zone_data = {"name": "Zone 2", "description": "No auth", "location": "B", "tenant_id": 1}
    response = client.post("/api/v1/zones", json=zone_data)
    assert response.status_code == 401

def test_forbidden_access_wrong_role(client):
    # Register tenant and user as viewer
    client.post("/api/v1/tenants", json={"name": "Tenant Viewer"})
    user_data = {
        "email": "viewer@example.com",
        "password": "testpass",
        "tenant_id": 2,
        "role": "viewer"
    }
    client.post("/api/v1/auth/register", json=user_data)
    login_data = {"email": "viewer@example.com", "password": "testpass", "tenant_id": 2, "role": "viewer"}
    resp = client.post("/api/v1/auth/login", json=login_data)
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    # Try to create zone (admin only)
    zone_data = {"name": "Zone Viewer", "description": "Should fail", "location": "B", "tenant_id": 2}
    response = client.post("/api/v1/zones", json=zone_data, headers=headers)
    assert response.status_code in (401, 403)

def test_cross_tenant_isolation(client):
    # Tenant 1 admin
    headers1 = auth_headers(client, email="admin1@example.com", password="pass1", tenant_name="Tenant 1")
    # Tenant 2 admin
    client.post("/api/v1/tenants", json={"name": "Tenant 2"})
    user_data2 = {
        "email": "admin2@example.com",
        "password": "pass2",
        "tenant_id": 2,
        "role": "admin"
    }
    client.post("/api/v1/auth/register", json=user_data2)
    login_data2 = {"email": "admin2@example.com", "password": "pass2", "tenant_id": 2, "role": "admin"}
    resp2 = client.post("/api/v1/auth/login", json=login_data2)
    token2 = resp2.json()["access_token"]
    headers2 = {"Authorization": f"Bearer {token2}"}
    # Tenant 1 creates a zone
    zone_data1 = {"name": "Zone T1", "description": "T1", "location": "A", "tenant_id": 1}
    resp_zone1 = client.post("/api/v1/zones", json=zone_data1, headers=headers1)
    assert resp_zone1.status_code == 200
    zone_id = resp_zone1.json()["id"]
    # Tenant 2 tries to access tenant 1's zone (should fail or not found)
    resp_get = client.get(f"/api/v1/zones/{zone_id}", headers=headers2)
    assert resp_get.status_code in (401, 403, 404)

def test_token_refresh(client):
    # Register and login
    client.post("/api/v1/tenants", json={"name": "Tenant Refresh"})
    user_data = {
        "email": "refresh@example.com",
        "password": "testpass",
        "tenant_id": 3,
        "role": "admin"
    }
    client.post("/api/v1/auth/register", json=user_data)
    login_data = {"email": "refresh@example.com", "password": "testpass", "tenant_id": 3, "role": "admin"}
    resp = client.post("/api/v1/auth/login", json=login_data)
    assert resp.status_code == 200
    tokens = resp.json()
    refresh_token = tokens["refresh_token"]
    # Use refresh token
    resp_refresh = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
        headers={"X-CSRF-Token": client.cookies.get("aegis_csrf", "")},
    )
    assert resp_refresh.status_code == 200
    new_tokens = resp_refresh.json()
    assert "access_token" in new_tokens