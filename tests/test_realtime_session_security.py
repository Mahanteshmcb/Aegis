from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from backend import realtime


@pytest.mark.asyncio
async def test_production_realtime_admits_only_persisted_access_sessions(monkeypatch):
    monkeypatch.setattr(realtime.settings, "environment", "prod")
    monkeypatch.setattr(realtime.sio, "save_session", AsyncMock())
    monkeypatch.setattr(realtime.sio, "enter_room", AsyncMock())

    def current_user(*, token, db):
        if token != "live-access":
            raise HTTPException(status_code=401)
        return {"tenant_id": 7}

    monkeypatch.setattr(realtime, "get_current_user", current_user)

    assert await realtime.connect("anonymous", {}, {}) is False
    assert await realtime.connect("invalid", {}, {"token": {"value": "invalid"}}) is False
    assert await realtime.connect("refresh", {}, {"token": "refresh"}) is False
    assert await realtime.connect("authorized", {}, {"token": "live-access"}) is None
    realtime.sio.save_session.assert_awaited_once_with("authorized", {"access_token": "live-access"})
    realtime.sio.enter_room.assert_awaited_once_with("authorized", "tenant:7")


@pytest.mark.asyncio
async def test_realtime_filters_tenant_and_revoked_sessions_at_delivery(monkeypatch):
    def room_participants(namespace, room):
        assert (namespace, room) == ("/", "tenant:7")
        return iter([("active", "a"), ("revoked", "b"), ("wrong-tenant", "c")])

    async def load_session(sid):
        return {"access_token": sid}

    monkeypatch.setattr(realtime.sio.manager, "get_participants", room_participants)
    monkeypatch.setattr(realtime.sio, "get_session", load_session)
    monkeypatch.setattr(realtime.sio, "emit", AsyncMock())
    monkeypatch.setattr(realtime.sio, "disconnect", AsyncMock())
    monkeypatch.setattr(
        realtime, "_authenticated_tenant", {"active": 7, "revoked": None, "wrong-tenant": 8}.get
    )

    await realtime.emit_tenant_event("scene:entity_update", {"id": 1}, None)
    realtime.sio.emit.assert_not_awaited()

    await realtime.emit_tenant_event("scene:entity_update", {"id": 1}, 7)
    realtime.sio.emit.assert_awaited_once_with("scene:entity_update", {"id": 1}, to="active")
    assert [call.args[0] for call in realtime.sio.disconnect.await_args_list] == [
        "revoked", "wrong-tenant",
    ]
