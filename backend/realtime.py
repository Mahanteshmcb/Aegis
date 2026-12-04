"""Tenant-scoped Socket.IO transport for persisted digital-twin state."""
import asyncio
import logging
from time import monotonic

import socketio
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from backend import database
from backend.config import settings
from backend.dependencies import get_current_user

logger = logging.getLogger(__name__)

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins=settings.cors_origins if settings.environment == "prod" else "*",
)
# Mounting the Socket.IO ASGI app at /socket.io means the inner app receives the remaining
# path after the mount point is stripped. Use '/' here so the mounted root path resolves correctly.
sio_app = socketio.ASGIApp(sio, socketio_path='/')

_emit_tasks = []
_simulation_tick = ("not_running", None)
_SIMULATION_STALE_AFTER_SECONDS = 10


def simulation_worker_health() -> tuple[str, float | None]:
    status, last_success = _simulation_tick
    age = None if last_success is None else monotonic() - last_success
    if status == "healthy" and age is not None and age > _SIMULATION_STALE_AFTER_SECONDS:
        status = "stale"
    return status, age


def tenant_room(tenant_id: int) -> str:
    return f"tenant:{tenant_id}"


def _authenticated_tenant(token: str) -> int | None:
    try:
        with database.SessionLocal() as db:
            return get_current_user(token=token, db=db)["tenant_id"]
    except HTTPException:
        return None
    except SQLAlchemyError:
        logger.warning("Realtime session validation requires a reachable database")
        return None


async def emit_tenant_event(event: str, payload: dict, tenant_id: int | None = None) -> None:
    """Keep tenant-owned realtime data inside its authenticated tenant room."""
    if tenant_id is None:
        return
    for sid, _ in list(sio.manager.get_participants("/", tenant_room(tenant_id))):
        try:
            session = await sio.get_session(sid)
        except KeyError:
            continue
        token = session.get("access_token")
        if not token or await run_in_threadpool(_authenticated_tenant, token) != tenant_id:
            await sio.disconnect(sid)
            continue
        await sio.emit(event, payload, to=sid)

async def digital_twin_emitter():
    """Advance the persisted twin and publish its tenant-scoped state transitions."""
    global _simulation_tick
    _simulation_tick = ("starting", None)
    try:
        from backend.database import SessionLocal
        from backend.services.digital_twin import tick_once

        while True:
            await asyncio.sleep(1)
            try:
                with SessionLocal() as db:
                    snapshots = tick_once(db)
                for snapshot in snapshots:
                    tenant_id = snapshot.get("tenant_id")
                    await emit_tenant_event("digital_twin:device_update", snapshot, tenant_id)
                    if snapshot.get("alert"):
                        await emit_tenant_event("digital_twin:alert", snapshot["alert"], tenant_id)
                    if snapshot.get("alert_cleared"):
                        await emit_tenant_event("digital_twin:alert_cleared", snapshot["alert_cleared"], tenant_id)
                _simulation_tick = ("healthy", monotonic())
            except Exception:
                _simulation_tick = ("degraded", _simulation_tick[1])
                logger.exception("Digital-twin simulation tick failed")
    except asyncio.CancelledError:
        logger.info("digital_twin_emitter cancelled")
    finally:
        _simulation_tick = ("not_running", _simulation_tick[1])

def start_background_emitters(loop: asyncio.AbstractEventLoop):
    """Start emitter tasks on the provided event loop."""
    _emit_tasks.append(loop.create_task(digital_twin_emitter()))
    # Start robot lifecycle worker (Day 72)
    try:
        from backend.services.robot_worker import robot_task_worker
        _emit_tasks.append(loop.create_task(robot_task_worker()))
    except Exception:
        logger.exception("Failed to start robot_task_worker")
    logger.info("Realtime emitters started")

async def stop_background_emitters():
    """Cancel and await emitter tasks."""
    for t in list(_emit_tasks):
        t.cancel()
    await asyncio.gather(*_emit_tasks, return_exceptions=True)
    _emit_tasks.clear()
    logger.info("Realtime emitters stopped")


@sio.event
async def connect(sid, environ, auth=None):
    token = auth.get("token") if isinstance(auth, dict) else None
    if token is None:
        return False if settings.environment == "prod" else None
    if not isinstance(token, str) or not token:
        return False
    tenant_id = await run_in_threadpool(_authenticated_tenant, token)
    if tenant_id is None:
        return False
    await sio.save_session(sid, {"access_token": token})
    await sio.enter_room(sid, tenant_room(tenant_id))
    logger.info("Realtime client connected: %s (tenant=%s)", sid, tenant_id)
@sio.event
async def disconnect(sid):
    logger.info(f"Realtime client disconnected: {sid}")
