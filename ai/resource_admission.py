from __future__ import annotations

import os
import sys
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from typing import Any, Callable

_enabled = os.getenv("VRYNDARA_RESOURCE_ADMISSION_ENABLED", "").strip().casefold() in {
    "1", "true", "yes"
}
_client_path = os.getenv("VRYNDARA_RESOURCE_ADMISSION_CLIENT_PATH", "").strip()
if _client_path and _client_path not in sys.path:
    sys.path.insert(0, _client_path)

try:
    from vryndara.resource_admission import (
        ResourceAdmissionError,
        acquire_resource_lease as _acquire_resource_lease,
        admitted_workload as _admitted_workload,
        async_resource_lease as _async_resource_lease,
        resource_lease as _resource_lease,
    )
except ImportError as error:
    if _enabled:
        raise RuntimeError(
            "Vryndara resource admission is enabled, but its Python SDK is unavailable."
        ) from error

    class ResourceAdmissionError(RuntimeError):
        status_code = 503
        detail: dict[str, Any] = {}

    class _NoopLease:
        lease_id = None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def close(self):
            return None

    def _acquire_resource_lease(**_request):
        return _NoopLease()

    def _admitted_workload(**_request):
        return lambda function: function

    def _resource_lease(**_request):
        return nullcontext(_NoopLease())

    @asynccontextmanager
    async def _async_resource_lease(**_request):
        yield _NoopLease()


def admitted_workload(**request: Any):
    return _admitted_workload(app_id="aegis", **request)


def resource_lease(**request: Any):
    return _resource_lease(app_id="aegis", **request)


def async_resource_lease(**request: Any):
    return _async_resource_lease(app_id="aegis", **request)


def acquire_resource_lease(**request: Any):
    return _acquire_resource_lease(app_id="aegis", **request)
