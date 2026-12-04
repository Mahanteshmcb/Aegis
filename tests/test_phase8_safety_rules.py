from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.models.safety import RecommendationFeedback, SafetyEvent
from backend.models.digital_twin import DigitalTwinDevice
from backend.models_db import AuditLog, Tenant
from backend.services.safety_rules import simulate_safety_rule
from backend.services.device_safety import (
    command_parameters_block_reason,
    command_requires_confirmation,
    reserve_command_slot,
)
from backend.services.digital_twin import (
    build_adaptation_recommendations,
    build_optimization_recommendations,
    build_predictive_recommendations,
    ingest_sensor_sample,
)


def _rule(**overrides):
    values = {
        "operator": "gt",
        "threshold": 20,
        "aggregation": "latest",
        "metric": "temperature",
        "sensor_type": "temperature",
        "window_seconds": 60,
        "hysteresis": 0,
        "action_type": "block",
        "cooldown_seconds": 0,
        "enabled": True,
        "effective_at": None,
        "expires_at": None,
        "version": 1,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_rule_simulation_aggregates_only_fresh_matching_samples():
    now = datetime.now(timezone.utc)
    result = simulate_safety_rule(
        _rule(aggregation="average", operator="gte", threshold=20),
        [
            {"metric": "temperature", "value": 15, "sampled_at": now - timedelta(seconds=2), "input_reference": "a"},
            {"metric": "temperature", "value": 25, "sampled_at": now - timedelta(seconds=1), "input_reference": "b"},
            {"metric": "temperature", "value": 100, "sampled_at": now - timedelta(minutes=2), "input_reference": "stale"},
            {"metric": "humidity", "value": 100, "sampled_at": now, "input_reference": "other"},
            {"metric": "temperature", "sensor_type": "temperature-probe", "value": 100, "sampled_at": now, "input_reference": "wrong-type"},
            {"metric": "temperature", "value": 100, "sampled_at": now + timedelta(seconds=1), "input_reference": "future"},
        ],
        now=now,
    )

    assert result["decision"] == "trigger"
    assert result["observed_value"] == 20
    assert result["sample_count"] == 2
    assert result["input_references"] == ["a", "b"]
    assert [sample["value"] for sample in result["evidence"]] == [15, 25]
    assert "A future-dated sample was ignored" in result["warnings"]
    assert result["proposed_action"] == "block"


def test_rule_simulation_respects_hysteresis_disabled_and_expiry():
    now = datetime.now(timezone.utc)
    sample = [{"metric": "temperature", "value": 18, "sampled_at": now}]

    result = simulate_safety_rule(
        _rule(hysteresis=3),
        sample,
        now=now,
        previously_active=True,
    )
    assert result["decision"] == "trigger"

    disabled = simulate_safety_rule(
        _rule(enabled=False),
        sample,
        now=now,
    )
    assert disabled["decision"] == "disabled"

    expired = simulate_safety_rule(
        _rule(expires_at=now - timedelta(seconds=1)),
        sample,
        now=now,
    )
    assert expired["decision"] == "expired"


def test_command_parameters_require_configured_finite_bounds():
    bounded_device = SimpleNamespace(
        automation_policy={
            "operating_bounds": {
                "flow": {"min": 0, "max": 100},
                "mode": {"allowed_values": ["eco", "normal"]},
            }
        }
    )

    assert command_parameters_block_reason(bounded_device, {"flow": 0}) is None
    assert command_parameters_block_reason(bounded_device, {"mode": "eco"}) is None
    assert command_parameters_block_reason(bounded_device, {"flow": 101})[0] == "bounds"
    assert command_parameters_block_reason(bounded_device, {"flow": float("nan")})[0] == "bounds"
    assert command_parameters_block_reason(bounded_device, {"unknown": 1})[0] == "bounds"
    assert command_parameters_block_reason(SimpleNamespace(), {"flow": 1})[0] == "bounds"
    assert command_parameters_block_reason(
        SimpleNamespace(automation_policy={
            "operating_bounds": {"flow": {"min": 0, "max": 10**1000}}
        }),
        {"flow": 1},
    )[0] == "bounds"


def test_command_rate_limit_is_persisted_and_stop_bypasses_it(test_db):
    with test_db() as db:
        tenant = Tenant(name="Command rate-limit tenant")
        db.add(tenant)
        db.flush()
        device = DigitalTwinDevice(
            tenant_id=tenant.id,
            device_id="rate-limited-pump",
            name="Rate-limited pump",
            kind="actuator",
            device_type="pump",
        )
        db.add(device)
        db.commit()
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        assert reserve_command_slot(db, device, tenant.id, "start", now=now) is None
        blocked = reserve_command_slot(
            db,
            device,
            tenant.id,
            "start",
            now=now + timedelta(milliseconds=500),
        )
        assert blocked[0] == "rate_limit"
        assert reserve_command_slot(
            db,
            device,
            tenant.id,
            "stop",
            now=now + timedelta(milliseconds=500),
        ) is None
        assert reserve_command_slot(
            db,
            device,
            tenant.id,
            "start",
            now=now + timedelta(seconds=1),
        ) is None


def test_confirmation_is_required_until_commissioning_or_for_policy_gated_commands():
    assert not command_requires_confirmation(
        SimpleNamespace(
            adapter_type="simulation",
            commissioned=True,
            automation_policy={},
        ),
        "start",
    )
    assert command_requires_confirmation(
        SimpleNamespace(
            adapter_type="arduino_gateway",
            commissioned=True,
            automation_policy={},
        ),
        "start",
    )
    assert command_requires_confirmation(
        SimpleNamespace(adapter_type="simulation", automation_policy={}),
        "start",
    )
    assert command_requires_confirmation(
        SimpleNamespace(
            adapter_type="simulation",
            commissioned=True,
            automation_policy={"require_operator_confirmation": True},
        ),
        "start",
    )
    assert not command_requires_confirmation(
        SimpleNamespace(
            adapter_type="arduino_gateway",
            commissioned=False,
            automation_policy={},
        ),
        "stop",
    )


def test_uncommissioned_twin_requires_confirmation_and_cannot_self_commission(
    client, test_db, monkeypatch
):
    monkeypatch.setattr("backend.routers.digital_twin.SessionLocal", test_db)
    headers = {"Authorization": "Bearer test-token"}
    created = client.post(
        "/api/v1/digital-twin/devices",
        headers=headers,
        json={
            "device_id": "phase8-uncommissioned-actuator",
            "name": "Uncommissioned actuator",
            "kind": "actuator",
            "device_type": "pump",
            "control_mode": "manual",
            "commissioned": True,
        },
    )
    assert created.status_code == 200, created.text
    device = created.json()
    assert device["commissioned"] is False

    blocked = client.post(
        f"/api/v1/digital-twin/devices/{device['id']}/control",
        headers=headers,
        json={"command": "start"},
    )
    assert blocked.status_code == 428

    confirmed = client.post(
        f"/api/v1/digital-twin/devices/{device['id']}/control",
        headers=headers,
        json={"command": "start", "confirmed": True},
    )
    assert confirmed.status_code == 200, confirmed.text

    with test_db() as db:
        audit = db.query(AuditLog).filter_by(
            event_type="device_command_blocked",
            entity_id=device["device_id"],
        ).one()
        assert audit.details["confirmation_required"] is True
        assert audit.details["operator_confirmed"] is False
        assert audit.details["command_id"]
        assert audit.details["acknowledgment"]["status"] == "not_dispatched"


def test_rule_create_update_versions_and_simulation_does_not_write_events(client, test_db):
    headers = {"Authorization": "Bearer test-token"}
    created = client.post(
        "/api/v1/safety/rules",
        headers=headers,
        json={
            "name": "High temperature",
            "sensor_type": "temperature",
            "metric": "temperature",
            "operator": "gt",
            "threshold": 20,
            "aggregation": "latest",
        },
    )
    assert created.status_code == 200, created.text
    rule = created.json()
    assert rule["version"] == 1
    assert rule["owner_user_id"] == 1

    updated = client.put(
        f"/api/v1/safety/rules/{rule['id']}",
        headers=headers,
        json={
            "expected_version": 1,
            "threshold": 25,
            "effective_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    assert updated.json()["threshold"] == 25

    stale = client.put(
        f"/api/v1/safety/rules/{rule['id']}",
        headers=headers,
        json={"expected_version": 1, "threshold": 30},
    )
    assert stale.status_code == 409

    now = datetime.now(timezone.utc)
    simulated = client.post(
        f"/api/v1/safety/rules/{rule['id']}/simulate",
        headers=headers,
        json={
            "now": now.isoformat(),
            "samples": [
                {
                    "metric": "temperature",
                    "value": 26,
                    "sampled_at": now.isoformat(),
                    "input_reference": "telemetry-1",
                }
            ],
        },
    )
    assert simulated.status_code == 200, simulated.text
    assert simulated.json()["decision"] == "trigger"
    assert simulated.json()["input_references"] == ["telemetry-1"]
    assert simulated.json()["side_effects"] == []

    with test_db() as db:
        assert db.query(SafetyEvent).count() == 0


def test_rule_simulation_is_tenant_scoped(client):
    created = client.post(
        "/api/v1/safety/rules",
        headers={"Authorization": "Bearer test-token"},
        json={
            "name": "Tenant rule",
            "sensor_type": "temperature",
            "metric": "temperature",
            "operator": "gt",
            "threshold": 20,
        },
    )
    assert created.status_code == 200, created.text

    import jwt
    from backend.config import settings

    token = jwt.encode(
        {"sub": "other@example.com", "tenant_id": 2, "role": "admin"},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    other_tenant_headers = {"Authorization": f"Bearer {token}"}
    response = client.post(
        f"/api/v1/safety/rules/{created.json()['id']}/simulate",
        headers=other_tenant_headers,
        json={"samples": []},
    )
    assert response.status_code == 404


def test_canonical_telemetry_rule_blocks_automation_and_deduplicates_transitions(test_db):
    with test_db() as db:
        tenant = Tenant(name="Phase 8 safety rule tenant")
        db.add(tenant)
        db.flush()
        sensor = DigitalTwinDevice(
            tenant_id=tenant.id,
            device_id="phase8-temperature",
            name="Temperature sensor",
            kind="sensor",
            device_type="temperature",
            state={"value": 20.0},
        )
        actuator = DigitalTwinDevice(
            tenant_id=tenant.id,
            device_id="phase8-heater",
            name="Heater relay",
            kind="actuator",
            device_type="heater",
            automation_policy={
                "source_device_id": "phase8-temperature",
                "direction": "above",
                "threshold": 25,
                "on_command": "on",
                "off_command": "off",
            },
            state={"command": "off", "output": "idle"},
        )
        rule = _rule(
            tenant_id=tenant.id,
            name="Temperature safety limit",
            sensor_type="temperature",
            metric="temperature",
            operator="gt",
            threshold=30,
            aggregation="latest",
            window_seconds=60,
            severity="critical",
            source="sensor",
            version=1,
        )
        from backend.models.safety import SafetyRule

        rule = SafetyRule(**vars(rule))
        db.add_all([sensor, actuator, rule])
        db.commit()
        sampled_at = datetime.now(timezone.utc) - timedelta(seconds=2)

        ingest_sensor_sample(db, sensor, 35, "C", sampled_at)
        db.refresh(actuator)
        assert actuator.state["command"] == "stop"
        assert actuator.state["output"] == "idle"
        assert "violated" in actuator.state["command_blocked_reason"]
        assert len(sensor.state["safety_rule_state"]) == 1

        ingest_sensor_sample(db, sensor, 35, "C", sampled_at)
        assert db.query(SafetyEvent).filter_by(
            tenant_id=tenant.id, rule_id=rule.id, decision="trigger"
        ).count() == 1
        assert db.query(AuditLog).filter_by(
            tenant_id=tenant.id,
            event_type="digital_twin.safety_rule_triggered",
        ).count() == 1

        ingest_sensor_sample(db, sensor, 20, "C", sampled_at + timedelta(seconds=1))
        assert "safety_rule_state" not in sensor.state
        assert [event.decision for event in db.query(SafetyEvent).filter_by(
            tenant_id=tenant.id,
            rule_id=rule.id,
        ).order_by(SafetyEvent.id).all()] == ["trigger", "clear"]
        assert db.query(AuditLog).filter_by(
            tenant_id=tenant.id,
            event_type="digital_twin.safety_rule_cleared",
        ).count() == 1


def test_stale_canonical_telemetry_does_not_trigger_rules_or_automation(test_db):
    with test_db() as db:
        tenant = Tenant(name="Phase 8 stale telemetry tenant")
        db.add(tenant)
        db.flush()
        sensor = DigitalTwinDevice(
            tenant_id=tenant.id,
            device_id="phase8-stale-temperature",
            name="Stale temperature sensor",
            kind="sensor",
            device_type="temperature",
            state={"value": 20.0},
        )
        actuator = DigitalTwinDevice(
            tenant_id=tenant.id,
            device_id="phase8-stale-heater",
            name="Stale source heater",
            kind="actuator",
            device_type="heater",
            automation_policy={
                "source_device_id": "phase8-stale-temperature",
                "direction": "above",
                "threshold": 25,
                "on_command": "on",
                "off_command": "off",
            },
            state={"command": "off", "output": "idle"},
        )
        from backend.models.safety import SafetyRule

        rule = SafetyRule(
            tenant_id=tenant.id,
            name="Stale temperature safety limit",
            sensor_type="temperature",
            metric="temperature",
            operator="gt",
            threshold=30,
            enabled=True,
            source="sensor",
            window_seconds=30,
        )
        db.add_all([sensor, actuator, rule])
        db.commit()

        ingest_sensor_sample(
            db,
            sensor,
            35,
            "C",
            datetime.now(timezone.utc) - timedelta(minutes=10),
        )
        db.refresh(actuator)
        assert actuator.state["output"] == "idle"
        assert actuator.state["automation"]["blocked_reason"] == "source_telemetry_stale_or_invalid"
        assert db.query(SafetyEvent).filter_by(
            tenant_id=tenant.id, rule_id=rule.id
        ).count() == 0


def test_twin_recommendations_expose_evidence_and_uncalibrated_confidence():
    sampled_at = datetime.now(timezone.utc) - timedelta(seconds=20)
    device = DigitalTwinDevice(
        id=23,
        tenant_id=5,
        device_id="recommendation-temperature",
        name="Canopy temperature",
        kind="sensor",
        device_type="temperature",
        state={
            "value": 39.0,
            "unit": "C",
            "reading_status": "critical",
            "sampled_at": sampled_at.isoformat(),
        },
        last_updated=sampled_at,
    )

    recommendation_sets = [
        build_predictive_recommendations([device]),
        build_optimization_recommendations([device]),
        build_adaptation_recommendations([device]),
    ]
    recommendations = [
        item
        for items in recommendation_sets
        for item in items
        if item.get("source_device_id") == device.device_id
    ]
    assert recommendations
    for recommendation in recommendations:
        assert recommendation["confidence"] is None
        assert recommendation["confidence_status"] == "not_calibrated"
        assert recommendation["engine"]["kind"] == "deterministic_heuristic"
        assert recommendation["evidence"][0]["value"] == 39.0
        assert recommendation["evidence"][0]["unit"] == "C"
        assert recommendation["evidence"][0]["sampled_at"] == sampled_at.isoformat()
        assert recommendation["evidence"][0]["input_reference"]
        assert recommendation["data_window"]["sample_count"] == 1
        assert recommendation["limitations"]
        assert recommendation["warnings"] == []


def test_twin_recommendations_warn_when_source_sample_is_stale_or_missing():
    stale_device = DigitalTwinDevice(
        id=24,
        tenant_id=5,
        device_id="stale-recommendation-temperature",
        name="Stale canopy temperature",
        kind="sensor",
        device_type="temperature",
        state={"value": 39.0, "unit": "C", "reading_status": "critical"},
    )

    recommendation = build_predictive_recommendations([stale_device])[0]
    assert recommendation["confidence"] is None
    assert recommendation["data_window"]["sample_count"] == 0
    assert "The source sample has no valid timestamp." in recommendation["warnings"]
    assert recommendation["evidence"][0]["input_reference"]


def test_twin_recommendation_is_reproducible_from_recorded_evidence():
    sampled_at = datetime(2026, 11, 12, 12, 0, tzinfo=timezone.utc)
    evidence_state = {
        "value": 39.0,
        "unit": "C",
        "reading_status": "critical",
        "sampled_at": sampled_at.isoformat(),
    }

    def recommendation_for(state):
        device = DigitalTwinDevice(
            id=25,
            tenant_id=5,
            device_id="replayable-temperature",
            name="Replayable temperature",
            kind="sensor",
            device_type="temperature",
            state=state,
            last_updated=sampled_at,
        )
        return build_predictive_recommendations([device])[0]

    original = recommendation_for(evidence_state)
    replayed = recommendation_for(dict(evidence_state))
    changed = recommendation_for({**evidence_state, "value": 40.0})

    assert replayed["recommendation_id"] == original["recommendation_id"]
    assert replayed["evidence"] == original["evidence"]
    assert changed["recommendation_id"] != original["recommendation_id"]


def test_recommendation_feedback_is_consent_aware_correctable_and_deletable(
    client, test_db, monkeypatch
):
    monkeypatch.setattr("backend.routers.digital_twin.SessionLocal", test_db)
    db = test_db()
    db.add(DigitalTwinDevice(
        tenant_id=1,
        device_id="feedback-temperature",
        name="Feedback temperature",
        kind="sensor",
        device_type="temperature",
        control_mode="manual",
        state={
            "value": 39.0,
            "unit": "C",
            "reading_status": "critical",
            "sampled_at": datetime.now(timezone.utc).isoformat(),
        },
    ))
    db.commit()
    db.close()
    headers = {"Authorization": "Bearer test-token"}

    health = client.get("/api/v1/digital-twin/health", headers=headers)
    assert health.status_code == 200, health.text
    recommendation = health.json()["recommendations"][0]
    recommendation_id = recommendation["recommendation_id"]

    submitted = client.post(
        f"/api/v1/digital-twin/recommendations/{recommendation_id}/feedback",
        headers=headers,
        json={"action": "accept"},
    )
    assert submitted.status_code == 200, submitted.text
    original = submitted.json()
    assert original["consent_to_evaluation"] is False

    db = test_db()
    stored_original = db.query(RecommendationFeedback).filter_by(id=original["id"]).one()
    assert stored_original.evidence_references
    assert stored_original.recommendation_snapshot is None
    db.close()

    corrected = client.post(
        f"/api/v1/digital-twin/recommendations/{recommendation_id}/feedback",
        headers=headers,
        json={
            "action": "reject",
            "consent_to_evaluation": True,
            "correction_of_id": original["id"],
        },
    )
    assert corrected.status_code == 200, corrected.text
    correction = corrected.json()
    assert correction["correction_of_id"] == original["id"]

    db = test_db()
    stored_original = db.query(RecommendationFeedback).filter_by(id=original["id"]).one()
    stored_correction = db.query(RecommendationFeedback).filter_by(id=correction["id"]).one()
    assert stored_original.consent_to_evaluation is False
    assert stored_original.recommendation_snapshot is None
    assert stored_correction.consent_to_evaluation is True
    assert stored_correction.recommendation_snapshot["evidence"]
    db.close()

    listed = client.get("/api/v1/digital-twin/recommendations/feedback", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["feedback"][recommendation_id]["action"] == "reject"

    deleted = client.delete(
        f"/api/v1/digital-twin/recommendations/feedback/{correction['id']}",
        headers=headers,
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted_record_count"] == 2
    listed = client.get("/api/v1/digital-twin/recommendations/feedback", headers=headers)
    assert listed.status_code == 200, listed.text
    assert recommendation_id not in listed.json()["feedback"]


@pytest.mark.parametrize(
    ("operator", "value", "expected"),
    [
        ("gt", 11, True),
        ("gte", 10, True),
        ("lt", 9, True),
        ("lte", 10, True),
        ("eq", 10, True),
        ("neq", 11, True),
    ],
)
def test_rule_simulation_supports_comparison_operators(operator, value, expected):
    now = datetime.now(timezone.utc)
    result = simulate_safety_rule(
        _rule(operator=operator, threshold=10),
        [{"metric": "temperature", "value": value, "sampled_at": now}],
        now=now,
    )
    assert result["matched"] is expected
