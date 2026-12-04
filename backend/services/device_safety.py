"""Shared command policy for tenant-owned devices."""
from datetime import datetime, timedelta, timezone
import math
from collections.abc import Mapping
from sqlalchemy import or_

from backend.services.automation_scheduler import check_safety_for_tenant


DEVICE_COMMAND_STALE_AFTER = timedelta(minutes=5)
DEVICE_COMMAND_MIN_INTERVAL = timedelta(seconds=1)
DEVICE_CONTROL_COMMANDS = frozenset({
    "on", "off", "start", "stop", "open", "close", "enable", "disable", "reset",
    "set_setpoint",
})


def command_block_reason(
    db,
    device,
    tenant_id: int,
    allowed_control_modes: set[str] | None = None,
    now: datetime | None = None,
    safety_result: tuple[bool, str, int | None] | None = None,
    command: str | None = None,
    parameters: Mapping[str, object] | None = None,
) -> tuple[str, str] | None:
    """Return a categorized reason when a command must not be applied."""
    if device.tenant_id != tenant_id:
        return "tenant", "Device does not belong to this tenant"
    if str(getattr(device, "status", "")).lower() != "online":
        return "availability", "Cannot control an offline device"
    if getattr(device, "interlocked", False):
        interlock_reason = getattr(device, "interlock_reason", None)
        reason = f": {interlock_reason}" if interlock_reason else ""
        return "interlock", f"Device interlock is active{reason}"

    last_updated = getattr(device, "last_updated", None) or getattr(device, "last_seen", None)
    if last_updated is None:
        return "freshness", "Cannot control a device with unknown data freshness"
    current_time = now or datetime.now(timezone.utc)
    if last_updated.tzinfo is None:
        last_updated = last_updated.replace(tzinfo=timezone.utc)
    else:
        last_updated = last_updated.astimezone(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    else:
        current_time = current_time.astimezone(timezone.utc)
    if current_time - last_updated >= DEVICE_COMMAND_STALE_AFTER:
        return "freshness", "Cannot control a device with stale data"

    blocked, reason, _ = safety_result or check_safety_for_tenant(db, tenant_id)
    if blocked:
        return "safety", f"Command blocked by safety: {reason}"
    normalized_command = command.strip().lower() if command is not None else None
    if normalized_command is not None and normalized_command not in DEVICE_CONTROL_COMMANDS:
        return "command", "Unsupported device command"
    if normalized_command == "set_setpoint" and (
        not isinstance(parameters, Mapping) or "setpoint" not in parameters
    ):
        return "bounds", "A setpoint parameter is required for this command"
    parameters_block = command_parameters_block_reason(device, parameters or {})
    if parameters_block:
        return parameters_block
    if allowed_control_modes and device.control_mode not in allowed_control_modes:
        if allowed_control_modes == {"manual"}:
            return (
                "authority",
                f"Manual commands require manual control mode; current mode is {device.control_mode!r}",
            )
        allowed = ", ".join(sorted(allowed_control_modes))
        return (
            "authority",
            f"Command requires {allowed} control mode; current mode is {device.control_mode!r}",
        )
    return None


def command_parameters_block_reason(
    device,
    parameters: Mapping[str, object],
) -> tuple[str, str] | None:
    """Require configured per-device bounds for every supplied parameter."""
    if not isinstance(parameters, Mapping):
        return "bounds", "Command parameters must be an object"
    if not parameters:
        return None
    policy = getattr(device, "automation_policy", None)
    capabilities = getattr(device, "capabilities", None)
    bounds = policy.get("operating_bounds") if isinstance(policy, dict) else None
    if not isinstance(bounds, dict) and isinstance(capabilities, dict):
        bounds = capabilities.get("operating_bounds")
    if not isinstance(bounds, dict):
        return "bounds", "Operating bounds are not configured for command parameters"

    for name, value in parameters.items():
        rule = bounds.get(name)
        if not isinstance(name, str) or not isinstance(rule, dict):
            return "bounds", f"No operating bounds are configured for parameter {name!r}"
        allowed_values = rule.get("allowed_values")
        if isinstance(allowed_values, list):
            if value not in allowed_values:
                return "bounds", f"Parameter {name!r} is outside its configured allowed values"
            continue

        if not _is_finite_number(value):
            return "bounds", f"Parameter {name!r} must be a finite number"
        minimum = rule.get("min")
        maximum = rule.get("max")
        if (
            (minimum is None and maximum is None)
            or (minimum is not None and not _is_finite_number(minimum))
            or (maximum is not None and not _is_finite_number(maximum))
            or (minimum is not None and maximum is not None and minimum > maximum)
        ):
            return "bounds", f"Operating bounds for parameter {name!r} are invalid"
        if minimum is not None and value < minimum:
            return "bounds", f"Parameter {name!r} is below its configured minimum"
        if maximum is not None and value > maximum:
            return "bounds", f"Parameter {name!r} exceeds its configured maximum"
    return None


def command_requires_confirmation(device, command: str) -> bool:
    if command.strip().lower() in {"stop", "off"}:
        return False
    if getattr(device, "commissioned", False) is not True:
        return True
    policy = getattr(device, "automation_policy", None)
    if isinstance(policy, dict) and policy.get("require_operator_confirmation") is True:
        return True
    return str(getattr(device, "adapter_type", "")).lower() != "simulation"


def command_audit_details(
    db,
    tenant_id: int,
    *,
    command_id: str,
    command: str,
    parameters: Mapping[str, object] | None = None,
    decision: str,
    category: str | None = None,
    reason: str | None = None,
    confirmation_required: bool = False,
    operator_confirmed: bool = False,
    acknowledgment: Mapping[str, object] | None = None,
    rule_id: int | None = None,
) -> dict:
    """Build consistent, evidence-linked metadata for command audit events."""
    details = {
        "command_id": command_id,
        "command": command,
        "parameter_names": sorted(parameters) if parameters is not None else [],
        "decision": decision,
        "confirmation_required": confirmation_required,
        "operator_confirmed": operator_confirmed,
        "input_references": [],
        "acknowledgment": dict(acknowledgment or {
            "status": "not_dispatched" if decision in {"blocked", "failed"} else "not_available"
        }),
    }
    if category is not None:
        details["block_category"] = category
    if reason is not None:
        details["block_reason"] = reason

    if category == "safety":
        from backend.models.safety import SafetyEvent, SafetyRule

        if rule_id is None:
            blocked, _, rule_id = check_safety_for_tenant(db, tenant_id)
            if not blocked:
                rule_id = None
        if rule_id is not None:
            rule = db.query(SafetyRule).filter(
                SafetyRule.id == rule_id,
                SafetyRule.tenant_id == tenant_id,
            ).first()
            if rule is not None:
                details.update({"rule_id": rule.id, "rule_version": rule.version})
            event = db.query(SafetyEvent).filter(
                SafetyEvent.tenant_id == tenant_id,
                SafetyEvent.rule_id == rule_id,
                SafetyEvent.rule_version == rule.version if rule is not None else True,
            ).order_by(SafetyEvent.created_at.desc()).first()
            if event is not None and event.input_reference:
                details["input_references"] = [event.input_reference]
    return details


def reserve_command_slot(
    db,
    device,
    tenant_id: int,
    command: str,
    now: datetime | None = None,
) -> tuple[str, str] | None:
    """Atomically reserve a per-device command slot; stop/off always bypass."""
    if command.strip().lower() in {"stop", "off"}:
        return None

    model = type(device)
    last_command_column = getattr(model, "last_command_at", None)
    if last_command_column is None:
        return "configuration", "Device command rate limiting is unavailable"

    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is not None:
        current_time = current_time.astimezone(timezone.utc).replace(tzinfo=None)
    cutoff = current_time - DEVICE_COMMAND_MIN_INTERVAL
    reserved = db.query(model).filter(
        model.id == device.id,
        model.tenant_id == tenant_id,
        or_(
            last_command_column.is_(None),
            last_command_column <= cutoff,
        ),
    ).update(
        {last_command_column: current_time},
        synchronize_session=False,
    )
    if reserved != 1:
        return "rate_limit", "A command was sent too recently; wait before retrying"
    db.commit()
    return None


def _is_finite_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False
