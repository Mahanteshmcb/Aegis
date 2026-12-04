"""Collect read-only HTTPS acceptance evidence from an approved Aegis pilot."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from getpass import getpass
import json
from math import ceil, isfinite
import re
import ssl
import sys
from time import monotonic, sleep
from urllib.parse import urlsplit

import httpx


OPERATIONS_STATES = {
    "execution_mode": {"simulation_only", "hardware_enabled"},
    "database": {"connected", "disconnected"},
    "simulation_worker_status": {"not_running", "starting", "healthy", "stale", "degraded"},
    "retention_last_run_status": {"not_run", "completed", "partial", "failed"},
    "robot_task_queue_status": {"available", "unavailable"},
    "media_filesystem_capacity_status": {"available", "unavailable"},
    "backup_status": {"not_configured", "healthy", "stale", "failed"},
}
OPERATIONS_METRICS = {
    "database_latency_ms", "request_count", "error_count", "request_latency_ms_p95",
    "request_latency_sample_count", "uptime_seconds",
}
NULLABLE_OPERATIONS_METRICS = {
    "simulation_last_success_age_seconds", "retention_last_success_age_seconds",
    "robot_task_queue_pending_count", "robot_task_queue_active_count",
    "media_filesystem_total_bytes", "media_filesystem_free_bytes",
    "backup_last_success_age_seconds",
}


def canonical_origin(value: str) -> str:
    url = urlsplit(value)
    if (
        url.scheme != "https" or not url.hostname or url.username is not None
        or url.path not in ("", "/") or url.query or url.fragment or url.port not in (None, 443)
    ):
        raise ValueError("Use the approved pilot HTTPS origin on port 443.")
    return f"https://{url.hostname}" if ":" not in url.hostname else f"https://[{url.hostname}]"


def observed_hsts_max_age(headers):
    fields = headers.get_list("strict-transport-security")
    if not fields:
        return None
    values = []
    for directive in fields[0].split(";"):
        name, _, value = directive.partition("=")
        if name.strip().lower() == "max-age":
            values.append(value.strip())
    if len(values) != 1 or not re.fullmatch(r'[0-9]+|"[0-9]+"', values[0]):
        return None
    try:
        return int(values[0].strip('"'))
    except ValueError:
        return None


def _collect_operations(client, origin, token):
    """Capture one admin health sample with a fixed set of safe fields."""
    try:
        response = client.get(
            origin + "/api/v1/health/detailed",
            headers={"Authorization": f"Bearer {token}"},
            follow_redirects=False,
        )
        if response.status_code != 200:
            return {"collected": False, "http_status": response.status_code}
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        return {"collected": False, "error": type(exc).__name__}

    invalid = {"collected": False, "error": "invalid_health_sample"}
    if not isinstance(payload, dict):
        return invalid
    metrics = {}
    for key, allowed in OPERATIONS_STATES.items():
        value = payload.get(key)
        if not isinstance(value, str) or value not in allowed:
            return invalid
        metrics[key] = value
    for key in sorted(OPERATIONS_METRICS | NULLABLE_OPERATIONS_METRICS):
        if key not in payload:
            return invalid
        value = payload[key]
        numeric = type(value) is int or (type(value) is float and isfinite(value))
        if not ((numeric and value >= 0) or (value is None and key in NULLABLE_OPERATIONS_METRICS)):
            return invalid
        metrics[key] = value
    return {"collected": True, "sampled_at": datetime.now(timezone.utc).isoformat(), "metrics": metrics}


def probe_pilot(client, origin, seconds, device_id=None, token=None, *, operations=False):
    origin = canonical_origin(origin)
    ready_path = "/api/v1/health/ready"
    try:
        redirect = client.get(origin.replace("https:", "http:", 1) + ready_path, follow_redirects=False)
        redirects_to_https = (
            redirect.status_code in {301, 302, 307, 308}
            and redirect.headers.get("location") == origin + ready_path
        )
    except httpx.HTTPError:
        redirects_to_https = False

    endpoints = {"/api/v1/health/live": {}, ready_path: {}}
    if device_id is not None:
        bearer = {"Authorization": f"Bearer {token}"}
        endpoints["/api/v1/zones"] = bearer
        endpoints[f"/api/v1/digital-twin/devices/{device_id}/history?limit=120"] = bearer
    operations_sample = _collect_operations(client, origin, token) if operations else None

    latencies = {path: [] for path in endpoints}
    failures = {path: Counter() for path in endpoints}
    readiness_hsts_max_age = None
    started = monotonic()
    while not latencies[ready_path] or monotonic() - started < seconds:
        cycle = monotonic()
        for path, headers in endpoints.items():
            before = monotonic()
            try:
                response = client.get(origin + path, headers=headers, follow_redirects=False)
                if response.status_code != 200:
                    failures[path][str(response.status_code)] += 1
                elif path == ready_path:
                    readiness_hsts_max_age = observed_hsts_max_age(response.headers)
                    payload = response.json()
                    if not isinstance(payload, dict) or payload.get("execution_mode") != "simulation_only":
                        failures[path]["unexpected_execution_mode"] += 1
            except (httpx.HTTPError, ValueError) as exc:
                failures[path][type(exc).__name__] += 1
            latencies[path].append((monotonic() - before) * 1000)
        if monotonic() - started >= seconds:
            break
        sleep(max(0, min(cycle + 1, started + seconds) - monotonic()))

    elapsed = monotonic() - started
    report = {}
    for path, timings in latencies.items():
        samples = sorted(timings)
        count = len(samples)
        report[path] = {
            "requests": count,
            "p50_ms": round(samples[ceil(count * 0.50) - 1], 2) if count else None,
            "p95_ms": round(samples[ceil(count * 0.95) - 1], 2) if count else None,
            "failures": dict(failures[path]),
        }
    total = sum(len(samples) for samples in latencies.values())
    error_count = sum(sum(counts.values()) for counts in failures.values())
    passed = redirects_to_https and total > 0 and error_count / total < 0.01
    if seconds:
        passed = passed and all(
            row["p95_ms"] is not None and row["p95_ms"] < 500
            for row in report.values()
        )
    result = {
        "origin": origin, "http_redirect": redirects_to_https,
        "readiness_hsts_max_age_seconds": readiness_hsts_max_age,
        "elapsed_seconds": round(elapsed, 2),
        "throughput_per_second": round(total / elapsed, 2) if elapsed > 0 else 0,
        "requests": total, "errors": error_count, "passed": passed, "endpoints": report,
    }
    if operations_sample is not None:
        result["operations"] = operations_sample
        result["passed"] = (
            passed
            and operations_sample["collected"]
            and operations_sample["metrics"]["execution_mode"] == "simulation_only"
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--seconds", type=int, default=0, help="Duration in seconds. Zero runs a smoke check.")
    parser.add_argument("--device-id", type=int, help="Include tenant inventory and history using a prompted access token.")
    parser.add_argument("--operations", action="store_true", help="Collect one detailed health sample using a prompted admin access token.")
    parser.add_argument("--ca-file", help="Trusted pilot CA certificate bundle")
    args = parser.parse_args()
    try:
        origin = canonical_origin(args.origin)
        context = ssl.create_default_context(cafile=args.ca_file)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if not 0 <= args.seconds <= 3600 or (args.device_id is not None and args.device_id < 1):
        parser.error("Use a duration from 0 to 3600 and a positive device ID.")
    authenticated = args.device_id is not None or args.operations
    if authenticated and not sys.stdin.isatty():
        parser.error("Run authenticated checks in an interactive terminal.")
    token = None
    if authenticated:
        prompt = "Pilot administrator access token: " if args.operations else "Pilot access token: "
        token = getpass(prompt)
        if not token:
            parser.error("An access token is required for authenticated checks.")
    with httpx.Client(verify=context, timeout=5, follow_redirects=False, trust_env=False) as client:
        report = probe_pilot(client, origin, args.seconds, args.device_id, token, operations=args.operations)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
