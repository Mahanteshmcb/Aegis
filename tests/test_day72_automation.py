import pytest
from fastapi import HTTPException

from backend import models_db
from backend.models.digital_twin import DigitalTwinDevice
from backend.models.safety import EmergencyStop
from backend.models_db import AuditLog
from backend.routers.robotics import _ensure_robot_command_safety
from backend.services import automation, robot_worker
from backend.services.digital_twin import tick_once


@pytest.mark.asyncio
async def test_process_sensor_reading_creates_alert(monkeypatch):
    calls = {}

    class DummyAlert:
        def __init__(self, id):
            self.id = id

    def dummy_create_system_alert(db, alert_payload):
        calls["created"] = True
        return DummyAlert(1)

    def dummy_get_sensor(db, sensor_id):
        class Sensor:
            id = sensor_id
            tenant_id = 1
            type = "soil_moisture"
        return Sensor()

    def dummy_get_tenant(db, tenant_id):
        class Tenant:
            settings = {}
        return Tenant()

    monkeypatch.setattr("backend.crud.create_system_alert", dummy_create_system_alert)
    monkeypatch.setattr("backend.crud.get_sensor", dummy_get_sensor)
    monkeypatch.setattr("backend.crud.get_tenant", dummy_get_tenant)

    await automation.process_sensor_reading({
        "sensor_id": 123,
        "value": 10.5,
        "type": "soil_moisture",
    })

    assert calls.get("created") is True


def test_robot_task_updates_persisted_tenant_robot(test_db):
    session = test_db()
    try:
        robot = DigitalTwinDevice(
            tenant_id=1,
            device_id="rover-main",
            name="Estate rover",
            kind="robot",
            device_type="rover",
            commissioned=True,
            state={"activity": "stationary"},
        )
        task = models_db.ScheduledRoboticTask(
            tenant_id=1,
            task_id="inspect-north-zone",
            operation_type="inspect",
            requested_robot_id="rover-main",
            status="pending",
        )
        session.add_all([robot, task])
        session.commit()
        task_id = task.id

        assigned, assigned_robot = robot_worker._transition_task(session, task_id, "pending", "assigned")
        assert assigned.status == "assigned"
        assert assigned.assigned_robot_id == "rover-main"
        assert assigned_robot.state["active_task_id"] == "inspect-north-zone"

        running, running_robot = robot_worker._transition_task(session, task_id, "assigned", "in_progress")
        assert running.status == "in_progress"
        assert running_robot.state["activity"] == "working"

        completed, completed_robot = robot_worker._transition_task(session, task_id, "in_progress", "completed")
        assert completed.status == "completed"
        assert completed_robot.state["activity"] == "stationary"
        assert "active_task_id" not in completed_robot.state
        assert completed_robot.state["last_task"]["task_id"] == "inspect-north-zone"
    finally:
        session.close()


def test_robot_task_does_not_fall_back_to_another_tenant(test_db):
    session = test_db()
    try:
        session.add(DigitalTwinDevice(
            tenant_id=2,
            device_id="other-tenant-rover",
            name="Other tenant rover",
            kind="robot",
            device_type="rover",
        ))
        task = models_db.ScheduledRoboticTask(
            tenant_id=1,
            task_id="isolated-task",
            operation_type="inspect",
            status="pending",
        )
        session.add(task)
        session.commit()

        result = robot_worker._transition_task(session, task.id, "pending", "assigned")

        assert result[0].status == "conflicted"
        assert result[0].assigned_robot_id is None
        assert "No available tenant-owned" in result[0].conflict_reason
    finally:
        session.close()


def test_robot_stop_prevents_task_from_reporting_success(test_db):
    session = test_db()
    try:
        robot = DigitalTwinDevice(
            tenant_id=1,
            device_id="stoppable-rover",
            name="Stoppable rover",
            kind="robot",
            device_type="rover",
            commissioned=True,
            state={"activity": "stationary"},
        )
        task = models_db.ScheduledRoboticTask(
            tenant_id=1,
            task_id="stop-during-task",
            operation_type="inspect",
            requested_robot_id="stoppable-rover",
            status="pending",
        )
        session.add_all([robot, task])
        session.commit()

        assigned, assigned_robot = robot_worker._transition_task(session, task.id, "pending", "assigned")
        assigned_robot.state = {"command": "stop", "activity": "stopped"}
        session.commit()

        conflicted, updated_robot = robot_worker._transition_task(
            session,
            task.id,
            "assigned",
            "in_progress",
        )

        assert conflicted.status == "conflicted"
        assert "no longer owns" in conflicted.conflict_reason
        assert updated_robot is None
    finally:
        session.close()


def test_robot_task_assignment_rejects_interlocked_robot(test_db):
    session = test_db()
    try:
        robot = DigitalTwinDevice(
            tenant_id=1,
            device_id="locked-rover",
            name="Locked rover",
            kind="robot",
            device_type="rover",
            interlocked=True,
            interlock_reason="Maintenance lock",
        )
        task = models_db.ScheduledRoboticTask(
            tenant_id=1,
            task_id="locked-task",
            operation_type="inspect",
            requested_robot_id="locked-rover",
            status="pending",
        )
        session.add_all([robot, task])
        session.commit()

        conflicted, updated_robot = robot_worker._transition_task(
            session, task.id, "pending", "assigned"
        )

        assert conflicted.status == "conflicted"
        assert "Maintenance lock" in conflicted.conflict_reason
        assert updated_robot is None
        assert "active_task_id" not in robot.state
    finally:
        session.close()


def test_robot_worker_requires_policy_confirmation_and_audits_block(test_db):
    session = test_db()
    try:
        robot = DigitalTwinDevice(
            tenant_id=1,
            device_id="confirmation-rover",
            name="Confirmation rover",
            kind="robot",
            device_type="rover",
            automation_policy={"require_operator_confirmation": True},
        )
        task = models_db.ScheduledRoboticTask(
            tenant_id=1,
            task_id="unconfirmed-rover-task",
            operation_type="inspect",
            requested_robot_id="confirmation-rover",
            status="pending",
        )
        session.add_all([robot, task])
        session.commit()

        conflicted, assigned_robot = robot_worker._transition_task(
            session, task.id, "pending", "assigned"
        )

        assert conflicted.status == "conflicted"
        assert "confirmation" in conflicted.conflict_reason.lower()
        assert assigned_robot is None
        audit = session.query(AuditLog).filter_by(
            event_type="robot_task_assignment_blocked",
            entity_id=task.task_id,
        ).one()
        assert audit.outcome == "blocked"
        assert audit.actor_email == "robot_task_worker"
        assert audit.details["command_id"] == task.task_id
        assert audit.details["block_category"] == "confirmation"
    finally:
        session.close()


def test_robot_worker_rejects_unsupported_operation(test_db):
    session = test_db()
    try:
        robot = DigitalTwinDevice(
            tenant_id=1,
            device_id="operation-rover",
            name="Operation rover",
            kind="robot",
            device_type="rover",
        )
        task = models_db.ScheduledRoboticTask(
            tenant_id=1,
            task_id="unsupported-rover-task",
            operation_type="patrol",
            requested_robot_id="operation-rover",
            status="pending",
        )
        session.add_all([robot, task])
        session.commit()

        conflicted, assigned_robot = robot_worker._transition_task(
            session, task.id, "pending", "assigned"
        )

        assert conflicted.status == "conflicted"
        assert "Unsupported robot operation" in conflicted.conflict_reason
        assert assigned_robot is None
        assert session.query(AuditLog).filter_by(
            event_type="robot_task_assignment_blocked",
            entity_id=task.task_id,
        ).one().outcome == "blocked"
    finally:
        session.close()


def test_robot_task_stops_when_tenant_emergency_stop_activates(test_db):
    session = test_db()
    try:
        tenant = models_db.Tenant(name="Robot E-stop test tenant")
        session.add(tenant)
        session.commit()
        robot = DigitalTwinDevice(
            tenant_id=tenant.id,
            device_id="estop-rover",
            name="E-stop rover",
            kind="robot",
            device_type="rover",
            commissioned=True,
            state={"activity": "stationary"},
        )
        task = models_db.ScheduledRoboticTask(
            tenant_id=tenant.id,
            task_id="estop-task",
            operation_type="inspect",
            requested_robot_id="estop-rover",
            status="pending",
        )
        session.add_all([robot, task])
        session.commit()

        assigned, _ = robot_worker._transition_task(session, task.id, "pending", "assigned")
        assert assigned.status == "assigned"
        session.add(EmergencyStop(tenant_id=tenant.id, active=True, reason="Test stop"))
        session.commit()

        conflicted, stopped_robot = robot_worker._transition_task(
            session, task.id, "assigned", "in_progress"
        )

        assert conflicted.status == "conflicted"
        assert "Emergency Stop active" in conflicted.conflict_reason
        assert stopped_robot.state["activity"] == "stopped"
        assert "active_task_id" not in stopped_robot.state
    finally:
        session.close()


def test_simulation_interlock_blocks_automation_and_stops_actuator(test_db):
    session = test_db()
    try:
        sensor = DigitalTwinDevice(
            tenant_id=1,
            device_id="automation-source",
            name="Automation source",
            kind="sensor",
            device_type="soil_moisture",
            state={"value": 20.0},
        )
        actuator = DigitalTwinDevice(
            tenant_id=1,
            device_id="interlocked-pump",
            name="Interlocked pump",
            kind="actuator",
            device_type="pump",
            interlocked=True,
            interlock_reason="Pump maintenance",
            automation_policy={
                "source_device_id": "automation-source",
                "threshold": 50,
                "direction": "below",
                "on_command": "on",
                "off_command": "off",
            },
            state={"command": "on", "output": "active"},
        )
        session.add_all([sensor, actuator])
        session.commit()

        snapshots = tick_once(session, tenant_id=1)

        pump = next(item for item in snapshots if item["device_id"] == "interlocked-pump")
        assert pump["state"]["output"] == "idle"
        assert pump["state"]["command"] == "stop"
        assert "Pump maintenance" in pump["state"]["command_blocked_reason"]
        assert pump["state"]["automation"]["matched"] is False
    finally:
        session.close()


def test_robotics_connector_guard_uses_tenant_device_interlock(test_db):
    session = test_db()
    try:
        tenant = models_db.Tenant(name="Robot connector safety tenant")
        session.add(tenant)
        session.commit()
        session.add(DigitalTwinDevice(
            tenant_id=tenant.id,
            device_id="connector-rover",
            name="Connector rover",
            kind="robot",
            device_type="rover",
            interlocked=True,
            interlock_reason="Wheel service",
        ))
        session.commit()

        with pytest.raises(HTTPException) as error:
            _ensure_robot_command_safety(
                session,
                tenant.id,
                robot_id="connector-rover",
                allowed_control_modes={"manual"},
            )

        assert error.value.status_code == 423
        assert "Wheel service" in error.value.detail
    finally:
        session.close()
