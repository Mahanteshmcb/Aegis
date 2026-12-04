import asyncio
from datetime import datetime, timedelta

from backend.database import Zone
from backend.models.hvac_schedule import HVACSchedule
from backend.models.lab_automation import (
    AutomationDevice,
    AutomationExecutionLog,
    AutomationJob,
)
from backend.models_db import AuditLog, Tenant
from backend.services import automation_scheduler


def _create_hvac_target(db, capabilities=None, status="online", last_seen=None):
    tenant = Tenant(id=1, name="HVAC tenant")
    db.add(tenant)
    db.flush()
    zone = Zone(tenant_id=tenant.id, name="North zone")
    db.add(zone)
    db.flush()
    device = AutomationDevice(
        tenant_id=tenant.id,
        zone_id=zone.id,
        name="North HVAC",
        device_type="hvac",
        capabilities=capabilities or {
            "operating_bounds": {"setpoint": {"min": 18, "max": 26}}
        },
        status=status,
        last_seen=last_seen or datetime.utcnow(),
    )
    db.add(device)
    db.commit()
    return tenant.id, zone.id, device.id


def test_hvac_schedule_requires_confirmation_and_operating_bounds(client, test_db):
    with test_db() as db:
        _, zone_id, _ = _create_hvac_target(db)

    headers = {"Authorization": "Bearer test-token"}
    payload = {
        "name": "Morning setpoint",
        "zone_id": zone_id,
        "setpoint": 21,
        "scheduled_at": (datetime.utcnow() + timedelta(hours=1)).isoformat(),
    }

    unconfirmed = client.post("/api/v1/hvac/schedules", headers=headers, json=payload)
    assert unconfirmed.status_code == 428

    payload["operator_confirmed"] = True
    outside_bounds = {**payload, "setpoint": 30}
    rejected = client.post(
        "/api/v1/hvac/schedules", headers=headers, json=outside_bounds
    )
    assert rejected.status_code == 422

    created = client.post("/api/v1/hvac/schedules", headers=headers, json=payload)
    assert created.status_code == 200, created.text
    assert created.json()["operator_confirmed"] is True


def test_hvac_schedule_target_changes_need_new_confirmation(client, test_db):
    with test_db() as db:
        _, zone_id, _ = _create_hvac_target(db)

    headers = {"Authorization": "Bearer test-token"}
    created = client.post(
        "/api/v1/hvac/schedules",
        headers=headers,
        json={
            "name": "Morning setpoint",
            "zone_id": zone_id,
            "setpoint": 21,
            "scheduled_at": (datetime.utcnow() + timedelta(hours=1)).isoformat(),
            "operator_confirmed": True,
        },
    )
    assert created.status_code == 200, created.text
    schedule_id = created.json()["id"]

    changed = client.put(
        f"/api/v1/hvac/schedules/{schedule_id}",
        headers=headers,
        json={"setpoint": 22},
    )
    assert changed.status_code == 428

    confirmed_change = client.put(
        f"/api/v1/hvac/schedules/{schedule_id}",
        headers=headers,
        json={"setpoint": 22, "operator_confirmed": True},
    )
    assert confirmed_change.status_code == 200, confirmed_change.text
    assert confirmed_change.json()["setpoint"] == 22


def test_hvac_schedule_requires_one_tenant_owned_device(client, test_db):
    with test_db() as db:
        _, zone_id, _ = _create_hvac_target(db)
        db.add(Zone(tenant_id=2, name="Other tenant zone"))
        db.add(
            AutomationDevice(
                tenant_id=1,
                zone_id=zone_id,
                name="Duplicate HVAC",
                device_type="hvac",
                capabilities={
                    "operating_bounds": {"setpoint": {"min": 18, "max": 26}}
                },
                status="online",
                last_seen=datetime.utcnow(),
            )
        )
        db.commit()
        other_zone_id = db.query(Zone.id).filter_by(tenant_id=2).one()[0]

    headers = {"Authorization": "Bearer test-token"}
    payload = {
        "name": "Morning setpoint",
        "setpoint": 21,
        "scheduled_at": (datetime.utcnow() + timedelta(hours=1)).isoformat(),
        "operator_confirmed": True,
    }
    other_tenant_zone = client.post(
        "/api/v1/hvac/schedules",
        headers=headers,
        json={**payload, "zone_id": other_zone_id},
    )
    assert other_tenant_zone.status_code == 404

    ambiguous_target = client.post(
        "/api/v1/hvac/schedules",
        headers=headers,
        json={**payload, "zone_id": zone_id},
    )
    assert ambiguous_target.status_code == 409


def test_hvac_scheduler_blocks_device_that_goes_offline(client, test_db, monkeypatch):
    with test_db() as db:
        _, zone_id, device_id = _create_hvac_target(db)
        schedule = HVACSchedule(
            tenant_id=1,
            zone_id=zone_id,
            name="Due setpoint",
            setpoint=21,
            scheduled_at=datetime.utcnow() - timedelta(minutes=1),
            operator_confirmed=True,
        )
        db.add(schedule)
        db.query(AutomationDevice).filter_by(id=device_id).one().status = "offline"
        db.commit()
        schedule_id = schedule.id

    monkeypatch.setattr(automation_scheduler, "SessionLocal", test_db)
    monkeypatch.setattr(automation_scheduler.asyncio, "sleep", lambda *_args: _noop())
    stop_event = asyncio.Event()

    async def stop_after_one_poll(awaitable, timeout):
        awaitable.close()
        stop_event.set()
        raise asyncio.TimeoutError

    async def run_once():
        monkeypatch.setattr(automation_scheduler.asyncio, "wait_for", stop_after_one_poll)
        await automation_scheduler._poll_loop(stop_event)

    async def _noop():
        return None

    asyncio.run(run_once())

    with test_db() as db:
        stored_schedule = db.query(HVACSchedule).filter_by(id=schedule_id).one()
        assert stored_schedule.enabled is False
        assert db.query(AutomationJob).filter_by(tenant_id=1).count() == 0
        audit = db.query(AuditLog).filter_by(
            event_type="hvac_schedule_command_blocked",
            entity_id=str(schedule_id),
        ).one()
        assert audit.outcome == "blocked"
        assert audit.details["block_category"] == "availability"


def test_scheduled_job_confirmation_block_is_audited_before_execution(test_db):
    with test_db() as db:
        tenant = Tenant(name="Scheduled job confirmation tenant")
        db.add(tenant)
        db.flush()
        device = AutomationDevice(
            tenant_id=tenant.id,
            name="Uncommissioned scheduled device",
            device_type="pump",
            capabilities={"operating_bounds": {}},
            status="online",
            last_seen=datetime.utcnow(),
        )
        db.add(device)
        db.flush()
        job = AutomationJob(
            tenant_id=tenant.id,
            device_id=device.id,
            name="Unconfirmed start",
            command="start",
            parameters={},
            operator_confirmed=False,
            status="pending",
        )
        db.add(job)
        db.commit()
        job_id = job.id

        asyncio.run(automation_scheduler._execute_job(db, job))

        stored_job = db.query(AutomationJob).filter_by(id=job_id).one()
        assert stored_job.status == "blocked"
        assert db.query(AutomationExecutionLog).filter_by(job_id=job_id).count() == 0
        audit = db.query(AuditLog).filter_by(
            event_type="automation_job_command_blocked",
            entity_id=str(job_id),
        ).one()
        assert audit.actor_email == "automation_scheduler"
        assert audit.outcome == "blocked"
        assert audit.details["command_id"]
        assert audit.details["decision"] == "blocked"
        assert audit.details["block_category"] == "confirmation"
        assert audit.details["confirmation_required"] is True
        assert audit.details["acknowledgment"]["status"] == "not_dispatched"
