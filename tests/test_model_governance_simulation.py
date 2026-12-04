import numpy as np
import pytest

from ai.model_governance import (
    SimulationModelRegistry,
    assess_simulated_drift,
    evaluate_soil_health_simulation,
)
from ai.soil_health_prediction import SoilHealthPredictionEngine


def test_synthetic_dataset_seed_is_reproducible():
    engine = SoilHealthPredictionEngine()

    first = engine.generate_synthetic_dataset(samples_per_condition=12, seed=41)
    repeat = engine.generate_synthetic_dataset(samples_per_condition=12, seed=41)
    different = engine.generate_synthetic_dataset(samples_per_condition=12, seed=42)

    assert np.array_equal(first[0], repeat[0])
    assert np.array_equal(first[1], repeat[1])
    assert not np.array_equal(first[0], different[0])


def test_soil_heuristic_simulation_evaluation_is_reproducible_and_gated():
    first = evaluate_soil_health_simulation(
        seed=41,
        samples_per_condition=30,
    )
    repeat = evaluate_soil_health_simulation(
        seed=41,
        samples_per_condition=30,
    )

    assert first == repeat
    assert first["dataset"]["kind"] == "synthetic_simulation_only"
    assert first["dataset"]["split"] == "leave_one_condition_out"
    assert first["metrics"]["mae"] <= first["acceptance"]["maximum_mae"]
    assert first["metrics"]["mae"] < first["metrics"]["mean_baseline_mae"]
    assert first["acceptance"]["passed"] is True
    assert "not field accuracy" in first["limitations"][0]


def test_simulation_registry_requires_review_and_emergency_enable(tmp_path):
    registry = SimulationModelRegistry(tmp_path / "model-registry.json")
    version_one = evaluate_soil_health_simulation(
        seed=41,
        samples_per_condition=30,
        model_version="soil-heuristic-v1",
    )
    digest_one = version_one["candidate"]["artifact_sha256"]
    registry.register_candidate("soil-heuristic-v1", digest_one, version_one)
    registry.promote("soil-heuristic-v1", reviewer="operator-1")

    assert registry.active_version() is None
    registry.set_enabled(True, reviewer="operator-1", reason="simulation review")
    assert registry.active_version() == "soil-heuristic-v1"

    version_two = evaluate_soil_health_simulation(
        seed=42,
        samples_per_condition=30,
        model_version="soil-heuristic-v2",
    )
    digest_two = version_two["candidate"]["artifact_sha256"]
    registry.register_candidate("soil-heuristic-v2", digest_two, version_two)
    registry.promote("soil-heuristic-v2", reviewer="operator-2")
    assert registry.active_version() is None

    assert registry.rollback(reviewer="operator-2") == "soil-heuristic-v1"
    assert registry.active_version() is None
    registry.set_enabled(True, reviewer="operator-2", reason="rollback verified")
    registry.set_enabled(False, reviewer="operator-2", reason="emergency disable test")
    assert registry.active_version() is None

    persisted = SimulationModelRegistry(tmp_path / "model-registry.json")
    assert persisted.state["active_version"] == "soil-heuristic-v1"
    assert persisted.state["enabled"] is False
    assert persisted.state["events"][-1]["event"] == "emergency_disabled"


def test_failed_simulated_evaluation_cannot_be_promoted(tmp_path):
    registry = SimulationModelRegistry(tmp_path / "model-registry.json")
    report = evaluate_soil_health_simulation(
        seed=41,
        samples_per_condition=30,
        model_version="failed-candidate",
    )
    report["acceptance"]["passed"] = False
    registry.register_candidate(
        "failed-candidate",
        report["candidate"]["artifact_sha256"],
        report,
    )

    with pytest.raises(ValueError, match="Only candidates"):
        registry.promote("failed-candidate", reviewer="operator-1")


def test_drift_threshold_and_invalid_metrics():
    within = assess_simulated_drift(0.10, 0.12)
    drift = assess_simulated_drift(0.10, 0.126)

    assert within["status"] == "within_threshold"
    assert drift["status"] == "drift"
    with pytest.raises(ValueError, match="finite"):
        assess_simulated_drift(float("nan"), 0.12)
