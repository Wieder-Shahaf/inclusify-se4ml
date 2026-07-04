"""Forum notifications (T-C1.5, AC-C2): notify() write path + list/mark-read endpoints."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.core.config import settings
from app.modules.forum.notifications import notify

AUTH_PATCH = "app.auth.deps.jwt.decode"
USER_ID = "11111111-1111-1111-1111-111111111111"


def _auth_headers():
    return {"Authorization": "Bearer test-token"}


def _jwt_payload():
    return {"sub": USER_ID, "role": "user", "aud": "fastapi-users:auth"}


def _authed():
    return (
        patch(AUTH_PATCH, return_value=_jwt_payload()),
        patch("app.auth.deps.is_token_revoked", AsyncMock(return_value=False)),
    )


def _notification_row(**overrides):
    row = {
        "notification_id": "55555555-5555-5555-5555-555555555555",
        "type": "dm",
        "payload": {"from": "Alice", "from_id": USER_ID, "preview": "hi"},
        "read_at": None,
        "created_at": None,
    }
    row.update(overrides)
    return row


@pytest.mark.asyncio
async def test_notify_inserts_and_pushes_ws():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=_notification_row())

    with patch("app.modules.forum.notifications.ws_manager.send_to_user", AsyncMock()) as send_mock:
        await notify(conn, USER_ID, "dm", {"from": "Alice"})

    conn.fetchrow.assert_awaited_once()
    insert_args = conn.fetchrow.await_args.args
    assert insert_args[1] == USER_ID
    assert insert_args[2] == "dm"

    send_mock.assert_awaited_once()
    call_args = send_mock.await_args.args
    assert call_args[0] == USER_ID
    assert call_args[1]["event"] == "notification"
    assert call_args[1]["notification"]["type"] == "dm"
    assert call_args[1]["notification"]["notification_id"] == _notification_row()["notification_id"]


@pytest.mark.asyncio
async def test_notify_ws_failure_does_not_raise():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=_notification_row())

    with patch(
        "app.modules.forum.notifications.ws_manager.send_to_user",
        AsyncMock(side_effect=RuntimeError("down")),
    ):
        await notify(conn, USER_ID, "dm", {"from": "Alice"})  # must not raise


@pytest.mark.asyncio
async def test_notify_insert_failure_does_not_raise():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(side_effect=RuntimeError("db down"))

    with patch("app.modules.forum.notifications.ws_manager.send_to_user", AsyncMock()) as send_mock:
        await notify(conn, USER_ID, "dm", {"from": "Alice"})  # must not raise

    send_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_notifications_returns_rows_and_unread_count(test_client, mock_pool, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetch = AsyncMock(return_value=[_notification_row()])
    conn.fetchval = AsyncMock(return_value=3)

    p1, p2 = _authed()
    with p1, p2:
        resp = await test_client.get("/api/v1/forum/notifications", headers=_auth_headers())

    assert resp.status_code == 200
    body = resp.json()
    assert body["unread_count"] == 3
    assert len(body["notifications"]) == 1
    assert body["notifications"][0]["type"] == "dm"


@pytest.mark.asyncio
async def test_mark_read_scoped_to_caller(test_client, mock_pool, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.execute = AsyncMock()

    p1, p2 = _authed()
    with p1, p2:
        resp = await test_client.post("/api/v1/forum/notifications/read", headers=_auth_headers())

    assert resp.status_code == 200
    conn.execute.assert_awaited_once()
    sql, *args = conn.execute.await_args.args
    assert "read_at = NOW()" in sql
    assert args == [USER_ID]
