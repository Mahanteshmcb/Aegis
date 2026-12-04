"""Pure evaluation for persisted, dry-run safety rules."""
from datetime import datetime, timedelta, timezone
import math
from typing import Any, Mapping, Sequence


SUPPORTED_OPERATORS = {"gt", "gte", "lt", "lte", "eq", "neq"}
SUPPORTED_AGGREGATIONS = {"latest", "average", "minimum", "maximum"}
DEFAULT_MAX_SAMPLE_AGE_SECONDS = 300


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _condition(operator: str, value: float, threshold: float) -> bool:
    if operator == "gt":
        return value > threshold
    if operator == "gte":
        return value >= threshold
    if operator == "lt":
        return value < threshold
    if operator == "lte":
        return value <= threshold
    if operator == "eq":
        return value == threshold
    if operator == "neq":
        return value != threshold
    raise ValueError(f"Unsupported safety rule operator: {operator}")


def simulate_safety_rule(
    rule: Any,
    samples: Sequence[Mapping[str, Any]],
    *,
    now: datetime,
    previously_active: bool = False,
) -> dict[str, Any]:
    """Evaluate a sample window without persisting state or executing an action."""
    if rule.operator not in SUPPORTED_OPERATORS:
        raise ValueError(f"Unsupported safety rule operator: {rule.operator}")
    if rule.aggregation not in SUPPORTED_AGGREGATIONS:
        raise ValueError(f"Unsupported safety rule aggregation: {rule.aggregation}")

    current_time = _utc(now)
    warnings: list[str] = []
    if not rule.enabled:
        return {
            "eligible": False,
            "matched": False,
            "decision": "disabled",
            "observed_value": None,
            "sample_count": 0,
            "input_references": [],
            "evidence": [],
            "warnings": ["Rule is disabled"],
            "proposed_action": rule.action_type,
        }
    if rule.effective_at and current_time < _utc(rule.effective_at):
        return {
            "eligible": False,
            "matched": False,
            "decision": "not_yet_effective",
            "observed_value": None,
            "sample_count": 0,
            "input_references": [],
            "evidence": [],
            "warnings": ["Rule is not yet effective"],
            "proposed_action": rule.action_type,
        }
    if rule.expires_at and current_time >= _utc(rule.expires_at):
        return {
            "eligible": False,
            "matched": False,
            "decision": "expired",
            "observed_value": None,
            "sample_count": 0,
            "input_references": [],
            "evidence": [],
            "warnings": ["Rule has expired"],
            "proposed_action": rule.action_type,
        }

    lower_bound = current_time - timedelta(
        seconds=rule.window_seconds or DEFAULT_MAX_SAMPLE_AGE_SECONDS
    )
    accepted: list[tuple[datetime, float, str | None]] = []
    for sample in samples:
        if sample.get("metric") != rule.metric:
            continue
        sensor_type = sample.get("sensor_type")
        if sensor_type and rule.sensor_type.casefold() != str(sensor_type).casefold():
            continue
        sampled_at = sample.get("sampled_at")
        if not isinstance(sampled_at, datetime):
            warnings.append("A sample has no valid sampled_at timestamp")
            continue
        sample_time = _utc(sampled_at)
        if sample_time > current_time:
            warnings.append("A future-dated sample was ignored")
            continue
        if sample_time < lower_bound:
            continue
        value = sample.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            warnings.append("A non-finite or non-numeric sample was ignored")
            continue
        reference = sample.get("input_reference")
        accepted.append((sample_time, float(value), str(reference) if reference else None))

    accepted.sort(key=lambda entry: entry[0])
    if not accepted:
        warnings.append("No matching, fresh samples are available")
        return {
            "eligible": True,
            "matched": False,
            "decision": "insufficient_data",
            "observed_value": None,
            "sample_count": 0,
            "input_references": [],
            "evidence": [],
            "warnings": warnings,
            "proposed_action": rule.action_type,
        }

    values = [entry[1] for entry in accepted]
    if rule.aggregation == "latest":
        observed_value = values[-1]
        selected = [accepted[-1]]
    elif rule.aggregation == "average":
        observed_value = sum(values) / len(values)
        selected = accepted
    elif rule.aggregation == "minimum":
        observed_value = min(values)
        selected = [entry for entry in accepted if entry[1] == observed_value]
    else:
        observed_value = max(values)
        selected = [entry for entry in accepted if entry[1] == observed_value]

    threshold = float(rule.threshold)
    hysteresis = float(rule.hysteresis or 0)
    if previously_active and hysteresis > 0 and rule.operator in {"gt", "gte"}:
        matched = observed_value > threshold - hysteresis
    elif previously_active and hysteresis > 0 and rule.operator in {"lt", "lte"}:
        matched = observed_value < threshold + hysteresis
    else:
        matched = _condition(rule.operator, observed_value, threshold)

    return {
        "eligible": True,
        "matched": matched,
        "decision": "trigger" if matched else "clear",
        "observed_value": observed_value,
        "threshold": threshold,
        "operator": rule.operator,
        "aggregation": rule.aggregation,
        "window_seconds": rule.window_seconds,
        "sample_count": len(accepted),
        "input_references": [entry[2] for entry in selected if entry[2]],
        "evidence": [
            {
                "metric": rule.metric,
                "sampled_at": sampled_at.isoformat(),
                "value": value,
                "input_reference": reference,
            }
            for sampled_at, value, reference in selected
        ],
        "warnings": warnings,
        "proposed_action": rule.action_type,
        "cooldown_seconds": rule.cooldown_seconds,
        "rule_version": rule.version,
    }
