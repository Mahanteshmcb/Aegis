from datetime import datetime, timedelta, timezone

from backend.models_db import AuditLog, ScheduledRoboticTask
from backend.services import robot_worker


def _create_robot(client, headers, device_id, adapter_type="simulation"):
    return client.post(
        "/api/v1/digital-twin/devices",
        headers=headers,
        json={
            "device_id": device_id,
            "name": device_id,
            "kind": "robot",
            "device_type": "rover",
            "adapter_type": adapter_type,
            "control_mode": "automation",
            "state": {"activity": "stationary"},
        },
    )


def test_simulated_robot_task_lifecycle_and_physical_separation(
    client, test_db, monkeypatch
):
    monkeypatch.setattr("backend.routers.digital_twin.SessionLocal", test_db)
    headers = {"Authorization": "Bearer test-token"}
    created = _create_robot(client, headers, "phase9-sim-rover")
    assert created.status_code == 200, created.text
    robot = created.json()
    assert robot["adapter_type"] == "simulation"
    assert robot["simulation_enabled"] is True

    physical = _create_robot(client, headers, "phase9-physical-rover", "grpc")
    assert physical.status_code == 200, physical.text
    assert physical.json()["simulation_enabled"] is False

    enqueue = client.post(
        "/api/v1/robotics/schedule/enqueue",
        headers=headers,
        json={
            "task_id": "phase9-robot-complete",
            "operation_type": "INSPECT",
            "robot_id": "phase9-sim-rover",
            "timeout_seconds": 30,
            "confirmed": True,
        },
    )
    assert enqueue.status_code == 200, enqueue.text

    rejected = client.post(
        "/api/v1/robotics/schedule/enqueue",
        headers=headers,
        json={
            "task_id": "phase9-physical-task",
            "operation_type": "INSPECT",
            "robot_id": "phase9-physical-rover",
            "confirmed": True,
        },
    )
    assert rejected.status_code == 409

    with test_db() as db:
        task = db.query(ScheduledRoboticTask).filter_by(
            task_id="phase9-robot-complete"
        ).one()
        assigned, assigned_robot = robot_worker._transition_task(
            db, task.id, "pending", "assigned"
        )
        assert assigned.status == "assigned"
        assert assigned_robot.state["active_task_id"] == task.task_id

        running, running_robot = robot_worker._transition_task(
            db, task.id, "assigned", "in_progress"
        )
        assert running.status == "in_progress"
        assert running_robot.state["activity"] == "working"

        completed, completed_robot = robot_worker._transition_task(
            db, task.id, "in_progress", "completed"
        )
        assert completed.status == "completed"
        assert completed_robot.state["activity"] == "stationary"
        assert completed_robot.state["last_task"]["status"] == "completed"
        assert "active_task_id" not in completed_robot.state
        assert db.query(ScheduledRoboticTask).filter_by(
            task_id="phase9-physical-task"
        ).count() == 0

    queue = client.get("/api/v1/robotics/schedule/queue", headers=headers)
    assert queue.status_code == 200, queue.text
    completed_task = next(
        item for item in queue.json()["data"]["tasks"]
        if item["task_id"] == "phase9-robot-complete"
    )
    assert completed_task["status"] == "completed"

    visible_robot = client.get(
        f"/api/v1/digital-twin/devices/{robot['id']}",
        headers=headers,
    )
    assert visible_robot.status_code == 200, visible_robot.text
    assert visible_robot.json()["state"]["last_task"]["task_id"] == "phase9-robot-complete"
    scene_devices = client.get(
        "/api/v1/digital-twin/devices",
        headers=headers,
    )
    assert scene_devices.status_code == 200, scene_devices.text
    scene_robot = next(
        item
        for item in scene_devices.json()
        if item["device_id"] == "phase9-sim-rover"
    )
    assert scene_robot["state"]["last_task"]["status"] == "completed"
    assert scene_robot["adapter_type"] == "simulation"
    assert scene_robot["simulation_enabled"] is True

    cancel_request = client.post(
        "/api/v1/robotics/schedule/enqueue",
        headers=headers,
        json={
            "task_id": "phase9-robot-cancel",
            "operation_type": "INSPECT",
            "robot_id": "phase9-sim-rover",
            "confirmed": True,
        },
    )
    assert cancel_request.status_code == 200, cancel_request.text
    cancelled = client.delete(
        "/api/v1/robotics/schedule/cancel/phase9-robot-cancel",
        headers=headers,
    )
    assert cancelled.status_code == 200, cancelled.text
    with test_db() as db:
        assert db.query(ScheduledRoboticTask).filter_by(
            task_id="phase9-robot-cancel"
        ).count() == 0


def test_simulated_robot_task_timeout_is_persisted_and_audited(
    client, test_db, monkeypatch
):
    monkeypatch.setattr("backend.routers.digital_twin.SessionLocal", test_db)
    headers = {"Authorization": "Bearer test-token"}
    created = _create_robot(client, headers, "phase9-timeout-rover")
    assert created.status_code == 200, created.text

    enqueue = client.post(
        "/api/v1/robotics/schedule/enqueue",
        headers=headers,
        json={
            "task_id": "phase9-robot-timeout",
            "operation_type": "INSPECT",
            "robot_id": "phase9-timeout-rover",
            "timeout_seconds": 1,
            "confirmed": True,
        },
    )
    assert enqueue.status_code == 200, enqueue.text

    with test_db() as db:
        task = db.query(ScheduledRoboticTask).filter_by(
            task_id="phase9-robot-timeout"
        ).one()
        assigned, _ = robot_worker._transition_task(
            db, task.id, "pending", "assigned"
        )
        assert assigned.status == "assigned"
        assigned.assigned_time = (
            datetime.now(timezone.utc).replace(tzinfo=None)
            - timedelta(seconds=2)
        )
        db.commit()

        timed_out, stopped_robot = robot_worker._transition_task(
            db, task.id, "assigned", "in_progress"
        )
        assert timed_out.status == "timed_out"
        assert "1-second timeout" in timed_out.conflict_reason
        assert stopped_robot.state["activity"] == "stopped"
        assert stopped_robot.state["last_task"]["status"] == "timed_out"
        assert "active_task_id" not in stopped_robot.state

        audit = db.query(AuditLog).filter_by(
            event_type="robot_task_timed_out",
            entity_id="phase9-robot-timeout",
        ).one()
        assert audit.outcome == "timeout"
        assert audit.details["decision"] == "timed_out"
        assert audit.details["block_category"] == "timeout"

    queue = client.get("/api/v1/robotics/schedule/queue", headers=headers)
    assert queue.status_code == 200, queue.text
    timed_out_task = next(
        item for item in queue.json()["data"]["tasks"]
        if item["task_id"] == "phase9-robot-timeout"
    )
    assert timed_out_task["status"] == "timed_out"
    assert "timeout" in timed_out_task["conflict_reason"]

    visible_robot = client.get(
        f"/api/v1/digital-twin/devices/{created.json()['id']}",
        headers=headers,
    )
    assert visible_robot.status_code == 200, visible_robot.text
    assert visible_robot.json()["state"]["activity"] == "stopped"
    assert visible_robot.json()["state"]["last_task"]["status"] == "timed_out"
