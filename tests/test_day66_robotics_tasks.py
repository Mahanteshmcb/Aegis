import pytest
from fastapi.testclient import TestClient
from backend import crud
from backend.dependencies import get_current_user
from backend.models.digital_twin import DigitalTwinDevice
from backend.models_db import ScheduledRoboticTask, Tenant


def test_enqueue_list_assign_and_cancel(client: TestClient):
    headers = {"Authorization": "Bearer test-token"}

    # Enqueue a pending task
    payload = {
        "task_id": "task-66-1",
        "operation_type": "INSPECT",
        "robot_id": None,
        "zone_id": None,
        "priority": 5,
        "task_detail": {},
        "timeout_seconds": 60,
        "metadata": {},
        "confirmed": True,
    }

    res = client.post('/api/v1/robotics/schedule/enqueue', json=payload, headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data['status'] == 'success'
    assert data['data']['task_id'] == 'task-66-1'

    # Verify queue contains the task
    res = client.get('/api/v1/robotics/schedule/queue', headers=headers)
    assert res.status_code == 200
    q = res.json()
    tasks = q['data']['tasks']
    assert any(t['task_id'] == 'task-66-1' for t in tasks)

    # Assign pending tasks (should process without error)
    res = client.post('/api/v1/robotics/schedule/assign', headers=headers)
    assert res.status_code == 200
    assigned = res.json()
    assert assigned['status'] == 'success'

    # Enqueue another task and cancel it while pending
    payload['task_id'] = 'task-66-2'
    res = client.post('/api/v1/robotics/schedule/enqueue', json=payload, headers=headers)
    assert res.status_code == 200

    # Cancel pending task
    res = client.delete('/api/v1/robotics/schedule/cancel/task-66-2', headers=headers)
    assert res.status_code == 200
    cancelled = res.json()
    assert cancelled['status'] == 'success'
    assert cancelled['data']['task_id'] == 'task-66-2'


def test_legacy_task_api_enforces_control_permission_and_scheduler_owned_status(
    client: TestClient,
):
    headers = {"Authorization": "Bearer test-token"}
    client.app.dependency_overrides[get_current_user] = lambda: {
        "id": 2,
        "email": "viewer@example.test",
        "tenant_id": 1,
        "role": "viewer",
    }
    unauthorized = client.post(
        "/api/v1/tasks",
        headers=headers,
        json={"name": "Viewer task", "operation_type": "INSPECT"},
    )
    assert unauthorized.status_code == 403

    client.app.dependency_overrides[get_current_user] = lambda: {
        "id": 1,
        "email": "admin@aegis.com",
        "tenant_id": 1,
        "role": "admin",
    }
    response = client.post(
        "/api/v1/tasks",
        headers=headers,
        json={
            "name": "Legacy inspect",
            "robot_id": None,
            "operation_type": "INSPECT",
            "status": "pending",
        },
    )
    assert response.status_code == 200, response.text
    task_id = response.json()["id"]

    updated = client.put(
        f"/api/v1/tasks/{task_id}",
        headers=headers,
        json={
            "name": "Force completed",
            "operation_type": "INSPECT",
            "status": "completed",
        },
    )
    assert updated.status_code == 422

    created_completed = client.post(
        "/api/v1/tasks",
        headers=headers,
        json={
            "name": "Forged completion",
            "operation_type": "INSPECT",
            "status": "completed",
        },
    )
    assert created_completed.status_code == 422


def test_legacy_task_api_requires_confirmation_for_policy_gated_robot(
    client: TestClient,
    test_db,
):
    with test_db() as db:
        tenant = Tenant(name="Legacy robot confirmation tenant")
        db.add(tenant)
        db.commit()
        robot = DigitalTwinDevice(
            tenant_id=tenant.id,
            device_id="legacy-confirmation-rover",
            name="Legacy confirmation rover",
            kind="robot",
            device_type="rover",
            status="online",
            control_mode="automation",
            automation_policy={"require_operator_confirmation": True},
        )
        db.add(robot)
        db.commit()

    headers = {"Authorization": "Bearer test-token"}
    request_payload = {
        "name": "Policy-gated inspection",
        "robot_id": "legacy-confirmation-rover",
        "operation_type": "INSPECT",
    }
    blocked = client.post("/api/v1/tasks", headers=headers, json=request_payload)
    assert blocked.status_code == 428

    approved = client.post(
        "/api/v1/tasks",
        headers=headers,
        json={**request_payload, "confirmed": True},
    )
    assert approved.status_code == 200, approved.text
    with test_db() as db:
        task = db.query(ScheduledRoboticTask).filter_by(
            task_id=approved.json()["id"],
        ).one()
        assert task.operator_confirmed is True
