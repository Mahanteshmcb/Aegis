from uuid import uuid4

from backend.models_db import AuditLog


def test_local_iot_commands_require_fresh_bounded_simulation_and_rate_limit(
    client, test_db
):
    headers = {"Authorization": "Bearer test-token"}
    device_id = f"local-safe-{uuid4().hex}"
    registered = client.post(
        "/api/v1/local-iot/devices",
        headers=headers,
        json={
            "device_id": device_id,
            "name": "Local pump simulator",
            "kind": "actuator",
            "device_type": "pump",
            "metadata": {
                "automation_policy": {
                    "operating_bounds": {"flow": {"min": 0, "max": 50}},
                    "require_operator_confirmation": True,
                }
            },
        },
    )
    assert registered.status_code == 200, registered.text

    command = {
        "device_id": device_id,
        "command": "start",
        "parameters": {"flow": 25},
    }
    stale = client.post(
        "/api/v1/local-iot/commands/execute",
        headers=headers,
        json={**command, "confirmed": True},
    )
    assert stale.status_code == 409

    telemetry = client.post(
        "/api/v1/local-iot/telemetry",
        headers=headers,
        json={"device_id": device_id, "value": 20, "unit": "percent"},
    )
    assert telemetry.status_code == 200, telemetry.text

    unconfirmed = client.post(
        "/api/v1/local-iot/commands/execute",
        headers=headers,
        json=command,
    )
    assert unconfirmed.status_code == 428

    out_of_bounds = client.post(
        "/api/v1/local-iot/commands/execute",
        headers=headers,
        json={**command, "parameters": {"flow": 51}, "confirmed": True},
    )
    assert out_of_bounds.status_code == 422

    executed = client.post(
        "/api/v1/local-iot/commands/execute",
        headers=headers,
        json={**command, "confirmed": True},
    )
    assert executed.status_code == 200, executed.text
    assert executed.json()["execution_source"] == "simulation"
    command_id = executed.json()["command_id"]
    assert command_id

    rate_limited = client.post(
        "/api/v1/local-iot/commands/execute",
        headers=headers,
        json={**command, "confirmed": True},
    )
    assert rate_limited.status_code == 429

    with test_db() as db:
        decisions = db.query(AuditLog).filter_by(
            event_type="local_iot_command_blocked",
            entity_id=device_id,
        ).all()
        assert {entry.outcome for entry in decisions} == {"blocked"}
        assert all(entry.details.get("command_id") for entry in decisions)
        executed_audit = db.query(AuditLog).filter_by(
            event_type="local_iot_command_executed",
            entity_id=device_id,
        ).one()
        assert executed_audit.details["command_id"] == command_id
        assert executed_audit.details["acknowledgment"]["status"] == "simulation_only"
