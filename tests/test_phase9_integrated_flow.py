from datetime import datetime, timezone

from backend.models.digital_twin import DigitalTwinDevice
from backend.models.safety import SafetyEvent
from backend.models_db import AuditLog


def test_tenant_sensor_rule_recommendation_command_audit_flow(
    client, test_db, monkeypatch
):
    monkeypatch.setattr("backend.routers.digital_twin.SessionLocal", test_db)
    emitted_events = []

    async def capture_event(event_name, payload, tenant_id):
        emitted_events.append((event_name, payload, tenant_id))

    monkeypatch.setattr(
        "backend.routers.digital_twin.realtime.emit_tenant_event",
        capture_event,
    )
    headers = {"Authorization": "Bearer test-token"}
    now = datetime.now(timezone.utc).isoformat()

    sensor_response = client.post(
        "/api/v1/digital-twin/devices",
        headers=headers,
        json={
            "device_id": "phase9-temperature",
            "name": "Phase 9 temperature",
            "kind": "sensor",
            "device_type": "temperature",
            "state": {"value": 20, "unit": "C", "sampled_at": now},
        },
    )
    assert sensor_response.status_code == 200, sensor_response.text
    sensor_id = sensor_response.json()["id"]

    actuator_response = client.post(
        "/api/v1/digital-twin/devices",
        headers=headers,
        json={
            "device_id": "phase9-pump",
            "name": "Phase 9 pump",
            "kind": "actuator",
            "device_type": "pump",
            "control_mode": "manual",
            "automation_policy": {
                "operating_bounds": {"flow": {"min": 0, "max": 30}},
            },
            "state": {"output": "idle"},
        },
    )
    assert actuator_response.status_code == 200, actuator_response.text
    actuator_id = actuator_response.json()["id"]

    rule_response = client.post(
        "/api/v1/safety/rules",
        headers=headers,
        json={
            "name": "Phase 9 high-temperature interlock",
            "sensor_type": "temperature",
            "metric": "temperature",
            "operator": "gt",
            "threshold": 30,
            "severity": "critical",
        },
    )
    assert rule_response.status_code == 200, rule_response.text
    rule_id = rule_response.json()["id"]

    telemetry_response = client.post(
        f"/api/v1/digital-twin/devices/{sensor_id}/telemetry",
        headers=headers,
        json={
            "device_id": "phase9-temperature",
            "tenant_id": 1,
            "sensor_type": "temperature",
            "value": 39,
            "unit": "C",
            "sampled_at": now,
        },
    )
    assert telemetry_response.status_code == 200, telemetry_response.text

    history = client.get(
        f"/api/v1/digital-twin/devices/{sensor_id}/history",
        headers=headers,
    )
    assert history.status_code == 200, history.text
    assert history.json()["data"][-1]["snapshot"]["state"]["value"] == 39

    health = client.get("/api/v1/digital-twin/health", headers=headers)
    assert health.status_code == 200, health.text
    recommendation = next(
        item
        for item in health.json()["recommendations"]
        if item["source_device_id"] == "phase9-temperature"
    )
    recommendation_source = recommendation["evidence"][0]
    assert recommendation_source["adapter_type"] == "simulation"
    assert recommendation_source["simulation_enabled"] is False
    active_alert = next(
        item
        for item in health.json()["alert_summary"]["alerts"]
        if item["device_id"] == "phase9-temperature"
    )
    assert active_alert["adapter_type"] == "simulation"
    assert active_alert["simulation_enabled"] is False
    feedback = client.post(
        f"/api/v1/digital-twin/recommendations/{recommendation['recommendation_id']}/feedback",
        headers=headers,
        json={"action": "accept"},
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["recommendation_id"] == recommendation["recommendation_id"]
    with test_db() as db:
        assert db.query(AuditLog).filter_by(
            event_type="device_commanded",
            entity_id="phase9-pump",
        ).count() == 0

    denied = client.post(
        f"/api/v1/digital-twin/devices/{actuator_id}/control",
        headers=headers,
        json={"command": "start"},
    )
    assert denied.status_code == 423

    recovery = client.post(
        f"/api/v1/digital-twin/devices/{sensor_id}/telemetry",
        headers=headers,
        json={
            "device_id": "phase9-temperature",
            "tenant_id": 1,
            "sensor_type": "temperature",
            "value": 20,
            "unit": "C",
            "sampled_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert recovery.status_code == 200, recovery.text
    scene_devices = client.get(
        "/api/v1/digital-twin/devices",
        headers=headers,
    )
    assert scene_devices.status_code == 200, scene_devices.text
    scene_sensor = next(
        item
        for item in scene_devices.json()
        if item["device_id"] == "phase9-temperature"
    )
    assert scene_sensor["state"]["value"] == 20
    assert scene_sensor["adapter_type"] == "simulation"
    assert scene_sensor["simulation_enabled"] is False
    event_names = {event_name for event_name, _, _ in emitted_events}
    assert "digital_twin:device_update" in event_names
    assert "digital_twin:alert" in event_names
    assert "digital_twin:alert_cleared" in event_names

    approved = client.post(
        f"/api/v1/digital-twin/devices/{actuator_id}/control",
        headers=headers,
        json={"command": "start", "parameters": {"flow": 22}},
    )
    assert approved.status_code == 428

    approved = client.post(
        f"/api/v1/digital-twin/devices/{actuator_id}/control",
        headers=headers,
        json={
            "command": "start",
            "parameters": {"flow": 22},
            "confirmed": True,
        },
    )
    assert approved.status_code == 200, approved.text
    delivery = approved.json()["state"]["last_command_delivery"]
    assert delivery["accepted"] is True
    assert delivery["command_id"]

    rate_limited = client.post(
        f"/api/v1/digital-twin/devices/{actuator_id}/control",
        headers=headers,
        json={
            "command": "start",
            "parameters": {"flow": 22},
            "confirmed": True,
        },
    )
    assert rate_limited.status_code == 429

    stopped = client.post(
        f"/api/v1/digital-twin/devices/{actuator_id}/control",
        headers=headers,
        json={"command": "stop"},
    )
    assert stopped.status_code == 200, stopped.text

    with test_db() as db:
        trigger = db.query(SafetyEvent).filter_by(
            rule_id=rule_id,
            decision="trigger",
        ).one()
        alert_audit = db.query(AuditLog).filter_by(
            event_type="digital_twin.alert_started",
            entity_id=str(sensor_id),
        ).one()
        clear = db.query(SafetyEvent).filter_by(
            rule_id=rule_id,
            decision="clear",
        ).one()
        assert alert_audit.details["adapter_type"] == "simulation"
        assert alert_audit.details["simulation_enabled"] is False
        assert alert_audit.details["commissioned"] is False
        assert trigger.input_reference
        assert trigger.rule_version == rule_response.json()["version"]
        assert clear.input_reference
        blocked_audits = db.query(AuditLog).filter_by(
            event_type="device_command_blocked",
            entity_id="phase9-pump",
        ).all()
        blocked_audit = next(
            row for row in blocked_audits
            if row.details["block_category"] == "safety"
        )
        assert blocked_audit.details["block_category"] == "safety"
        assert blocked_audit.details["adapter_type"] == "simulation"
        assert blocked_audit.details["simulation_enabled"] is True
        command_audits = db.query(AuditLog).filter_by(
            event_type="device_commanded",
            entity_id="phase9-pump",
        ).all()
        assert len(command_audits) == 2
        assert all(row.actor_user_id == 1 for row in command_audits)
        assert all(row.details["command_id"] for row in command_audits)
        assert all(row.details["adapter_type"] == "simulation" for row in command_audits)
        assert all(row.details["simulation_enabled"] is True for row in command_audits)
