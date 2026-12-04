from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

from backend.models.lab_automation import AutomationDevice, AutomationExecutionLog
from backend.models_db import AuditLog, Tenant
from backend.routers.equipment import CommandRequest, send_command


def _create_device(db, tenant_id, **overrides):
    values = {
        "tenant_id": tenant_id,
        "name": "Governed equipment",
        "device_type": "pump",
        "status": "online",
        "last_seen": datetime.utcnow(),
        "capabilities": {
            "operating_bounds": {"flow": {"min": 0, "max": 100}},
        },
    }
    values.update(overrides)
    device = AutomationDevice(**values)
    db.add(device)
    db.commit()
    db.refresh(device)
    return device


def test_equipment_command_requires_confirmation_and_records_simulation(test_db):
    db = test_db()
    try:
        tenant = Tenant(name="Equipment safety tenant")
        db.add(tenant)
        db.commit()
        device = _create_device(db, tenant.id)
        actor = {"id": None, "email": "operator@example.test", "tenant_id": tenant.id}

        with pytest.raises(HTTPException) as blocked:
            send_command(device.id, CommandRequest(command="start"), db, actor)

        assert blocked.value.status_code == 428
        denied = db.query(AuditLog).filter_by(
            event_type="equipment_command_blocked",
            entity_id=str(device.id),
        ).one()
        assert denied.outcome == "blocked"
        assert denied.details["block_category"] == "confirmation"

        result = send_command(
            device.id,
            CommandRequest(command="start", confirmed=True),
            db,
            actor,
        )

        assert result["status"] == "simulated"
        assert result["acknowledgment"] == "not_available"
        audit = db.query(AuditLog).filter_by(
            event_type="equipment_command_simulated",
            entity_id=str(device.id),
        ).one()
        assert audit.outcome == "simulation"
        assert audit.details["command_id"] == result["command_id"]
        assert audit.details["acknowledgment"]["status"] == "not_available"
        assert db.query(AutomationExecutionLog).filter_by(
            id=result["execution_id"],
            status="simulated",
        ).one()
        db.refresh(device)
        assert device.last_seen is not None
    finally:
        db.close()


def test_equipment_command_blocks_stale_or_out_of_bounds_requests(test_db):
    db = test_db()
    try:
        tenant = Tenant(name="Equipment stale tenant")
        db.add(tenant)
        db.commit()
        actor = {"id": None, "email": "operator@example.test", "tenant_id": tenant.id}
        stale_device = _create_device(
            db,
            tenant.id,
            last_seen=datetime.utcnow() - timedelta(minutes=6),
        )

        with pytest.raises(HTTPException) as stale:
            send_command(
                stale_device.id,
                CommandRequest(command="start", confirmed=True),
                db,
                actor,
            )
        assert stale.value.status_code == 409

        fresh_device = _create_device(db, tenant.id, name="Bounded equipment")
        with pytest.raises(HTTPException) as out_of_bounds:
            send_command(
                fresh_device.id,
                CommandRequest(
                    command="start",
                    parameters={"flow": 101},
                    confirmed=True,
                ),
                db,
                actor,
            )
        assert out_of_bounds.value.status_code == 422
        assert db.query(AutomationExecutionLog).filter_by(
            tenant_id=tenant.id,
        ).count() == 0
    finally:
        db.close()
