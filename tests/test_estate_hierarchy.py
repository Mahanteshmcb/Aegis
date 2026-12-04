import json
import struct
from copy import deepcopy
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

from backend.models.estate_hierarchy import Estate, EstateNode
from backend.models.digital_twin import DigitalTwinDevice
from backend.models_scene import SceneEntity
from backend.models_db import AuditLog
from backend.dependencies import get_current_user
from backend.main import app
from backend.routers import estate_hierarchy as estate_hierarchy_router
from backend.routers.estate_hierarchy import _validate_scene_model


def test_estate_hierarchy_parent_chain(db):
    estate = Estate(tenant_id=1, name="Innovation Estate")
    db.add(estate)
    db.commit()
    db.refresh(estate)

    zone = EstateNode(estate_id=estate.id, node_type="zone", name="Agricultural Biosphere")
    db.add(zone)
    db.commit()
    db.refresh(zone)

    building = EstateNode(
        estate_id=estate.id,
        parent_id=zone.id,
        node_type="building",
        name="R&D Laboratory",
    )
    db.add(building)
    db.commit()

    assert building.parent_id == zone.id
    assert db.query(EstateNode).filter_by(estate_id=estate.id).count() == 2


def test_estate_hierarchy_accepts_tenant_custom_types_and_arbitrary_depth(client):
    headers = {"Authorization": "Bearer test-token"}
    created = client.post("/api/v1/estate-layout", headers=headers, json={"name": "Flexible Estate"})
    assert created.status_code == 200, created.text
    estate_id = created.json()["id"]

    property_node = client.post(
        f"/api/v1/estate-layout/{estate_id}/nodes",
        headers=headers,
        json={"node_type": "property", "name": "Main Property", "position": {"x": 0, "y": 0, "z": 0}, "dimensions": {"x": 100, "y": 1, "z": 100}},
    )
    assert property_node.status_code == 200, property_node.text

    greenhouse = client.post(
        f"/api/v1/estate-layout/{estate_id}/nodes",
        headers=headers,
        json={"node_type": "greenhouse", "name": "North Greenhouse", "parent_id": property_node.json()["id"], "position": {"x": 10, "y": 0, "z": 10}, "dimensions": {"x": 20, "y": 4, "z": 30}},
    )
    assert greenhouse.status_code == 200, greenhouse.text

    bench = client.post(
        f"/api/v1/estate-layout/{estate_id}/nodes",
        headers=headers,
        json={"node_type": "growing-bench", "name": "Bench A", "parent_id": greenhouse.json()["id"], "position": {"x": 11, "y": 1, "z": 11}, "dimensions": {"x": 4, "y": 1, "z": 8}},
    )
    assert bench.status_code == 200, bench.text

    recategorized = client.put(
        f"/api/v1/estate-layout/nodes/{bench.json()['id']}",
        headers=headers,
        json={"node_type": "sensor-mount", "parent_id": greenhouse.json()["id"]},
    )
    assert recategorized.status_code == 200, recategorized.text
    assert recategorized.json()["node_type"] == "sensor-mount"

    cyclic = client.put(
        f"/api/v1/estate-layout/nodes/{greenhouse.json()['id']}",
        headers=headers,
        json={"parent_id": bench.json()["id"]},
    )
    assert cyclic.status_code == 400


def test_scene_document_export_import_and_validation(client):
    headers = {"Authorization": "Bearer test-token"}
    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Scene Document Estate", "layout": {"width_m": 80, "depth_m": 60, "origin": "southwest"}},
    )
    assert estate.status_code == 200, estate.text
    estate_id = estate.json()["id"]

    zone = client.post(
        f"/api/v1/estate-layout/{estate_id}/nodes",
        headers=headers,
        json={"node_type": "zone", "name": "North Yard", "position": {"x": 5, "y": 0, "z": 6}, "dimensions": {"x": 30, "y": 1, "z": 20}},
    )
    assert zone.status_code == 200, zone.text

    exported = client.get(f"/api/v1/estate-layout/{estate_id}/scene-document", headers=headers)
    assert exported.status_code == 200, exported.text
    document = exported.json()
    assert document["schema_version"] == "1.0"
    assert document["estate_id"] == estate_id
    assert document["coordinate_reference"]["units"] == "m"
    assert document["instances"][0]["id"] == f"estate-node-{zone.json()['id']}"

    target = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Scene Import Target"},
    )
    assert target.status_code == 200, target.text
    target_id = target.json()["id"]

    foreign_import = dict(document)
    foreign_import["estate_id"] = target_id
    imported = client.post(
        f"/api/v1/estate-layout/{estate_id}/scene-document/import",
        headers=headers,
        json=foreign_import,
    )
    assert imported.status_code == 422

    target_document = dict(document)
    target_document["estate_id"] = target_id
    target_document["instances"] = [dict(instance, id=instance["id"]) for instance in document["instances"]]
    imported = client.post(
        f"/api/v1/estate-layout/{target_id}/scene-document/import",
        headers=headers,
        json=target_document,
    )
    assert imported.status_code == 200, imported.text
    assert any(node["name"] == "North Yard" for node in imported.json()["nodes"])

    unsupported = dict(target_document)
    unsupported["schema_version"] = "2.0"
    rejected = client.post(
        f"/api/v1/estate-layout/{target_id}/scene-document/import",
        headers=headers,
        json=unsupported,
    )
    assert rejected.status_code == 422


def test_estate_custom_categories_are_tenant_scoped_and_validated(client):
    headers = {"Authorization": "Bearer test-token"}
    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Category Estate"},
    )
    assert estate.status_code == 200, estate.text
    estate_id = estate.json()["id"]

    updated = client.put(
        f"/api/v1/estate-layout/{estate_id}/categories",
        headers=headers,
        json={"categories": [{
            "id": "Growing Infrastructure",
            "name": "Growing Infrastructure",
            "node_types": ["greenhouse", "growing-bench"],
            "metadata": {"source": "tenant-design", "version": "1.0"},
        }]},
    )
    assert updated.status_code == 422

    updated = client.put(
        f"/api/v1/estate-layout/{estate_id}/categories",
        headers=headers,
        json={"categories": [{
            "id": "growing_infrastructure",
            "name": "Growing Infrastructure",
            "node_types": ["greenhouse", "growing-bench", "greenhouse"],
            "metadata": {"source": "tenant-design", "version": "1.0"},
        }]},
    )
    assert updated.status_code == 200, updated.text
    category = updated.json()["categories"][0]
    assert category["id"] == "growing_infrastructure"
    assert category["node_types"] == ["greenhouse", "growing-bench"]

    listed = client.get(f"/api/v1/estate-layout/{estate_id}/categories", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["categories"] == [category]

    duplicate = client.put(
        f"/api/v1/estate-layout/{estate_id}/categories",
        headers=headers,
        json={"categories": [category, category]},
    )
    assert duplicate.status_code == 422


def test_blueprint_diff_reports_canonical_links_and_preservation_policy(client):
    headers = {"Authorization": "Bearer test-token"}
    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Migration Estate"},
    )
    assert estate.status_code == 200, estate.text
    estate_id = estate.json()["id"]

    custom = client.post(
        f"/api/v1/estate-layout/{estate_id}/nodes",
        headers=headers,
        json={
            "node_type": "greenhouse",
            "name": "Customer Greenhouse",
            "position": {"x": 12, "y": 0, "z": 8},
            "dimensions": {"x": 30, "y": 5, "z": 24},
            "metadata": {
                "canonical_asset_id": "greenhouse-asset-01",
                "twin_id": "greenhouse-twin-01",
            },
        },
    )
    assert custom.status_code == 200, custom.text

    diff = client.get(
        f"/api/v1/estate-layout/{estate_id}/blueprint-diff/residential",
        headers=headers,
    )
    assert diff.status_code == 200, diff.text
    preview = diff.json()
    removed = next(item for item in preview["removals"] if item["name"] == "Customer Greenhouse")
    assert removed["orphan_risk"] is True
    assert removed["canonical_links"]["canonical_asset_id"] == "greenhouse-asset-01"
    assert preview["migration_policy"]["preserve_custom_nodes"] is True
    assert preview["migration_policy"]["preserve_telemetry_history"] is True
    assert preview["migration_policy"]["preserve_audit_records"] is True
    assert preview["migration_policy"]["silent_customer_geometry_rewrite"] is False


def test_blueprint_diff_requires_explicit_confirmed_apply(client):
    headers = {"Authorization": "Bearer test-token"}
    instantiated = client.post(
        "/api/v1/estate-layout/templates/residential/instantiate",
        headers=headers,
        json={"name": "Blueprint Instance"},
    )
    assert instantiated.status_code == 200, instantiated.text
    estate_id = instantiated.json()["estate"]["id"]

    diff = client.get(
        f"/api/v1/estate-layout/{estate_id}/blueprint-diff/residential",
        headers=headers,
    )
    assert diff.status_code == 200, diff.text
    preview = diff.json()
    assert preview["blueprint"] == {"id": "residential", "version": "1.0.0", "category": "residential"}

    rejected = client.post(
        f"/api/v1/estate-layout/{estate_id}/blueprint-apply",
        headers=headers,
        json={"blueprint_id": "residential", "confirmed": False},
    )
    assert rejected.status_code == 422

    stale = client.post(
        f"/api/v1/estate-layout/{estate_id}/blueprint-apply",
        headers=headers,
        json={"blueprint_id": "residential", "confirmed": True, "expected_instance_version": "9.9.9"},
    )
    assert stale.status_code == 409

    applied = client.post(
        f"/api/v1/estate-layout/{estate_id}/blueprint-apply",
        headers=headers,
        json={"blueprint_id": "residential", "confirmed": True, "expected_instance_version": "1.0.0"},
    )
    assert applied.status_code == 200, applied.text
    assert any(node["name"] == "Primary Residence" for node in applied.json()["nodes"])


def test_estate_layout_mutations_are_audited(client):
    headers = {"Authorization": "Bearer test-token"}
    created = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Audited Estate", "layout": {"width_m": 30, "depth_m": 20}},
    )
    assert created.status_code == 200, created.text
    estate_id = created.json()["id"]

    node = client.post(
        f"/api/v1/estate-layout/{estate_id}/nodes",
        headers=headers,
        json={
            "node_type": "zone",
            "name": "North greenhouse",
            "position": {"x": 2, "y": 0, "z": 3},
            "dimensions": {"x": 12, "y": 4, "z": 8},
        },
    )
    assert node.status_code == 200, node.text

    response = client.get("/api/v1/audit?limit=100", headers=headers)
    assert response.status_code == 200, response.text
    events = response.json()
    assert any(
        event["event_type"] == "estate_created"
        and event["entity_type"] == "estate"
        and event["entity_id"] == str(estate_id)
        for event in events
    )
    assert any(
        event["event_type"] == "estate_node_created"
        and event["entity_type"] == "estate_node"
        and event["entity_id"] == str(node.json()["id"])
        for event in events
    )


def test_site_blueprints_create_independent_tenant_estates(client):
    headers = {"Authorization": "Bearer test-token"}
    catalog = client.get("/api/v1/estate-layout/templates", headers=headers)
    assert catalog.status_code == 200, catalog.text
    templates = {template["id"]: template for template in catalog.json()}
    assert {"blank", "residential", "farm", "industrial"} <= templates.keys()
    assert all(template["version"] == "1.0.0" for template in templates.values())

    home = client.post(
        "/api/v1/estate-layout/templates/residential/instantiate",
        headers=headers,
        json={"name": "Customer Home"},
    )
    factory = client.post(
        "/api/v1/estate-layout/templates/industrial/instantiate",
        headers=headers,
        json={"name": "Customer Factory"},
    )
    assert home.status_code == 200, home.text
    assert factory.status_code == 200, factory.text
    home_tree = home.json()
    factory_tree = factory.json()
    assert home_tree["estate"]["layout"]["blueprint"] == {
        "id": "residential",
        "version": "1.0.0",
        "category": "residential",
    }
    assert home_tree["estate"]["id"] != factory_tree["estate"]["id"]
    assert {node["node_type"] for node in home_tree["nodes"]} == {"zone", "building", "room"}
    assert any(node["name"] == "Manufacturing Hall" for node in factory_tree["nodes"])
    assert all(node["metadata"]["spatial_status"] == "inferred" for node in home_tree["nodes"])

    original_override = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": 99,
        "tenant_id": 2,
        "role": "admin",
        "email": "other-tenant@example.com",
        "permissions": [],
    }
    try:
        foreign_tree = client.get(
            f"/api/v1/estate-layout/{home_tree['estate']['id']}/tree",
            headers=headers,
        )
        assert foreign_tree.status_code == 404
    finally:
        if original_override is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = original_override


def test_phase6f_acceptance_contract_is_explicit_not_measured(client):
    headers = {"Authorization": "Bearer test-token"}
    response = client.get("/api/v1/estate-layout/acceptance", headers=headers)
    assert response.status_code == 200, response.text
    acceptance = response.json()
    assert acceptance["mode"] == "simulation-only"
    assert acceptance["phase_status"] == "software-complete-external-evidence-open"
    assert acceptance["scene_size_baseline"]["status"] == "desktop-chromium-measured"
    assert acceptance["scene_size_baseline"]["metrics"]["frame_rate_fps"] == "126"
    assert {item["id"] for item in acceptance["viewport_acceptance_matrix"]} == {
        "1024-desktop",
        "1280-desktop",
        "1440-desktop",
        "tablet",
    }
    assert acceptance["automated_acceptance"]["physical_hardware"] == "not-applicable"
    assert acceptance["demo_script"]["document"] == "docs/day96_demo_script.md"
    assert any(
        item["capability"] == "Browser performance baseline"
        and item["software_status"] == "desktop-chromium-measured"
        for item in acceptance["capability_matrix"]
    )
    assert "physical hardware validation" in acceptance["unsupported_workflows"]
    assert any(
        asset["asset_id"] == "service-truck" and asset["status"] == "placeholder"
        for asset in acceptance["placeholder_inventory"]
    )


def test_operational_bindings_resolve_canonical_twin_status(client, test_db):
    headers = {"Authorization": "Bearer test-token"}
    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Operational Binding Estate"},
    )
    assert estate.status_code == 200, estate.text
    estate_id = estate.json()["id"]

    db = test_db()
    device = DigitalTwinDevice(
        tenant_id=1,
        device_id="robot-binding-01",
        name="Binding Rover",
        kind="robot",
        device_type="rover",
        status="online",
        adapter_type="simulation",
        simulation_enabled=True,
        commissioned=False,
        position={"x": 4, "y": 1, "z": 7},
    )
    db.add(device)
    db.commit()
    db.refresh(device)

    bound = client.post(
        f"/api/v1/estate-layout/{estate_id}/nodes",
        headers=headers,
        json={
            "node_type": "asset",
            "name": "Rover Visual",
            "position": {"x": 4, "y": 1, "z": 7},
            "dimensions": {"x": 2, "y": 1, "z": 2},
            "metadata": {"canonical_twin_id": "robot-binding-01"},
        },
    )
    assert bound.status_code == 200, bound.text
    missing = client.post(
        f"/api/v1/estate-layout/{estate_id}/nodes",
        headers=headers,
        json={
            "node_type": "asset",
            "name": "Missing Visual",
            "position": {"x": 0, "y": 0, "z": 0},
            "dimensions": {"x": 1, "y": 1, "z": 1},
            "metadata": {"canonical_twin_id": "robot-missing"},
        },
    )
    assert missing.status_code == 200, missing.text

    bindings = client.get(
        f"/api/v1/estate-layout/{estate_id}/operational-bindings",
        headers=headers,
    )
    assert bindings.status_code == 200, bindings.text
    payload = bindings.json()
    bound_result = next(
        item for item in payload["bindings"]
        if item["canonical_twin_id"] == "robot-binding-01"
    )
    missing_result = next(
        item for item in payload["bindings"]
        if item["canonical_twin_id"] == "robot-missing"
    )
    assert bound_result["state"] == "bound"
    assert bound_result["source"] == "simulation"
    assert bound_result["simulation_enabled"] is True
    assert bound_result["verification"] == "unverified"
    assert missing_result["state"] == "unavailable"
    assert missing_result["freshness"] == "unknown"
    assert payload["policy"]["scene_edits_send_commands"] is False
    assert payload["policy"]["scene_edits_alter_canonical_devices"] is True
    assert payload["policy"]["scene_edits_update_spatial_fields_only"] is True
    assert payload["policy"]["linked_spatial_edits_require"] == ["zones.manage", "devices.manage"]


def test_linked_scene_transform_syncs_canonical_twin_with_conflict_and_permission_checks(client, test_db):
    headers = {"Authorization": "Bearer test-token"}
    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Linked Transform Site"},
    ).json()

    db = test_db()
    device = DigitalTwinDevice(
        tenant_id=1,
        device_id="linked-rover-01",
        name="Linked Rover",
        kind="robot",
        device_type="rover",
        status="online",
        adapter_type="simulation",
        simulation_enabled=True,
        commissioned=False,
        position={"x": 1, "y": 0, "z": 2},
        position_configured=True,
        orientation={"x": 0, "y": 0, "z": 0},
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    initial_twin_timestamp = device.last_updated.isoformat()

    node = client.post(
        f"/api/v1/estate-layout/{estate['id']}/nodes",
        headers=headers,
        json={
            "node_type": "asset",
            "name": "Rover Model",
            "position": {"x": 1, "y": 0, "z": 2},
            "dimensions": {"x": 2, "y": 1, "z": 2},
            "metadata": {
                "canonical_twin_id": "linked-rover-01",
                "coordinate_system": "site-local",
                "length_unit": "m",
            },
        },
    ).json()

    moved = client.put(
        f"/api/v1/estate-layout/nodes/{node['id']}",
        headers=headers,
        json={
            "expected_updated_at": node["updated_at"],
            "expected_canonical_twin_updated_at": initial_twin_timestamp,
            "position": {"x": 8, "y": 0, "z": -4},
            "orientation": {"x": 0, "y": 90, "z": 0},
            "spatial_status": "inferred",
            "coordinate_system": "site-local",
            "length_unit": "m",
        },
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["position"] == {"x": 8, "y": 0, "z": -4}

    bindings = client.get(
        f"/api/v1/estate-layout/{estate['id']}/operational-bindings",
        headers=headers,
    )
    assert bindings.status_code == 200, bindings.text
    canonical = next(item for item in bindings.json()["bindings"] if item["estate_node_id"] == node["id"])
    assert canonical["position"] == {"x": 8, "y": 0, "z": -4}
    assert canonical["orientation"] == {"x": 0, "y": 90, "z": 0}
    assert canonical["simulation_enabled"] is True
    assert canonical["status"] == "online"
    assert canonical["operation"] == "scene-and-twin-spatial-sync"
    db.expire(device)
    db.refresh(device)
    assert device.position == canonical["position"]
    assert device.orientation == canonical["orientation"]
    assert device.position_configured is True

    changed_twin = datetime.fromisoformat(canonical["last_updated"])
    db.query(DigitalTwinDevice).filter(DigitalTwinDevice.id == device.id).update(
        {"last_updated": changed_twin + timedelta(seconds=1)},
    )
    db.commit()
    stale_twin_save = client.put(
        f"/api/v1/estate-layout/nodes/{node['id']}",
        headers=headers,
        json={
            "expected_updated_at": moved.json()["updated_at"],
            "expected_canonical_twin_updated_at": canonical["last_updated"],
            "position": {"x": 99, "y": 0, "z": 99},
        },
    )
    assert stale_twin_save.status_code == 409
    unchanged_node = client.get(
        f"/api/v1/estate-layout/{estate['id']}/tree",
        headers=headers,
    ).json()["nodes"]
    saved_node = next(item for item in unchanged_node if item["id"] == node["id"])
    assert saved_node["position"] == {"x": 8, "y": 0, "z": -4}

    previous_user_override = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": 1,
        "tenant_id": 1,
        "role": "custom",
        "permissions": ["zones.manage"],
        "email": "layout-only@example.com",
    }
    try:
        forbidden_sync = client.put(
            f"/api/v1/estate-layout/nodes/{node['id']}",
            headers=headers,
            json={
                "expected_updated_at": moved.json()["updated_at"],
                "expected_canonical_twin_updated_at": canonical["last_updated"],
                "position": {"x": 12, "y": 0, "z": 12},
            },
        )
    finally:
        if previous_user_override is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous_user_override
    assert forbidden_sync.status_code == 403


def test_scene_authoring_draft_conflict_history_and_hide_lock(client):
    headers = {"Authorization": "Bearer test-token"}
    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Authoring Estate"},
    )
    assert estate.status_code == 200, estate.text
    estate_id = estate.json()["id"]

    node = client.post(
        f"/api/v1/estate-layout/{estate_id}/nodes",
        headers=headers,
        json={
            "node_type": "building",
            "name": "Control Building",
            "position": {"x": 5, "y": 0, "z": 6},
            "dimensions": {"x": 20, "y": 6, "z": 12},
        },
    )
    assert node.status_code == 200, node.text
    node_id = node.json()["id"]

    hidden = client.put(
        f"/api/v1/estate-layout/nodes/{node_id}",
        headers=headers,
        json={
            "expected_updated_at": node.json()["updated_at"],
            "metadata": {"hidden": True, "locked": True},
        },
    )
    assert hidden.status_code == 200, hidden.text
    assert hidden.json()["metadata"]["hidden"] is True
    assert hidden.json()["metadata"]["locked"] is True

    invalid_lock = client.put(
        f"/api/v1/estate-layout/nodes/{node_id}",
        headers=headers,
        json={"metadata": {"locked": "yes"}},
    )
    assert invalid_lock.status_code == 422

    saved = client.put(
        f"/api/v1/estate-layout/{estate_id}/authoring-draft",
        headers=headers,
        json={"draft": {"transforms": {"zone:estate-node-1": {"position": {"x": 4, "y": 0, "z": 5}}}}},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 1

    stale = client.put(
        f"/api/v1/estate-layout/{estate_id}/authoring-draft",
        headers=headers,
        json={"draft": {"transforms": {}}, "expected_version": 0},
    )
    assert stale.status_code == 409

    restored = client.get(
        f"/api/v1/estate-layout/{estate_id}/authoring-draft",
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["draft"]["transforms"]
    assert restored.json()["version"] == 1

    discarded = client.post(
        f"/api/v1/estate-layout/{estate_id}/authoring-draft/discard",
        headers=headers,
    )
    assert discarded.status_code == 200, discarded.text
    assert discarded.json()["draft"] == {}


def test_demonstration_scene_contract_is_versioned_and_labels_simulation(client):
    headers = {"Authorization": "Bearer test-token"}
    response = client.get("/api/v1/estate-layout/demo-contract", headers=headers)
    assert response.status_code == 200, response.text
    contract = response.json()
    assert contract["version"] == "1.0.0"
    assert contract["estate"]["mode"] == "simulation-only"
    assert {"geographic", "estate-overview", "building-exterior", "asset-inspector", "operations-yard", "growing-areas", "facility-inspector"} <= {
        view["id"] for view in contract["camera_views"]
    }
    assert "physically-verified" in contract["visual_acceptance"]["must_distinguish"]
    assert "never imply exact physical equipment" in contract["visual_acceptance"]["placeholder_policy"]


def test_three_acre_template_persists_reviewed_assets_and_coordinate_reference(
    client, test_db, monkeypatch
):
    monkeypatch.setattr("backend.routers.digital_twin.SessionLocal", test_db)
    headers = {"Authorization": "Bearer test-token"}
    linked_devices = (
        ("estate-hvac-unit-1", "actuator", "hvac", "polyhaven-exterior-aircon-unit", {"x": 12, "y": 0.928, "z": -6}),
        ("estate-generator-1", "actuator", "generator", "polyhaven-portable-generator", {"x": 16, "y": 0.577, "z": 8}),
        ("perimeter-camera-1", "sensor", "camera", "polyhaven-security-camera-01", {"x": -12, "y": 2.5, "z": -8}),
        ("estate-covered-car-1", "robot", "field_vehicle", "polyhaven-covered-car", {"x": 8, "y": 1.411, "z": 12}),
    )
    for device_id, kind, device_type, scene_model, position in linked_devices:
        response = client.post(
            "/api/v1/digital-twin/devices",
            headers=headers,
            json={
                "device_id": device_id,
                "name": device_id,
                "kind": kind,
                "device_type": device_type,
                "scene_model": scene_model,
                "position": position,
            },
        )
        assert response.status_code == 200, response.text

    created = client.post(
        "/api/v1/estate-layout/template/three-acre",
        headers=headers,
    )
    assert created.status_code == 200, created.text
    estate_id = created.json()["estate"]["id"]

    tree = client.get(
        f"/api/v1/estate-layout/{estate_id}/tree",
        headers=headers,
    )
    assert tree.status_code == 200, tree.text
    nodes = tree.json()["nodes"]
    reviewed_ids = {
        node["metadata"]["scene_asset"]["id"]
        for node in nodes
        if node.get("metadata", {}).get("scene_asset", {}).get("id")
    }
    assert {
        "modular-factory-facade",
        "polyhaven-exterior-aircon-unit",
        "polyhaven-portable-generator",
        "polyhaven-security-camera-01",
        "polyhaven-covered-car",
        "kenney-oak-tree",
        "kenney-pine-tree",
        "kenney-large-bush",
        "kenney-large-rock",
        "kenney-corn-stage-c",
        "kenney-wheat-stage-b",
    }.issubset(reviewed_ids)
    nodes_by_name = {node["name"]: node for node in nodes}
    for node_name, device_id, position in (
        ("Exterior HVAC Unit", "estate-hvac-unit-1", {"x": 12, "y": 0.928, "z": -6}),
        ("Portable Generator", "estate-generator-1", {"x": 16, "y": 0.577, "z": 8}),
        ("Perimeter Camera Model", "perimeter-camera-1", {"x": -12, "y": 2.5, "z": -8}),
        ("Covered Utility Car", "estate-covered-car-1", {"x": 8, "y": 1.411, "z": 12}),
    ):
        node = nodes_by_name[node_name]
        assert node["metadata"]["canonical_twin_id"] == device_id
        assert node["position"] == position

    bindings_response = client.get(
        f"/api/v1/estate-layout/{estate_id}/operational-bindings",
        headers=headers,
    )
    assert bindings_response.status_code == 200, bindings_response.text
    bindings = {
        binding["canonical_twin_id"]: binding
        for binding in bindings_response.json()["bindings"]
    }
    for device_id, _, _, _, position in linked_devices:
        assert bindings[device_id]["state"] == "bound"
        assert bindings[device_id]["position"] == position

    from backend.models_db import AuditLog

    with test_db() as db:
        template_audit = db.query(AuditLog).filter_by(
            event_type="estate_template_created",
        ).one()
        assert template_audit.blockchain_tx == "0x" + ("a" * 64)

    coordinate = client.get(
        f"/api/v1/estate-layout/{estate_id}/coordinate-reference",
        headers=headers,
    )
    assert coordinate.status_code == 200, coordinate.text
    reference = coordinate.json()["coordinate_reference"]
    assert reference["origin"]["latitude"] == pytest.approx(12.9716)
    assert reference["origin"]["longitude"] == pytest.approx(77.5946)
    assert reference["provenance"] == "inferred"

    with test_db() as db:
        estate = db.query(Estate).filter_by(id=estate_id).one()
        estate.layout = {**estate.layout, "origin": "southwest_corner"}
        db.commit()

    migrated = client.post(
        "/api/v1/estate-layout/template/three-acre",
        headers=headers,
    )
    assert migrated.status_code == 200, migrated.text
    with test_db() as db:
        estate = db.query(Estate).filter_by(id=estate_id).one()
        assert estate.layout["origin"] == "site_center"


def test_coordinate_reference_and_geospatial_round_trip(client):
    headers = {"Authorization": "Bearer test-token"}
    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Coordinate Estate"},
    )
    assert estate.status_code == 200, estate.text
    estate_id = estate.json()["id"]

    configured = client.put(
        f"/api/v1/estate-layout/{estate_id}/coordinate-reference",
        headers=headers,
        json={
            "frame": "site-local",
            "origin": {"latitude": 12.9716, "longitude": 77.5946, "elevation_m": 920.0},
            "crs": "EPSG:4326",
            "datum": "WGS84",
            "units": "m",
            "axis_convention": "right-handed-y-up",
            "conversion_method": "local-tangent-plane-equirectangular",
            "accuracy_m": 0.5,
            "provenance": "surveyed",
            "source_name": "Control-point survey",
        },
    )
    assert configured.status_code == 200, configured.text
    assert configured.json()["coordinate_reference"]["origin"]["latitude"] == 12.9716

    geospatial = client.post(
        f"/api/v1/estate-layout/{estate_id}/coordinates/geospatial-to-local",
        headers=headers,
        json={"points": [{"latitude": 12.9720, "longitude": 77.5950, "elevation_m": 922.0}]},
    )
    assert geospatial.status_code == 200, geospatial.text
    local = geospatial.json()["points"][0]
    assert set(local) == {"x", "y", "z"}

    reverse = client.post(
        f"/api/v1/estate-layout/{estate_id}/coordinates/local-to-geospatial",
        headers=headers,
        json={"points": [local]},
    )
    assert reverse.status_code == 200, reverse.text
    restored = reverse.json()["points"][0]
    assert abs(restored["latitude"] - 12.9720) < 1e-8
    assert abs(restored["longitude"] - 77.5950) < 1e-8
    assert abs(restored["elevation_m"] - 922.0) < 1e-8


def test_geojson_import_creates_imported_blank_estate_geometry(client):
    headers = {"Authorization": "Bearer test-token"}
    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "GeoJSON Estate"},
    )
    assert estate.status_code == 200, estate.text
    estate_id = estate.json()["id"]

    configured = client.put(
        f"/api/v1/estate-layout/{estate_id}/coordinate-reference",
        headers=headers,
        json={
            "frame": "site-local",
            "origin": {"latitude": 12.9716, "longitude": 77.5946, "elevation_m": 920.0},
            "crs": "EPSG:4326",
            "datum": "WGS84",
            "units": "m",
            "axis_convention": "right-handed-y-up",
            "conversion_method": "local-tangent-plane-equirectangular",
            "accuracy_m": 1.0,
            "provenance": "imported",
            "source_name": "Approved GeoJSON survey",
        },
    )
    assert configured.status_code == 200, configured.text

    imported = client.post(
        f"/api/v1/estate-layout/{estate_id}/geojson/import",
        headers=headers,
        json={
            "confirmed": True,
            "geojson": {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {
                            "name": "South Greenhouse",
                            "kind": "building",
                            "node_type": "greenhouse",
                            "height_m": 5.0,
                        },
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [[
                                [77.5940, 12.9710],
                                [77.5950, 12.9710],
                                [77.5950, 12.9720],
                                [77.5940, 12.9720],
                                [77.5940, 12.9710],
                            ]],
                        },
                    }
                ],
            },
        },
    )
    assert imported.status_code == 200, imported.text
    greenhouse = next(node for node in imported.json()["nodes"] if node["name"] == "South Greenhouse")
    assert greenhouse["node_type"] == "greenhouse"
    assert greenhouse["metadata"]["spatial_status"] == "imported"
    assert greenhouse["metadata"]["provenance"]["source_name"] == "Approved GeoJSON survey"


def test_scene_asset_catalog_search_validation_and_instance_mapping(client, test_db):
    headers = {"Authorization": "Bearer test-token"}
    db = test_db()
    db.add_all([
        DigitalTwinDevice(
            tenant_id=1,
            device_id="robot-001",
            name="Service Robot",
            kind="robot",
            device_type="rover",
            status="online",
            adapter_type="simulation",
        ),
        DigitalTwinDevice(
            tenant_id=1,
            device_id="actuator-001",
            name="HVAC Actuator",
            kind="actuator",
            device_type="hvac",
            status="online",
            adapter_type="simulation",
        ),
        DigitalTwinDevice(
            tenant_id=2,
            device_id="foreign-robot-001",
            name="Other Tenant Robot",
            kind="robot",
            device_type="rover",
            status="online",
            adapter_type="simulation",
        ),
    ])
    db.commit()
    db.close()

    catalog = client.get(
        "/api/v1/estate-layout/assets",
        headers=headers,
        params={"category": "vehicle", "search": "truck"},
    )
    assert catalog.status_code == 200, catalog.text
    assert catalog.json()["format_version"] == "1.0"
    assert catalog.json()["assets"]
    assert all(asset["category"] == "vehicle" for asset in catalog.json()["assets"])

    truck = client.get(
        "/api/v1/estate-layout/assets/service-truck",
        headers=headers,
    )
    assert truck.status_code == 200, truck.text
    assert truck.json()["review_status"] == "license-reviewed"
    assert truck.json()["license"] == "CC0 1.0 Universal"
    assert truck.json()["url"] == "/assets/polyhaven/covered_car/covered_car.gltf"

    validated = client.post(
        "/api/v1/estate-layout/assets/validate",
        headers=headers,
        json={"asset_id": "service-truck"},
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["valid"] is True
    assert validated.json()["format"] == "gltf"
    assert validated.json()["size_bytes"] > 12

    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Asset Mapping Estate"},
    )
    assert estate.status_code == 200, estate.text
    estate_id = estate.json()["id"]
    instantiated = client.post(
        f"/api/v1/estate-layout/{estate_id}/assets/service-truck/instances",
        headers=headers,
        json={
            "asset_id": "service-truck",
            "canonical_twin_id": "robot-001",
            "name": "West Yard Service Truck",
            "position": {"x": 8, "y": 0, "z": 12},
        },
    )
    assert instantiated.status_code == 200, instantiated.text
    mapped = next(
        node for node in instantiated.json()["nodes"]
        if node["name"] == "West Yard Service Truck"
    )
    assert mapped["node_type"] == "vehicle"
    assert mapped["metadata"]["canonical_asset_id"] == "service-truck"
    assert mapped["metadata"]["canonical_twin_id"] == "robot-001"
    assert mapped["metadata"]["live_device"] is False
    assert mapped["metadata"]["scene_asset"]["review_status"] == "license-reviewed"

    mismatch = client.post(
        f"/api/v1/estate-layout/{estate_id}/assets/service-truck/instances",
        headers=headers,
        json={
            "asset_id": "utility-vehicle",
            "canonical_twin_id": "robot-002",
            "name": "Mismatch",
        },
    )
    assert mismatch.status_code == 422
    for unsupported_twin_id in ("actuator-001", "foreign-robot-001"):
        invalid_twin = client.post(
            f"/api/v1/estate-layout/{estate_id}/assets/service-truck/instances",
            headers=headers,
            json={
                "asset_id": "service-truck",
                "canonical_twin_id": unsupported_twin_id,
                "name": f"Invalidly linked service truck {unsupported_twin_id}",
            },
        )
        assert invalid_twin.status_code == 422


def test_reviewed_factory_facade_is_catalogued_validated_and_renderable_as_site_geometry(client):
    headers = {"Authorization": "Bearer test-token"}
    catalog = client.get(
        "/api/v1/estate-layout/assets",
        headers=headers,
        params={"category": "building", "search": "Poly Haven"},
    )
    assert catalog.status_code == 200, catalog.text
    facade = next(asset for asset in catalog.json()["assets"] if asset["id"] == "modular-factory-facade")
    assert facade["format"] == "gltf"
    assert facade["review_status"] == "license-reviewed"
    assert facade["license"] == "CC0 1.0 Universal"
    assert facade["dimensions_m"] == {"x": 53.33, "y": 29.0, "z": 5.356}

    validated = client.post(
        "/api/v1/estate-layout/assets/validate",
        headers=headers,
        json={"asset_id": "modular-factory-facade"},
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["valid"] is True
    assert validated.json()["format"] == "gltf"
    assert validated.json()["applied_uniform_scale"] is not None
    assert validated.json()["source_dimensions_m"] == pytest.approx(
        {"x": 53.33, "y": 29.0, "z": 5.356},
        abs=0.001,
    )

    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Reviewed Building Model Estate"},
    )
    assert estate.status_code == 200, estate.text
    estate_id = estate.json()["id"]
    placed = client.post(
        f"/api/v1/estate-layout/{estate_id}/assets/modular-factory-facade/instances",
        headers=headers,
        json={
            "asset_id": "modular-factory-facade",
            "name": "R&D Workshop Facade",
            "position": {"x": -35, "y": 0, "z": 6},
        },
    )
    assert placed.status_code == 200, placed.text
    node = next(item for item in placed.json()["nodes"] if item["name"] == "R&D Workshop Facade")
    assert node["node_type"] == "building"
    assert node["dimensions"] == facade["dimensions_m"]
    assert node["metadata"]["scene_asset"] == {
        "id": "modular-factory-facade",
        "version": "1.0.0",
        "format": "gltf",
        "url": facade["url"],
        "source": facade["source"],
        "review_status": "license-reviewed",
        "license": "CC0 1.0 Universal",
        "source_url": facade["source_url"],
        "license_url": facade["license_url"],
    }
    assert "canonical_twin_id" not in node["metadata"]
    assert node["metadata"]["live_device"] is False

    vehicle_without_twin = client.post(
        f"/api/v1/estate-layout/{estate_id}/assets/service-truck/instances",
        headers=headers,
        json={"asset_id": "service-truck", "name": "Unlinked truck"},
    )
    assert vehicle_without_twin.status_code == 422


def test_scene_asset_validator_rejects_dimensions_that_require_nonuniform_scaling(client, monkeypatch):
    headers = {"Authorization": "Bearer test-token"}
    asset = deepcopy(estate_hierarchy_router.SCENE_ASSETS["modular-factory-facade"])
    asset["dimensions_m"]["y"] *= 1.1
    monkeypatch.setitem(estate_hierarchy_router.SCENE_ASSETS, "modular-factory-facade", asset)

    validated = client.post(
        "/api/v1/estate-layout/assets/validate",
        headers=headers,
        json={"asset_id": "modular-factory-facade"},
    )

    assert validated.status_code == 422
    assert "distort the model" in validated.json()["detail"]


def test_reviewed_asset_catalog_validates_models_and_links_equipment_to_tenant_twins(client, test_db):
    headers = {"Authorization": "Bearer test-token"}
    db = test_db()
    devices = [
        DigitalTwinDevice(
            tenant_id=1,
            device_id=device_id,
            name=name,
            kind=kind,
            device_type=device_type,
            status="online",
            adapter_type="simulation",
        )
        for device_id, name, kind, device_type in (
            ("hvac-model-01", "HVAC Model Twin", "actuator", "hvac"),
            ("generator-model-01", "Generator Model Twin", "actuator", "power"),
            ("camera-model-01", "Camera Model Twin", "sensor", "camera"),
            ("vehicle-model-01", "Vehicle Model Twin", "robot", "mobile_robot"),
        )
    ]
    db.add_all(devices)
    db.add(
        DigitalTwinDevice(
            tenant_id=2,
            device_id="foreign-camera-model-01",
            name="Other Tenant Camera",
            kind="sensor",
            device_type="camera",
            status="online",
            adapter_type="simulation",
        )
    )
    db.commit()
    db.close()

    catalog = client.get(
        "/api/v1/estate-layout/assets",
        headers=headers,
        params={"category": "landscape", "search": "Kenney"},
    )
    assert catalog.status_code == 200, catalog.text
    assert {asset["id"] for asset in catalog.json()["assets"]} == {
        "kenney-oak-tree",
        "kenney-pine-tree",
        "kenney-large-bush",
        "kenney-large-rock",
        "kenney-corn-stage-c",
        "kenney-wheat-stage-b",
    }
    tree = next(asset for asset in catalog.json()["assets"] if asset["id"] == "kenney-oak-tree")
    assert tree["format"] == "glb"
    assert tree["review_status"] == "license-reviewed"
    assert tree["license"] == "CC0 1.0 Universal"
    assert tree["dimensions_m"] == {"x": 3.66, "y": 7.0, "z": 4.22}

    for asset_id in (
        "kenney-oak-tree",
        "kenney-pine-tree",
        "kenney-large-bush",
        "kenney-large-rock",
        "kenney-corn-stage-c",
        "kenney-wheat-stage-b",
    ):
        validated = client.post(
            "/api/v1/estate-layout/assets/validate",
            headers=headers,
            json={"asset_id": asset_id},
        )
        assert validated.status_code == 200, validated.text
        assert validated.json()["valid"] is True
        assert validated.json()["format"] == "glb"
        assert validated.json()["size_bytes"] > 12

    corn = next(asset for asset in catalog.json()["assets"] if asset["id"] == "kenney-corn-stage-c")
    assert corn["dimensions_m"] == {"x": 0.304, "y": 1.25, "z": 0.304}
    assert "not cultivar-accurate" in corn["description"]

    reviewed_models = client.get(
        "/api/v1/estate-layout/assets",
        headers=headers,
        params={"search": "Poly Haven"},
    )
    assert reviewed_models.status_code == 200, reviewed_models.text
    camera_asset = next(
        asset for asset in reviewed_models.json()["assets"]
        if asset["id"] == "polyhaven-security-camera-01"
    )
    assert camera_asset["thumbnail"] == "/assets/polyhaven/security_camera_01/security_camera_01_thumbnail.webp"
    assert camera_asset["model_orientation"] == {"x": -90, "y": 0, "z": 0}
    reviewed_model_ids = {
        "modular-factory-facade",
        "polyhaven-exterior-aircon-unit",
        "polyhaven-portable-generator",
        "polyhaven-security-camera-01",
        "polyhaven-security-camera-02",
        "polyhaven-retro-multimeter",
        "polyhaven-ceiling-fan",
        "polyhaven-modular-industrial-pipes",
        "polyhaven-covered-car",
    }
    assert reviewed_model_ids.issubset({asset["id"] for asset in reviewed_models.json()["assets"]})
    expected_source_dimensions = {
        "modular-factory-facade": {"x": 53.33, "y": 29.0, "z": 5.356},
        "polyhaven-exterior-aircon-unit": {"x": 1.8, "y": 0.928, "z": 0.374},
        "polyhaven-portable-generator": {"x": 0.818, "y": 0.577, "z": 0.564},
        "polyhaven-security-camera-01": {"x": 0.17, "y": 0.554, "z": 0.286},
        "polyhaven-security-camera-02": {"x": 0.140666, "y": 0.208589, "z": 0.393785},
        "polyhaven-retro-multimeter": {"x": 0.215974, "y": 0.278638, "z": 0.202642},
        "polyhaven-ceiling-fan": {"x": 1.462917, "y": 0.516343, "z": 1.462917},
        "polyhaven-modular-industrial-pipes": {"x": 1.402802, "y": 1.95464, "z": 0.307596},
        "polyhaven-covered-car": {"x": 1.789, "y": 1.411, "z": 4.38},
    }
    for asset_id in reviewed_model_ids:
        validated = client.post(
            "/api/v1/estate-layout/assets/validate",
            headers=headers,
            json={"asset_id": asset_id},
        )
        assert validated.status_code == 200, validated.text
        assert validated.json()["valid"] is True
        assert validated.json()["format"] == "gltf"
        assert validated.json()["source_dimensions_m"] == pytest.approx(
            expected_source_dimensions[asset_id],
            abs=0.001,
        )
        assert validated.json()["applied_uniform_scale"] == pytest.approx(1.0, abs=0.01)

    for asset_id in ("utility-vehicle", "fox-robot", "equipment-crate"):
        validated_placeholder = client.post(
            "/api/v1/estate-layout/assets/validate",
            headers=headers,
            json={"asset_id": asset_id},
        )
        assert validated_placeholder.status_code == 200, validated_placeholder.text
        assert validated_placeholder.json()["valid"] is True

    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Reviewed Landscape Asset Estate"},
    )
    assert estate.status_code == 200, estate.text
    estate_id = estate.json()["id"]
    placed = client.post(
        f"/api/v1/estate-layout/{estate_id}/assets/kenney-oak-tree/instances",
        headers=headers,
        json={
            "asset_id": "kenney-oak-tree",
            "name": "North Gate Oak",
            "position": {"x": 42, "y": 0, "z": 24},
        },
    )
    assert placed.status_code == 200, placed.text
    node = next(item for item in placed.json()["nodes"] if item["name"] == "North Gate Oak")
    assert node["node_type"] == "landscape"
    assert node["dimensions"] == tree["dimensions_m"]
    assert node["metadata"]["scene_asset"]["id"] == "kenney-oak-tree"
    assert node["metadata"]["scene_asset"]["license"] == "CC0 1.0 Universal"
    assert node["metadata"]["scene_asset"]["source_url"] == "https://kenney.nl/assets/nature-kit"
    assert "canonical_twin_id" not in node["metadata"]

    placed_crop = client.post(
        f"/api/v1/estate-layout/{estate_id}/assets/kenney-corn-stage-c/instances",
        headers=headers,
        json={
            "asset_id": "kenney-corn-stage-c",
            "name": "Corn demonstration plant",
            "position": {"x": 6, "y": 0, "z": 12},
        },
    )
    assert placed_crop.status_code == 200, placed_crop.text
    crop_node = next(item for item in placed_crop.json()["nodes"] if item["name"] == "Corn demonstration plant")
    assert crop_node["node_type"] == "landscape"
    assert crop_node["dimensions"] == corn["dimensions_m"]
    assert crop_node["metadata"]["scene_asset"]["id"] == "kenney-corn-stage-c"

    for asset_id, twin_id in (
        ("polyhaven-exterior-aircon-unit", "hvac-model-01"),
        ("polyhaven-portable-generator", "generator-model-01"),
        ("polyhaven-security-camera-01", "camera-model-01"),
        ("polyhaven-covered-car", "vehicle-model-01"),
    ):
        placed = client.post(
            f"/api/v1/estate-layout/{estate_id}/assets/{asset_id}/instances",
            headers=headers,
            json={
                "asset_id": asset_id,
                "canonical_twin_id": twin_id,
                "name": f"Linked {asset_id}",
                "position": {"x": 0, "y": 0, "z": 20},
            },
        )
        assert placed.status_code == 200, placed.text
        node = next(item for item in placed.json()["nodes"] if item["name"] == f"Linked {asset_id}")
        assert node["node_type"] in {"equipment", "sensor", "vehicle"}
        assert node["metadata"]["canonical_twin_id"] == twin_id
        assert node["metadata"]["scene_asset"]["id"] == asset_id

    missing_twin = client.post(
        f"/api/v1/estate-layout/{estate_id}/assets/polyhaven-security-camera-01/instances",
        headers=headers,
        json={
            "asset_id": "polyhaven-security-camera-01",
            "canonical_twin_id": "not-a-tenant-device",
            "name": "Unlinked Camera",
        },
    )
    assert missing_twin.status_code == 422

    for unsupported_twin_id in ("hvac-model-01", "foreign-camera-model-01"):
        invalid_twin = client.post(
            f"/api/v1/estate-layout/{estate_id}/assets/polyhaven-security-camera-01/instances",
            headers=headers,
            json={
                "asset_id": "polyhaven-security-camera-01",
                "canonical_twin_id": unsupported_twin_id,
                "name": f"Invalidly linked camera {unsupported_twin_id}",
            },
        )
        assert invalid_twin.status_code == 422

    invalid_vehicle_twin = client.post(
        f"/api/v1/estate-layout/{estate_id}/assets/polyhaven-covered-car/instances",
        headers=headers,
        json={
            "asset_id": "polyhaven-covered-car",
            "canonical_twin_id": "camera-model-01",
            "name": "Invalidly linked covered car",
        },
    )
    assert invalid_vehicle_twin.status_code == 422


def test_scene_model_validator_rejects_truncated_glb_and_missing_or_remote_gltf_buffers(tmp_path):
    truncated_glb = tmp_path / "truncated.glb"
    truncated_glb.write_bytes(struct.pack("<4sII", b"glTF", 2, 20) + b"JSON")
    with pytest.raises(HTTPException) as error:
        _validate_scene_model(truncated_glb, tmp_path)
    assert "GLB declared length does not match file size" in error.value.detail

    truncated_chunk = tmp_path / "truncated-chunk.glb"
    truncated_chunk.write_bytes(
        struct.pack("<4sII", b"glTF", 2, 24)
        + struct.pack("<I4s", 8, b"JSON")
        + b"{}  "
    )
    with pytest.raises(HTTPException) as error:
        _validate_scene_model(truncated_chunk, tmp_path)
    assert "GLB chunk length or alignment is invalid" in error.value.detail

    missing_buffer_uri = tmp_path / "missing-buffer.gltf"
    missing_buffer_uri.write_text(json.dumps({
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": 4}],
    }), encoding="utf-8")
    with pytest.raises(HTTPException) as error:
        _validate_scene_model(missing_buffer_uri, tmp_path)
    assert "buffer URI is missing" in error.value.detail

    remote_buffer_uri = tmp_path / "remote-buffer.gltf"
    remote_buffer_uri.write_text(json.dumps({
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": 4, "uri": "https://example.invalid/asset.bin"}],
    }), encoding="utf-8")
    with pytest.raises(HTTPException) as error:
        _validate_scene_model(remote_buffer_uri, tmp_path)
    assert "local relative paths" in error.value.detail


def test_scene_model_validator_checks_position_bounds_and_renderer_extensions(tmp_path):
    (tmp_path / "geometry.bin").write_bytes(struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 1))
    document = {
        "asset": {"version": "2.0"},
        "buffers": [{"uri": "geometry.bin", "byteLength": 36}],
        "bufferViews": [{"buffer": 0, "byteLength": 36}],
        "accessors": [{
            "bufferView": 0,
            "componentType": 5126,
            "count": 3,
            "type": "VEC3",
            "min": [0, 0, 0],
            "max": [1, 1, 1],
        }],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    model_path = tmp_path / "valid-model.gltf"
    model_path.write_text(json.dumps(document), encoding="utf-8")
    model_format, bounds = _validate_scene_model(model_path, tmp_path)
    assert model_format == "gltf"
    assert bounds == {"min": [0, 0, 0], "max": [1, 1, 1]}

    document["extensionsUsed"] = ["KHR_materials_unavailable"]
    model_path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(HTTPException) as error:
        _validate_scene_model(model_path, tmp_path)
    assert "unsupported material extensions" in error.value.detail

    document["extensionsUsed"] = ["EXT_unknown_required"]
    document["extensionsRequired"] = ["EXT_unknown_required"]
    model_path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(HTTPException) as error:
        _validate_scene_model(model_path, tmp_path)
    assert "requires unsupported renderer extensions" in error.value.detail

    document["extensionsUsed"] = []
    document["extensionsRequired"] = []
    document["accessors"][0]["max"] = [0, 0, 0]
    model_path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(HTTPException) as error:
        _validate_scene_model(model_path, tmp_path)
    assert "no spatial extent" in error.value.detail

    document["accessors"][0]["max"] = [10 ** 400, 1, 1]
    model_path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(HTTPException) as error:
        _validate_scene_model(model_path, tmp_path)
    assert "finite 3D bounds" in error.value.detail

    document["accessors"][0]["max"] = [1, 1, 1]
    document["accessors"][0]["count"] = 4
    model_path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(HTTPException) as error:
        _validate_scene_model(model_path, tmp_path)
    assert "exceeds its bufferView bounds" in error.value.detail

    document["accessors"][0]["count"] = 3
    document["accessors"][0].pop("bufferView")
    document["accessors"][0]["sparse"] = {
        "count": 1,
        "indices": {"bufferView": 0, "componentType": 5121, "byteOffset": 36},
        "values": {"bufferView": 0, "byteOffset": 0},
    }
    model_path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(HTTPException) as error:
        _validate_scene_model(model_path, tmp_path)
    assert "sparse POSITION accessor exceeds" in error.value.detail


def test_reusable_blueprints_are_categorized_and_instantiate_without_live_device_state(client):
    headers = {"Authorization": "Bearer test-token"}
    catalog = client.get("/api/v1/estate-layout/blueprints", headers=headers)
    assert catalog.status_code == 200, catalog.text
    entries = {entry["id"]: entry for entry in catalog.json()}
    assert {"building-primary-residence", "zone-growing", "asset-soil-sensor"} <= entries.keys()
    assert entries["asset-soil-sensor"]["metadata"]["live_device"] is False

    zone_entries = client.get(
        "/api/v1/estate-layout/blueprints",
        headers=headers,
        params={"category": "zone"},
    )
    assert zone_entries.status_code == 200, zone_entries.text
    assert zone_entries.json()
    assert all(entry["category"] == "zone" for entry in zone_entries.json())

    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Reusable Blueprint Estate"},
    )
    assert estate.status_code == 200, estate.text
    estate_id = estate.json()["id"]

    growing = client.post(
        f"/api/v1/estate-layout/{estate_id}/blueprints/zone-growing/instantiate",
        headers=headers,
        json={"name": "Customer Growing Zone"},
    )
    assert growing.status_code == 200, growing.text
    zone = next(node for node in growing.json()["nodes"] if node["name"] == "Customer Growing Zone")
    assert zone["node_type"] == "zone"
    assert zone["metadata"]["blueprint"]["id"] == "zone-growing"
    assert zone["metadata"]["live_device"] is False
    assert "soil-moisture" in zone["metadata"]["expected_telemetry"]

    sensor = client.post(
        f"/api/v1/estate-layout/{estate_id}/blueprints/asset-soil-sensor/instantiate",
        headers=headers,
        json={"name": "Bench Sensor Placeholder", "parent_id": zone["id"]},
    )
    assert sensor.status_code == 200, sensor.text
    sensor_node = next(node for node in sensor.json()["nodes"] if node["name"] == "Bench Sensor Placeholder")
    assert sensor_node["parent_id"] == zone["id"]
    assert sensor_node["metadata"]["live_device"] is False


def test_clone_estate_creates_independent_node_tree(client):
    headers = {"Authorization": "Bearer test-token"}
    created = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Original Estate", "description": "Source", "layout": {"width_m": 42}},
    )
    assert created.status_code == 200, created.text
    estate_id = created.json()["id"]

    zone = client.post(
        f"/api/v1/estate-layout/{estate_id}/nodes",
        headers=headers,
        json={"node_type": "zone", "name": "North Zone", "position": {"x": 1, "y": 0, "z": 2}, "dimensions": {"x": 20, "y": 1, "z": 10}},
    )
    assert zone.status_code == 200, zone.text
    building = client.post(
        f"/api/v1/estate-layout/{estate_id}/nodes",
        headers=headers,
        json={"node_type": "building", "name": "North Hall", "parent_id": zone.json()["id"], "position": {"x": 2, "y": 0, "z": 3}, "dimensions": {"x": 12, "y": 4, "z": 8}},
    )
    assert building.status_code == 200, building.text

    cloned = client.post(
        f"/api/v1/estate-layout/{estate_id}/clone",
        headers=headers,
        json={"name": "Customer Copy"},
    )
    assert cloned.status_code == 200, cloned.text
    clone_tree = cloned.json()
    assert clone_tree["estate"]["id"] != estate_id
    assert clone_tree["estate"]["layout"] == {"width_m": 42}
    assert {node["name"] for node in clone_tree["nodes"]} == {"North Zone", "North Hall"}

    cloned_zone = next(node for node in clone_tree["nodes"] if node["name"] == "North Zone")
    cloned_building = next(node for node in clone_tree["nodes"] if node["name"] == "North Hall")
    assert cloned_building["parent_id"] == cloned_zone["id"]

    renamed = client.put(
        f"/api/v1/estate-layout/nodes/{cloned_building['id']}",
        headers=headers,
        json={"name": "Independent Hall", "expected_updated_at": cloned_building["updated_at"]},
    )
    assert renamed.status_code == 200, renamed.text

    original_tree = client.get(f"/api/v1/estate-layout/{estate_id}/tree", headers=headers)
    assert original_tree.status_code == 200, original_tree.text
    assert any(node["name"] == "North Hall" for node in original_tree.json()["nodes"])
    assert all(node["name"] != "Independent Hall" for node in original_tree.json()["nodes"])


def test_site_blueprint_rejects_unknown_template_and_blank_name(client):
    headers = {"Authorization": "Bearer test-token"}
    unknown = client.post(
        "/api/v1/estate-layout/templates/unknown/instantiate",
        headers=headers,
        json={},
    )
    blank_name = client.post(
        "/api/v1/estate-layout/templates/blank/instantiate",
        headers=headers,
        json={"name": "   "},
    )
    assert unknown.status_code == 404
    assert blank_name.status_code == 422


@pytest.mark.parametrize("path", [
    "/api/v1/estate-layout",
    "/api/v1/estate-layout/template/three-acre",
])
def test_estate_creation_requires_zone_management(client, path):
    original_override = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": 102,
        "tenant_id": 1,
        "role": "viewer",
        "email": "viewer@example.com",
        "permissions": [],
    }
    try:
        kwargs = {"json": {"name": "Forbidden Estate", "layout": {}}} if path.endswith("/estate-layout") else {}
        response = client.post(
            path,
            headers={"Authorization": "Bearer viewer-token"},
            **kwargs,
        )
        assert response.status_code == 403
    finally:
        if original_override is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = original_override


def test_site_blueprint_instantiation_requires_zone_management(client):
    original_override = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": 101,
        "tenant_id": 1,
        "role": "viewer",
        "email": "viewer@example.com",
        "permissions": [],
    }
    try:
        response = client.post(
            "/api/v1/estate-layout/templates/residential/instantiate",
            headers={"Authorization": "Bearer viewer-token"},
            json={},
        )
        assert response.status_code == 403
    finally:
        if original_override is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = original_override


def test_estate_node_transform_updates_are_versioned_and_audited(client):
    headers = {"Authorization": "Bearer test-token"}
    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Editable Site"},
    ).json()
    zone = client.post(
        f"/api/v1/estate-layout/{estate['id']}/nodes",
        headers=headers,
        json={"node_type": "zone", "name": "Operations"},
    ).json()
    building = client.post(
        f"/api/v1/estate-layout/{estate['id']}/nodes",
        headers=headers,
        json={"node_type": "building", "name": "Workshop", "parent_id": zone["id"]},
    ).json()
    room = client.post(
        f"/api/v1/estate-layout/{estate['id']}/nodes",
        headers=headers,
        json={"node_type": "room", "name": "Tool Room", "parent_id": building["id"]},
    ).json()

    transform = client.put(
        f"/api/v1/estate-layout/nodes/{building['id']}",
        headers=headers,
        json={
            "expected_updated_at": building["updated_at"],
            "position": {"x": 12, "y": 0, "z": -4},
            "dimensions": {"x": 20, "y": 8, "z": 14},
            "orientation": {"x": 0, "y": 45, "z": 0},
            "spatial_status": "inferred",
            "coordinate_system": "site-local",
            "length_unit": "m",
            "provenance": {
                "status": "surveyed",
                "confidence": 0.95,
                "source_name": "Trusted field survey",
                "reviewer": "survey-team",
            },
        },
    )
    assert transform.status_code == 200, transform.text
    updated = transform.json()
    assert updated["position"] == {"x": 12, "y": 0, "z": -4}
    assert updated["dimensions"] == {"x": 20, "y": 8, "z": 14}
    assert updated["metadata"]["orientation"] == {"x": 0, "y": 45, "z": 0}
    assert updated["metadata"]["provenance"] == {
        "status": "surveyed",
        "confidence": 0.95,
        "source_name": "Trusted field survey",
        "reviewer": "survey-team",
    }
    assert updated["updated_at"] != building["updated_at"]

    missing_source = client.put(
        f"/api/v1/estate-layout/nodes/{building['id']}",
        headers=headers,
        json={"provenance": {"status": "surveyed", "confidence": 0.9}},
    )
    assert missing_source.status_code == 422

    bad_confidence = client.put(
        f"/api/v1/estate-layout/nodes/{building['id']}",
        headers=headers,
        json={"provenance": {"status": "imported", "confidence": 1.4, "source_name": "Source file"}},
    )
    assert bad_confidence.status_code == 422

    stale = client.put(
        f"/api/v1/estate-layout/nodes/{building['id']}",
        headers=headers,
        json={"expected_updated_at": building["updated_at"], "name": "Stale edit"},
    )
    invalid = client.put(
        f"/api/v1/estate-layout/nodes/{building['id']}",
        headers=headers,
        json={"expected_updated_at": updated["updated_at"], "dimensions": {"x": 0, "y": 4, "z": 4}},
    )
    blocked_delete = client.delete(f"/api/v1/estate-layout/nodes/{building['id']}", headers=headers)
    child_delete = client.delete(f"/api/v1/estate-layout/nodes/{room['id']}", headers=headers)
    assert stale.status_code == 409
    assert invalid.status_code == 422
    assert blocked_delete.status_code == 409
    assert child_delete.status_code == 200


def test_estate_node_mutations_are_tenant_scoped_and_permission_gated(client):
    headers = {"Authorization": "Bearer test-token"}
    estate = client.post(
        "/api/v1/estate-layout",
        headers=headers,
        json={"name": "Tenant Isolated Site"},
    ).json()
    node = client.post(
        f"/api/v1/estate-layout/{estate['id']}/nodes",
        headers=headers,
        json={"node_type": "zone", "name": "Secure Zone"},
    ).json()
    original_override = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": 102,
        "tenant_id": 2,
        "role": "admin",
        "email": "other-tenant@example.com",
        "permissions": ["zones.manage"],
    }
    try:
        foreign_update = client.put(
            f"/api/v1/estate-layout/nodes/{node['id']}",
            headers=headers,
            json={"name": "Cross tenant edit"},
        )
        foreign_delete = client.delete(f"/api/v1/estate-layout/nodes/{node['id']}", headers=headers)
        assert foreign_update.status_code == 404
        assert foreign_delete.status_code == 404

        app.dependency_overrides[get_current_user] = lambda: {
            "id": 103,
            "tenant_id": 1,
            "role": "viewer",
            "email": "viewer@example.com",
            "permissions": [],
        }
        forbidden_update = client.put(
            f"/api/v1/estate-layout/nodes/{node['id']}",
            headers=headers,
            json={"name": "Unauthorized edit"},
        )
        assert forbidden_update.status_code == 403
    finally:
        if original_override is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = original_override


def test_scene_entity_lifecycle_is_tenant_scoped_and_audited(client, test_db):
    with test_db() as db:
        db.add(SceneEntity(name="Other tenant object", tenant_id=2, type="sensor"))
        db.commit()

    headers = {"Authorization": "Bearer test-token"}
    listed = client.get("/api/v1/scene/entities", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json() == []

    payload = {
        "name": "Greenhouse pump",
        "type": "pump",
        "model": "pump-v1",
        "x": 2.5,
        "y": 0,
        "z": 3.5,
        "rotation": 90,
        "state": {"status": "idle"},
    }
    created = client.post("/api/v1/scene/entities", headers=headers, json=payload)
    assert created.status_code == 200, created.text
    entity_id = created.json()["id"]

    payload["state"] = {"status": "running"}
    updated = client.put(
        f"/api/v1/scene/entities/{entity_id}", headers=headers, json=payload
    )
    assert updated.status_code == 200, updated.text

    deleted = client.delete(f"/api/v1/scene/entities/{entity_id}", headers=headers)
    assert deleted.status_code == 200, deleted.text

    response = client.get("/api/v1/audit?limit=100", headers=headers)
    assert response.status_code == 200, response.text
    events = [
        event for event in response.json()
        if event["entity_type"] == "scene_entity" and event["entity_id"] == str(entity_id)
    ]
    assert {event["event_type"] for event in events} == {
        "scene_entity_created", "scene_entity_updated", "scene_entity_deleted"
    }


def test_legacy_scene_admin_rejects_device_less_command_and_audits_it(client):
    headers = {"Authorization": "Bearer test-token"}
    rejected = client.post(
        "/api/v1/scene/admin/job",
        headers=headers,
        json={
            "name": "Tenant-bound inspection",
            "command": "set_setpoint",
            "parameters": {},
            "tenant_id": 999,
        },
    )
    assert rejected.status_code == 422, rejected.text

    jobs = client.get("/api/v1/scene/admin/jobs", headers=headers)
    assert jobs.status_code == 200, jobs.text
    assert jobs.json() == []

    audit = client.get("/api/v1/audit?limit=100", headers=headers)
    assert audit.status_code == 200, audit.text
    assert any(
        event["event_type"] == "scene_automation_command_blocked"
        and event["entity_type"] == "automation_job"
        and event["outcome"] == "blocked"
        and event["details"]["block_category"] == "availability"
        for event in audit.json()
    )

    global_control = client.post("/api/v1/scene/admin/pause", headers=headers)
    assert global_control.status_code == 403


def test_legacy_scene_admin_command_is_blocked_and_audited(client, test_db, monkeypatch):
    from backend.dependencies import get_current_admin
    from backend.main import app
    from backend.routers import scene_admin

    def unexpected_emit(*args, **kwargs):
        raise AssertionError("Ungoverned command must not be emitted")

    monkeypatch.setattr(scene_admin.realtime.sio, "emit", unexpected_emit)
    app.dependency_overrides[get_current_admin] = lambda: {
        "id": 1,
        "email": "superadmin@example.test",
        "tenant_id": 1,
        "role": "superadmin",
    }
    try:
        response = client.post(
            "/api/v1/scene/admin/command",
            json={"event": "robot:command", "target_id": 7, "command": "start"},
        )
    finally:
        app.dependency_overrides.pop(get_current_admin, None)

    assert response.status_code == 410
    with test_db() as db:
        audit = db.query(AuditLog).filter_by(
            event_type="scene_command_dispatched",
        ).one()
        assert audit.outcome == "blocked"
        assert audit.details["block_category"] == "ungoverned_dispatch"
        assert audit.details["command_id"]
