from contextlib import nullcontext

import pytest
from fastapi import HTTPException

from backend.models.digital_twin import DigitalTwinDevice
from backend.models_db import AuditLog
from backend.routers import digital_twin


class User:
    def __init__(self, tenant_id, role):
        self.tenant_id = tenant_id
        self.role = role


def test_day82_operator_control_updates_device_state(db, monkeypatch):
    device = DigitalTwinDevice(
        tenant_id=1,
        device_id="control-pump-1",
        name="Control pump",
        kind="actuator",
        device_type="pump",
        control_mode="manual",
        automation_policy={"operating_bounds": {"flow": {"min": 0, "max": 100}}},
    )
    db.add(device)
    db.commit()
    monkeypatch.setattr(digital_twin, "SessionLocal", lambda: nullcontext(db))

    result = digital_twin.control_device(
        device.id,
        digital_twin.DeviceControl(
            command="start", parameters={"flow": 24}, confirmed=True
        ),
        User(tenant_id=1, role="operator"),
    )

    assert result["state"]["command"] == "start"
    assert result["state"]["flow"] == 24
    assert result["state"]["last_command_delivery"]["accepted"] is True
    assert result["status"] == "online"

    with pytest.raises(HTTPException) as bounds_error:
        digital_twin.control_device(
            device.id,
            digital_twin.DeviceControl(
                command="start", parameters={"flow": 101}, confirmed=True
            ),
            User(tenant_id=1, role="operator"),
        )
    assert bounds_error.value.status_code == 409
    assert "configured maximum" in bounds_error.value.detail
    blocked_audit = db.query(AuditLog).filter_by(
        tenant_id=1,
        event_type="device_command_blocked",
        entity_id=device.device_id,
    ).one()
    assert blocked_audit.outcome == "blocked"
    assert blocked_audit.details["block_category"] == "bounds"
    assert blocked_audit.details["decision"] == "blocked"
    assert blocked_audit.details["acknowledgment"]["status"] == "not_dispatched"
    assert blocked_audit.details["command_id"]


def test_day82_control_rejects_unsupported_command_and_role(db, monkeypatch):
    device = DigitalTwinDevice(
        tenant_id=1,
        device_id="control-pump-2",
        name="Protected pump",
        kind="actuator",
        device_type="pump",
    )
    db.add(device)
    db.commit()
    monkeypatch.setattr(digital_twin, "SessionLocal", lambda: nullcontext(db))

    with pytest.raises(HTTPException) as command_error:
        digital_twin.control_device(
            device.id,
            digital_twin.DeviceControl(command="format_disk"),
            User(tenant_id=1, role="operator"),
        )
    assert command_error.value.status_code == 422

    with pytest.raises(HTTPException) as role_error:
        digital_twin.control_device(
            device.id,
            digital_twin.DeviceControl(command="stop"),
            User(tenant_id=1, role="auditor"),
        )
    assert role_error.value.status_code == 403


def test_non_simulated_commands_require_operator_confirmation(db, monkeypatch):
    device = DigitalTwinDevice(
        tenant_id=1,
        device_id="physical-gateway-device",
        name="Gateway pump",
        kind="actuator",
        device_type="pump",
        adapter_type="arduino_gateway",
        control_mode="manual",
    )
    db.add(device)
    db.commit()
    monkeypatch.setattr(digital_twin, "SessionLocal", lambda: nullcontext(db))

    with pytest.raises(HTTPException) as confirmation_error:
        digital_twin.control_device(
            device.id,
            digital_twin.DeviceControl(command="start"),
            User(tenant_id=1, role="operator"),
        )

    assert confirmation_error.value.status_code == 428
    assert "confirmation is required" in confirmation_error.value.detail
    blocked_audit = db.query(AuditLog).filter_by(
        tenant_id=1,
        event_type="device_command_blocked",
        entity_id=device.device_id,
    ).one()
    assert blocked_audit.details["block_category"] == "confirmation"
