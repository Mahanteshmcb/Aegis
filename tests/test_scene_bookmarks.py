import pytest
from fastapi import HTTPException

from backend.routers import scene


def test_scene_bookmarks_are_persisted_and_scoped_to_user_and_tenant(db):
    owner = {"id": 11, "tenant_id": 1}
    other_user = {"id": 12, "tenant_id": 1}
    other_tenant = {"id": 11, "tenant_id": 2}
    payload = scene.SceneBookmarkIn(
        name="  Night inspection  ",
        view_state={
            "camera_preset": "isometric",
            "zoom_level": 1.4,
            "interaction_mode": "orbit",
            "label_density": "all",
            "layers": {"zones": True, "labels": True, "sensors": False, "source": True},
            "filters": {"status": "online", "zoneId": "4"},
        },
    )

    created = scene.create_bookmark(payload, db, owner)
    assert created.name == "Night inspection"
    assert created.view_state.camera_preset == "isometric"
    assert created.view_state.layers["sensors"] is False
    assert created.view_state.layers["source"] is True

    listed = scene.list_bookmarks(db, owner)
    assert [bookmark.id for bookmark in listed] == [created.id]
    assert scene.list_bookmarks(db, other_user) == []
    assert scene.list_bookmarks(db, other_tenant) == []

    updated = scene.update_bookmark(
        created.id,
        scene.SceneBookmarkIn(
            name="Day shift",
            view_state={"camera_preset": "top", "zoom_level": 0.8},
        ),
        db,
        owner,
    )
    assert updated.name == "Day shift"
    assert updated.view_state.camera_preset == "top"
    assert updated.view_state.zoom_level == 0.8

    with pytest.raises(HTTPException) as error:
        scene.update_bookmark(created.id, payload, db, other_user)
    assert error.value.status_code == 404

    with pytest.raises(HTTPException) as error:
        scene.delete_bookmark(created.id, db, other_tenant)
    assert error.value.status_code == 404

    assert scene.delete_bookmark(created.id, db, owner) == {"deleted": True, "id": created.id}
    assert scene.list_bookmarks(db, owner) == []


def test_scene_bookmark_names_are_unique_per_owner(db):
    owner = {"id": 21, "tenant_id": 1}
    payload = scene.SceneBookmarkIn(name="Default", view_state={})
    scene.create_bookmark(payload, db, owner)

    with pytest.raises(HTTPException) as error:
        scene.create_bookmark(payload, db, owner)
    assert error.value.status_code == 409


def test_scene_bookmark_http_endpoints(client):
    headers = {"Authorization": "Bearer test-token"}
    response = client.post(
        "/api/v1/scene/bookmarks",
        headers=headers,
        json={
            "name": "Night shift",
            "view_state": {
                "camera_preset": "asset-inspector",
                "camera_orbit": {"azimuth": 0.2617993877991494, "elevation": 0.2617993877991494},
                "zoom_level": 1.2,
                "layers": {"zones": True, "trails": True, "coverage": False, "routes": True},
                "filters": {"status": "online"},
            },
        },
    )
    assert response.status_code == 201, response.text
    bookmark = response.json()
    assert bookmark["view_state"]["camera_preset"] == "asset-inspector"
    assert bookmark["view_state"]["camera_orbit"] == {
        "azimuth": 0.2617993877991494,
        "elevation": 0.2617993877991494,
    }
    assert bookmark["view_state"]["layers"]["routes"] is True

    listed = client.get("/api/v1/scene/bookmarks", headers=headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [bookmark["id"]]

    updated = client.put(
        f"/api/v1/scene/bookmarks/{bookmark['id']}",
        headers=headers,
        json={"name": "Day shift", "view_state": {"camera_preset": "top"}},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Day shift"
    assert updated.json()["view_state"]["camera_preset"] == "top"

    deleted = client.delete(f"/api/v1/scene/bookmarks/{bookmark['id']}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "id": bookmark["id"]}

    missing = client.get("/api/v1/scene/bookmarks", headers=headers)
    assert missing.status_code == 200
    assert missing.json() == []


def test_scene_templates_support_tenant_owned_device_and_zone_crud(client):
    headers = {"Authorization": "Bearer test-token"}
    device_payload = {
        "template_type": "device",
        "name": "Outdoor camera",
        "category": "Security",
        "config": {
            "kind": "sensor",
            "device_type": "camera",
            "adapter_type": "simulation",
            "scene_model": "polyhaven-security-camera-01",
        },
    }
    created = client.post("/api/v1/scene/templates", headers=headers, json=device_payload)
    assert created.status_code == 201, created.text
    device_template = created.json()
    assert device_template["category"] == "Security"
    assert device_template["config"]["device_type"] == "camera"

    zone_payload = {
        "template_type": "zone",
        "name": "Climate-controlled room",
        "category": "Building",
        "config": {
            "width": 12,
            "height": 3,
            "depth": 8,
            "spatial_status": "inferred",
            "coordinate_system": "estate-local-y-up",
        },
    }
    zone_created = client.post("/api/v1/scene/templates", headers=headers, json=zone_payload)
    assert zone_created.status_code == 201, zone_created.text

    listed = client.get("/api/v1/scene/templates?template_type=device", headers=headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [device_template["id"]]

    updated = client.put(
        f"/api/v1/scene/templates/{device_template['id']}",
        headers=headers,
        json={**device_payload, "name": "Perimeter camera", "category": "Monitoring"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Perimeter camera"
    assert updated.json()["category"] == "Monitoring"

    deleted = client.delete(
        f"/api/v1/scene/templates/{device_template['id']}",
        headers=headers,
    )
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "id": device_template["id"]}

    remaining = client.get("/api/v1/scene/templates", headers=headers)
    assert [item["id"] for item in remaining.json()] == [zone_created.json()["id"]]


def test_scene_templates_are_tenant_scoped_and_permission_checked(db):
    owner = {"id": 31, "tenant_id": 1, "permissions": ["devices.manage"]}
    other_tenant = {"id": 31, "tenant_id": 2, "permissions": ["devices.manage"]}
    payload = scene.SceneTemplateIn(
        template_type="device",
        name="Camera",
        category="Security",
        config={"kind": "sensor", "device_type": "camera"},
    )
    created = scene.create_template(payload, db, owner)

    assert [item.id for item in scene.list_templates("device", db, owner)] == [created.id]
    assert scene.list_templates("device", db, other_tenant) == []

    zone_payload = scene.SceneTemplateIn(
        template_type="zone",
        name="Room",
        category="Building",
        config={},
    )
    with pytest.raises(HTTPException) as error:
        scene.create_template(zone_payload, db, owner)
    assert error.value.status_code == 403


@pytest.mark.parametrize(
    "payload",
    [
        {"template_type": "device", "name": "Invalid", "category": "Security", "config": {"kind": "camera"}},
        {"template_type": "device", "name": "Invalid", "category": "Security", "config": {"kind": "sensor", "unexpected": True}},
        {"template_type": "zone", "name": "Invalid", "category": "Building", "config": {"width": float("inf")}},
    ],
)
def test_scene_templates_reject_invalid_configs(payload):
    with pytest.raises(ValueError):
        scene.SceneTemplateIn(**payload)


@pytest.mark.parametrize(
    "view_state",
    [
        {"camera_preset": "tracking"},
        {"zoom_level": 4},
        {"layers": {"secret": True}},
        {"filters": {"query": "anything"}},
        {"camera_orbit": {"azimuth": 0.5}},
        {"camera_orbit": {"azimuth": float("nan"), "elevation": 0}},
    ],
)
def test_scene_bookmark_rejects_unsupported_view_state(view_state):
    with pytest.raises(ValueError):
        scene.SceneBookmarkIn(name="Invalid", view_state=view_state)
