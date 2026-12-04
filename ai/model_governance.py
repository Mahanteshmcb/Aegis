"""Simulation-only model evaluation and promotion controls."""
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
from typing import Any
from datetime import datetime, timezone

import numpy as np

from ai.soil_health_prediction import SoilHealthPredictionEngine


SOIL_HEURISTIC_VERSION = "aegis-soil-heuristic-v1"
MAX_SIMULATION_MAE = 0.20
DRIFT_RELATIVE_INCREASE = 0.25


def evaluate_soil_health_simulation(
    seed: int = 20261112,
    samples_per_condition: int = 100,
    model_version: str = SOIL_HEURISTIC_VERSION,
) -> dict[str, Any]:
    """Evaluate the deterministic soil heuristic on a seeded synthetic holdout."""
    engine = SoilHealthPredictionEngine()
    features, labels = engine.generate_synthetic_dataset(
        samples_per_condition=samples_per_condition,
        seed=seed,
    )
    conditions = np.unique(labels, axis=0)
    if len(conditions) < 2:
        raise ValueError("Simulation evaluation requires at least two soil conditions")

    predictions = []
    truths = []
    baselines = []
    for condition in conditions:
        validation_mask = np.all(labels == condition, axis=1)
        training_mask = ~validation_mask
        if not validation_mask.any() or not training_mask.any():
            raise ValueError("Simulation split produced an empty training or holdout fold")
        for sample in features[validation_mask]:
            result = engine.predict_npk(sample)
            predictions.append([
                result["nitrogen"],
                result["phosphorus"],
                result["potassium"],
            ])
        fold_truth = labels[validation_mask]
        truths.extend(fold_truth.tolist())
        baselines.extend(
            np.broadcast_to(labels[training_mask].mean(axis=0), fold_truth.shape).tolist()
        )

    predicted = np.asarray(predictions, dtype=np.float64)
    truth = np.asarray(truths, dtype=np.float64)
    baseline = np.asarray(baselines, dtype=np.float64)
    error = predicted - truth
    mae = float(np.abs(error).mean())
    baseline_mae = float(np.abs(baseline - truth).mean())
    rmse = float(np.sqrt(np.square(error).mean()))
    per_nutrient_mae = {
        nutrient: float(np.abs(error[:, index]).mean())
        for index, nutrient in enumerate(engine.NUTRIENTS)
    }
    passed = mae <= MAX_SIMULATION_MAE and mae < baseline_mae
    return {
        "schema_version": 1,
        "dataset": {
            "kind": "synthetic_simulation_only",
            "generator": "soil_health_prediction.synthetic_v1",
            "seed": seed,
            "samples": len(features),
            "split": "leave_one_condition_out",
            "folds": len(conditions),
            "training_samples_per_fold": len(features) - samples_per_condition,
            "validation_samples": len(features),
        },
        "candidate": {
            "name": "soil_health_heuristic",
            "version": model_version,
            "kind": "deterministic_heuristic",
            "artifact_sha256": hashlib.sha256(
                (
                    model_version
                    + "\n"
                    + inspect.getsource(SoilHealthPredictionEngine)
                ).encode()
            ).hexdigest(),
        },
        "metrics": {
            "mae": mae,
            "rmse": rmse,
            "mean_baseline_mae": baseline_mae,
            "per_nutrient_mae": per_nutrient_mae,
        },
        "acceptance": {
            "policy": "synthetic-soil-v1",
            "maximum_mae": MAX_SIMULATION_MAE,
            "must_beat_mean_baseline": True,
            "passed": passed,
        },
        "limitations": [
            "Synthetic data validates the evaluation workflow, not field accuracy.",
            "This heuristic is not trained, calibrated, or eligible for physical control.",
        ],
    }


def assess_simulated_drift(
    reference_mae: float,
    current_mae: float,
    max_relative_increase: float = DRIFT_RELATIVE_INCREASE,
) -> dict[str, Any]:
    """Compare labeled simulation batches without treating them as field data."""
    values = (reference_mae, current_mae, max_relative_increase)
    if any(not math.isfinite(value) for value in values):
        raise ValueError("Drift metrics and threshold must be finite")
    if reference_mae < 0 or current_mae < 0 or max_relative_increase < 0:
        raise ValueError("Drift metrics and threshold cannot be negative")
    drifted = (
        current_mae > 0
        if reference_mae == 0
        else current_mae > reference_mae * (1 + max_relative_increase)
    )
    return {
        "status": "drift" if drifted else "within_threshold",
        "reference_mae": reference_mae,
        "current_mae": current_mae,
        "max_relative_increase": max_relative_increase,
    }


class SimulationModelRegistry:
    """Persist reviewed simulation candidates; never load or execute artifacts."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.state = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {
                "schema_version": 1,
                "simulation_only": True,
                "enabled": False,
                "active_version": None,
                "previous_versions": [],
                "candidates": {},
                "events": [],
            }
        with self.path.open("r", encoding="utf-8") as registry_file:
            state = json.load(registry_file)
        if state.get("schema_version") != 1 or state.get("simulation_only") is not True:
            raise ValueError("Unsupported or non-simulation model registry")
        return state

    def register_candidate(
        self,
        version: str,
        artifact_sha256: str,
        evaluation: dict[str, Any],
    ) -> None:
        if not version.strip():
            raise ValueError("Model version is required")
        if len(artifact_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in artifact_sha256
        ):
            raise ValueError("Model artifact must have a lowercase SHA-256 digest")
        if evaluation.get("dataset", {}).get("kind") != "synthetic_simulation_only":
            raise ValueError("Simulation registry accepts only synthetic evaluations")
        if evaluation.get("candidate", {}).get("version") != version:
            raise ValueError("Evaluation version does not match the candidate version")
        if evaluation.get("candidate", {}).get("artifact_sha256") != artifact_sha256:
            raise ValueError("Evaluation artifact digest does not match the candidate")
        if version in self.state["candidates"]:
            raise ValueError(f"Model version {version!r} is already registered")
        self.state["candidates"][version] = {
            "artifact_sha256": artifact_sha256,
            "evaluation": evaluation,
            "status": "candidate",
        }
        self._save()

    def promote(self, version: str, reviewer: str) -> None:
        candidate = self._candidate(version)
        if not _simulation_evaluation_passed(candidate["evaluation"]):
            raise ValueError("Only candidates that pass the evaluation policy may be promoted")
        if not reviewer.strip():
            raise ValueError("A reviewer identity is required for promotion")
        current = self.state["active_version"]
        if current and current != version:
            self.state["previous_versions"].append(current)
            self.state["candidates"][current]["status"] = "rollback_available"
        candidate["status"] = "promoted"
        candidate["reviewed_by"] = reviewer
        self.state["active_version"] = version
        self.state["enabled"] = False
        self._event("promoted_disabled", version, reviewer)
        self._save()

    def rollback(self, reviewer: str) -> str:
        if not reviewer.strip():
            raise ValueError("A reviewer identity is required for rollback")
        if not self.state["previous_versions"]:
            raise ValueError("No previous promoted model is available for rollback")
        current = self.state["active_version"]
        previous = self.state["previous_versions"].pop()
        if current:
            self.state["candidates"][current]["status"] = "rollback_available"
        self.state["candidates"][previous]["status"] = "promoted"
        self.state["active_version"] = previous
        self.state["enabled"] = False
        self._event("rolled_back_disabled", previous, reviewer)
        self._save()
        return previous

    def set_enabled(self, enabled: bool, reviewer: str, reason: str) -> None:
        if not reviewer.strip() or not reason.strip():
            raise ValueError("Reviewer identity and switch reason are required")
        if enabled and self.state["active_version"] is None:
            raise ValueError("No promoted simulation model is available")
        self.state["enabled"] = enabled
        self._event("enabled" if enabled else "emergency_disabled", self.state["active_version"], reviewer, reason)
        self._save()

    def active_version(self) -> str | None:
        if not self.state["enabled"]:
            return None
        return self.state["active_version"]

    def _candidate(self, version: str) -> dict[str, Any]:
        candidate = self.state["candidates"].get(version)
        if candidate is None:
            raise ValueError(f"Model version {version!r} is not registered")
        return candidate

    def _event(
        self,
        event: str,
        version: str | None,
        reviewer: str,
        reason: str | None = None,
    ) -> None:
        self.state["events"].append({
            "event": event,
            "version": version,
            "reviewer": reviewer,
            "reason": reason,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = self.path.with_suffix(self.path.suffix + ".tmp")
        with temporary_path.open("w", encoding="utf-8") as registry_file:
            json.dump(self.state, registry_file, sort_keys=True, indent=2)
            registry_file.flush()
            os.fsync(registry_file.fileno())
        os.replace(temporary_path, self.path)


def _simulation_evaluation_passed(evaluation: dict[str, Any]) -> bool:
    if evaluation.get("dataset", {}).get("kind") != "synthetic_simulation_only":
        return False
    acceptance = evaluation.get("acceptance", {})
    if acceptance.get("policy") != "synthetic-soil-v1" or acceptance.get("passed") is not True:
        return False
    try:
        mae = float(evaluation["metrics"]["mae"])
        baseline_mae = float(evaluation["metrics"]["mean_baseline_mae"])
        maximum_mae = float(acceptance["maximum_mae"])
    except (KeyError, TypeError, ValueError):
        return False
    if not all(math.isfinite(value) for value in (mae, baseline_mae, maximum_mae)):
        return False
    return 0 <= mae <= maximum_mae <= MAX_SIMULATION_MAE and mae < baseline_mae
