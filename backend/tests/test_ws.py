"""Tests for CONTRACT-WS (T-B1.3): per-user channels + envelope."""
import json
import pytest
from unittest.mock import AsyncMock

from app.modules.admin.router import (
    AdminWSManager,
    report_ready_event,
    publish_to_user,
    WS_USER_CHANNEL,
)


def _fake_ws():
    ws = AsyncMock()
    ws.accept = AsyncMock()
    ws.send_json = AsyncMock()
    return ws


def test_report_ready_envelope():
    ev = report_ready_event("doc-1", "rep-9")
    assert ev == {"event": "report_ready", "document_id": "doc-1", "report_id": "rep-9"}
    assert report_ready_event("doc-2")["report_id"] is None


@pytest.mark.asyncio
async def test_send_to_user_routes_to_owner_only():
    mgr = AdminWSManager()
    alice_ws, bob_ws = _fake_ws(), _fake_ws()
    await mgr.connect_user(alice_ws, "alice")
    await mgr.connect_user(bob_ws, "bob")

    env = report_ready_event("doc-1", "rep-1")
    await mgr.send_to_user("alice", env)  # no redis → local delivery

    alice_ws.send_json.assert_awaited_once_with(env)
    bob_ws.send_json.assert_not_awaited()  # other users do not receive it


@pytest.mark.asyncio
async def test_disconnect_user_stops_delivery():
    mgr = AdminWSManager()
    ws = _fake_ws()
    await mgr.connect_user(ws, "alice")
    mgr.disconnect_user(ws, "alice")
    await mgr.send_to_user("alice", {"event": "x"})
    ws.send_json.assert_not_awaited()
    assert "alice" not in mgr.user_connections


@pytest.mark.asyncio
async def test_publish_to_user_uses_redis_channel():
    redis = AsyncMock()
    redis.publish = AsyncMock()
    ok = await publish_to_user(redis, "alice", {"event": "dm", "text": "hi"})
    assert ok is True
    channel, payload = redis.publish.await_args.args
    assert channel == WS_USER_CHANNEL
    data = json.loads(payload)
    assert data["user_id"] == "alice"
    assert data["message"] == {"event": "dm", "text": "hi"}


@pytest.mark.asyncio
async def test_publish_to_user_noop_without_redis():
    assert await publish_to_user(None, "alice", {"event": "x"}) is False


@pytest.mark.asyncio
async def test_admin_broadcast_still_works():
    # Backward compat: the flat admin broadcast path is unchanged.
    mgr = AdminWSManager()
    ws = _fake_ws()
    await mgr.connect(ws)
    await mgr.broadcast({"event": "new_analysis"})
    ws.send_json.assert_awaited_once_with({"event": "new_analysis"})
