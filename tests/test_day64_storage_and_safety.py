import asyncio
from datetime import datetime, timedelta
import pytest

from backend.models_db import AuditLog, Tenant, Sensor
from backend.models.safety import SafetyRule, SafetyEvent, EmergencyStop
from backend.models.lab_automation import AutomationDevice, AutomationJob, AutomationExecutionLog
from backend.services.automation_scheduler import check_safety_for_tenant, _execute_job


def create_tenant(session):
    tenant = Tenant(name=f"Tenant {datetime.utcnow().timestamp()}")
    session.add(tenant)
    session.commit()
    session.refresh(tenant)
    return tenant


def test_storage_facilities_and_inventory_endpoints(client, test_db):
    db = test_db()
    create_tenant(db)
    headers = {"Authorization": "Bearer test-token"}

    facility_payload = {
        "name": "Seed Vault A",
        "location": "Basement 1",
        "type": "cold",
        "capacity": 150.0,
    }
    resp = client.post("/api/v1/storage/facilities", json=facility_payload, headers=headers)
    assert resp.status_code == 200
    facility = resp.json()
    assert facility["name"] == facility_payload["name"]
    assert facility["location"] == facility_payload["location"]
    assert facility["type"] == facility_payload["type"]

    inventory_payload = {
        "facility_id": facility["id"],
        "name": "Cryogenic Seed Batch",
        "description": "High-value seed inventory",
        "quantity": 12.5,
        "unit": "kg",
        "lot_number": "SEED-2026-01",
        "expires_at": datetime.utcnow().isoformat(),
    }
    resp = client.post("/api/v1/storage/inventory", json=inventory_payload, headers=headers)
    assert resp.status_code == 200
    item = resp.json()
    assert item["facility_id"] == facility["id"]
    assert item["name"] == inventory_payload["name"]

    list_resp = client.get("/api/v1/storage/facilities", headers=headers)
    assert list_resp.status_code == 200
    facilities = list_resp.json()
    assert any(f["id"] == facility["id"] for f in facilities)

    items_resp = client.get("/api/v1/storage/inventory", headers=headers)
    assert items_resp.status_code == 200
    items = items_resp.json()
    assert any(i["id"] == item["id"] for i in items)

    update_resp = client.put(
        f"/api/v1/storage/inventory/{item['id']}",
        json={"quantity": 9.5, "lot_number": "SEED-2026-UPDATED"},
        headers=headers,
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["quantity"] == 9.5
    assert update_resp.json()["lot_number"] == "SEED-2026-UPDATED"

    blocked_delete = client.delete(f"/api/v1/storage/facilities/{facility['id']}", headers=headers)
    assert blocked_delete.status_code == 409

    delete_item = client.delete(f"/api/v1/storage/inventory/{item['id']}", headers=headers)
    assert delete_item.status_code == 200
    delete_facility = client.delete(f"/api/v1/storage/facilities/{facility['id']}", headers=headers)
    assert delete_facility.status_code == 200


def test_check_safety_blocks_for_active_estop(test_db):
    db = test_db()
    tenant = create_tenant(db)
    estop = EmergencyStop(tenant_id=tenant.id, active=True, reason="Test emergency stop")
    db.add(estop)
    db.commit()

    blocked, reason, rule_id = check_safety_for_tenant(db, tenant.id)
    assert blocked is True
    assert "Emergency Stop active" in reason
    assert rule_id is None


def test_conflicting_active_safety_rules_block_deterministically(test_db):
    db = test_db()
    tenant = create_tenant(db)
    sensor = Sensor(
        tenant_id=tenant.id,
        type="temperature",
        location="Zone A",
        last_reading={"temperature": 35},
    )
    db.add(sensor)
    db.flush()
    first_rule = SafetyRule(
        tenant_id=tenant.id,
        name="High-temperature limit",
        sensor_type="temperature",
        metric="temperature",
        operator="gt",
        threshold=30,
        enabled=True,
    )
    second_rule = SafetyRule(
        tenant_id=tenant.id,
        name="Conflicting lower limit",
        sensor_type="temperature",
        metric="temperature",
        operator="gt",
        threshold=20,
        enabled=True,
    )
    db.add_all([first_rule, second_rule])
    db.commit()

    blocked, reason, rule_id = check_safety_for_tenant(db, tenant.id)

    assert blocked is True
    assert rule_id == first_rule.id
    assert "High-temperature limit" in reason


def test_execute_job_blocks_when_safety_rule_violates(test_db, monkeypatch):
    db = test_db()
    tenant = create_tenant(db)

    sensor = Sensor(
        tenant_id=tenant.id,
        type="air_quality",
        location="Lab 1",
        last_reading={"co2": {"ppm": 1200}},
    )
    db.add(sensor)

    rule = SafetyRule(
        tenant_id=tenant.id,
        name="CO2 limit",
        sensor_type="air",
        metric="co2.ppm",
        operator="gt",
        threshold=1000.0,
        severity="critical",
        enabled=True,
    )
    db.add(rule)
    db.commit()

    job = AutomationJob(
        tenant_id=tenant.id,
        device_id=None,
        name="Test HVAC Activation",
        command="activate_climate_control",
        scheduled_at=datetime.utcnow(),
        status="pending",
    )
    db.add(job)
    db.commit()

    async def no_sleep(duration):
        return None

    monkeypatch.setattr("backend.services.automation_scheduler.asyncio.sleep", no_sleep)

    async def run_job():
        await _execute_job(db, job)

    asyncio.run(run_job())
    db.refresh(job)

    assert job.status == "blocked"
    event = db.query(SafetyEvent).filter(SafetyEvent.tenant_id == tenant.id).first()
    assert event is not None
    assert "blocked at execution" in event.message
    assert event.severity == "critical"


def test_execute_job_blocks_interlocked_automation_device(test_db):
    db = test_db()
    tenant = create_tenant(db)
    device = AutomationDevice(
        tenant_id=tenant.id,
        name="Interlocked pump",
        device_type="pump",
        interlocked=True,
        status="online",
    )
    db.add(device)
    db.commit()
    job = AutomationJob(
        tenant_id=tenant.id,
        device_id=device.id,
        name="Activate interlocked pump",
        command="on",
        status="pending",
    )
    db.add(job)
    db.commit()

    asyncio.run(_execute_job(db, job))

    db.refresh(job)
    assert job.status == "blocked"
    assert db.query(AutomationExecutionLog).filter(
        AutomationExecutionLog.job_id == job.id
    ).count() == 0
    event = db.query(SafetyEvent).filter(SafetyEvent.tenant_id == tenant.id).first()
    assert event is not None
    assert "Device interlock is active" in event.message


def test_execute_job_blocks_unconfirmed_legacy_command_and_audits_it(test_db):
    db = test_db()
    tenant = create_tenant(db)
    device = AutomationDevice(
        tenant_id=tenant.id,
        name="Unconfirmed pump",
        device_type="pump",
        status="online",
        last_seen=datetime.utcnow(),
    )
    db.add(device)
    db.commit()
    job = AutomationJob(
        tenant_id=tenant.id,
        device_id=device.id,
        name="Unconfirmed pump start",
        command="start",
        operator_confirmed=False,
        status="pending",
    )
    db.add(job)
    db.commit()

    asyncio.run(_execute_job(db, job))

    db.refresh(job)
    assert job.status == "blocked"
    assert db.query(AutomationExecutionLog).filter_by(job_id=job.id).count() == 0
    event = db.query(SafetyEvent).filter_by(tenant_id=tenant.id).one()
    assert "Operator confirmation was not recorded" in event.message
    audit = db.query(AuditLog).filter_by(
        event_type="automation_job_command_blocked",
        entity_id=str(job.id),
    ).one()
    assert audit.details["block_category"] == "confirmation"
    assert audit.actor_email == "automation_scheduler"


def test_execute_job_blocks_missing_tenant_device_and_audits_it(test_db):
    db = test_db()
    tenant = create_tenant(db)
    job = AutomationJob(
        tenant_id=tenant.id,
        device_id=987654,
        name="Missing device command",
        command="start",
        operator_confirmed=True,
        status="pending",
    )
    db.add(job)
    db.commit()

    asyncio.run(_execute_job(db, job))

    db.refresh(job)
    assert job.status == "blocked"
    assert db.query(AutomationExecutionLog).filter_by(job_id=job.id).count() == 0
    audit = db.query(AuditLog).filter_by(
        event_type="automation_job_command_blocked",
        entity_id=str(job.id),
    ).one()
    assert audit.details["block_category"] == "availability"
    assert audit.details["command_id"]
    assert "unavailable" in audit.details["block_reason"]


@pytest.mark.parametrize(
    ("status", "last_seen_offset", "command", "expected_reason"),
    [
        ("offline", timedelta(0), "on", "offline device"),
        ("online", timedelta(minutes=-6), "on", "stale data"),
        ("online", timedelta(0), "set_setpoint", "setpoint parameter is required"),
    ],
)
def test_execute_job_blocks_unsafe_automation_device_commands(
    test_db, status, last_seen_offset, command, expected_reason
):
    db = test_db()
    tenant = create_tenant(db)
    device = AutomationDevice(
        tenant_id=tenant.id,
        name="Bounded pump",
        device_type="pump",
        status=status,
        last_seen=datetime.utcnow() + last_seen_offset,
    )
    db.add(device)
    db.commit()
    job = AutomationJob(
        tenant_id=tenant.id,
        device_id=device.id,
        name="Unsafe pump command",
        command=command,
        operator_confirmed=True,
        status="pending",
    )
    db.add(job)
    db.commit()

    asyncio.run(_execute_job(db, job))

    db.refresh(job)
    assert job.status == "blocked"
    assert db.query(AutomationExecutionLog).filter(
        AutomationExecutionLog.job_id == job.id
    ).count() == 0
    event = db.query(SafetyEvent).filter(SafetyEvent.tenant_id == tenant.id).first()
    assert event is not None
    assert expected_reason in event.message


def test_scheduled_job_requires_a_tenant_owned_device(client, test_db):
    db = test_db()
    tenant = create_tenant(db)
    device = AutomationDevice(
        tenant_id=tenant.id,
        name="Scheduled pump",
        device_type="pump",
        status="online",
        last_seen=datetime.utcnow(),
    )
    db.add(device)
    db.commit()
    headers = {"Authorization": "Bearer test-token"}
    payload = {
        "name": "Start pump",
        "device_id": device.id,
        "command": "start",
    }

    created = client.post("/api/v1/lab/jobs", headers=headers, json=payload)
    assert created.status_code == 428
    payload["confirmed"] = True
    created = client.post("/api/v1/lab/jobs", headers=headers, json=payload)
    assert created.status_code == 200, created.text

    payload["device_id"] = device.id + 100
    missing_device = client.post("/api/v1/lab/jobs", headers=headers, json=payload)
    assert missing_device.status_code == 404

    payload["device_id"] = None
    device_less = client.post("/api/v1/lab/jobs", headers=headers, json=payload)
    assert device_less.status_code == 422


def test_running_an_unconfirmed_scheduled_job_requires_confirmation(client, test_db):
    db = test_db()
    tenant = create_tenant(db)
    device = AutomationDevice(
        tenant_id=tenant.id,
        name="Run-confirmation pump",
        device_type="pump",
        status="online",
        last_seen=datetime.utcnow(),
    )
    db.add(device)
    db.flush()
    job = AutomationJob(
        tenant_id=tenant.id,
        device_id=device.id,
        name="Existing unconfirmed job",
        command="start",
        operator_confirmed=False,
        status="pending",
    )
    db.add(job)
    db.commit()
    job_id = job.id
    db.close()

    headers = {"Authorization": "Bearer test-token"}
    blocked = client.post(f"/api/v1/lab/jobs/{job_id}/run", headers=headers)
    assert blocked.status_code == 428

    confirmed = client.post(
        f"/api/v1/lab/jobs/{job_id}/run",
        headers=headers,
        json={"confirmed": True},
    )
    assert confirmed.status_code == 200, confirmed.text
    db = test_db()
    try:
        assert db.query(AutomationJob).filter_by(id=job_id).one().operator_confirmed
    finally:
        db.close()


def test_scheduled_job_only_persists_explicit_operator_confirmation(client, test_db):
    db = test_db()
    tenant = create_tenant(db)
    device = AutomationDevice(
        tenant_id=tenant.id,
        name="Confirmation-state pump",
        device_type="pump",
        status="online",
        last_seen=datetime.utcnow(),
    )
    db.add(device)
    db.commit()
    headers = {"Authorization": "Bearer test-token"}

    created = client.post(
        "/api/v1/lab/jobs",
        headers=headers,
        json={
            "name": "Stop pump",
            "device_id": device.id,
            "command": "off",
        },
    )
    assert created.status_code == 200, created.text
    job_id = created.json()["id"]
    assert created.json()["operator_confirmed"] is False
    with test_db() as audit_db:
        creation_audit = audit_db.query(AuditLog).filter_by(
            event_type="automation_job_created",
            entity_id=str(job_id),
        ).one()
        assert creation_audit.details["operator_confirmed"] is False

    unconfirmed_update = client.patch(
        f"/api/v1/lab/jobs/{job_id}",
        headers=headers,
        json={"command": "start"},
    )
    assert unconfirmed_update.status_code == 428

    confirmed_update = client.patch(
        f"/api/v1/lab/jobs/{job_id}",
        headers=headers,
        json={"command": "start", "confirmed": True},
    )
    assert confirmed_update.status_code == 200, confirmed_update.text
    assert confirmed_update.json()["operator_confirmed"] is True
    with test_db() as audit_db:
        update_audit = audit_db.query(AuditLog).filter_by(
            event_type="automation_job_updated",
            entity_id=str(job_id),
        ).order_by(AuditLog.id.desc()).first()
        assert update_audit.details["operator_confirmed"] is True
