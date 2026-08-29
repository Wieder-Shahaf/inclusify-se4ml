"""Direct messages (T-C1.4, AC-C2): send/persist/push + scoped history."""
import pytest
from unittest.mock import AsyncMock, patch

from app.core.config import settings

AUTH_PATCH = "app.auth.deps.jwt.decode"


@pytest.fixture(autouse=True)
def _mock_moderation_provider(monkeypatch):
    """Use the deterministic mock provider for moderation.

    Moderation is fail-closed: with the default vllm provider these tests hit
    an unreachable model, get "unavailable", and every send 503s. They used to
    pass only because classify failed OPEN to "ok" — i.e. the very hole this
    suite was silently depending on. Same fixture as test_forum_moderation.py.
    """
    monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")
    monkeypatch.setattr(settings, "MOCK_LLM_DELAY_MS", 0)

SENDER_ID = "11111111-1111-1111-1111-111111111111"
RECIPIENT_ID = "22222222-2222-2222-2222-222222222222"


def _jwt_payload(sub=SENDER_ID):
    return {"sub": sub, "role": "user", "aud": "fastapi-users:auth"}


def _auth_headers():
    return {"Authorization": "Bearer test-token"}


def _dm_row(**overrides):
    row = {
        "message_id": "33333333-3333-3333-3333-333333333333",
        "sender_id": SENDER_ID,
        "recipient_id": RECIPIENT_ID,
        "body": "hi there",
        "media_ref": None,
        "media_type": None,
        "created_at": None,
        "sender_name": "Alice",
    }
    row.update(overrides)
    return row


def _auth_ctx(monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    return (
        patch(AUTH_PATCH, return_value=_jwt_payload()),
        patch("app.auth.deps.is_token_revoked", AsyncMock(return_value=False)),
    )


@pytest.mark.asyncio
async def test_send_dm_persists_and_pushes_ws(test_client, mock_pool, monkeypatch):
    p1, p2 = _auth_ctx(monkeypatch)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchrow = AsyncMock(side_effect=[{"user_id": RECIPIENT_ID}, _dm_row()])

    with p1, p2, patch(
        "app.modules.forum.dm.ws_manager.send_to_user", AsyncMock()
    ) as send_mock, patch("app.modules.forum.dm.notify", AsyncMock()) as notify_mock:
        resp = await test_client.post(
            f"/api/v1/forum/dm/{RECIPIENT_ID}",
            data={"body": "hi there"},
            headers=_auth_headers(),
        )

    assert resp.status_code == 201
    body = resp.json()
    assert body["body"] == "hi there"
    assert body["sender_name"] == "Alice"

    send_mock.assert_awaited_once()
    call_args = send_mock.await_args.args
    assert call_args[0] == RECIPIENT_ID
    assert call_args[1]["event"] == "dm"
    assert call_args[1]["message"]["message_id"] == _dm_row()["message_id"]

    # Persisted notification (T-C1.5) fires for the recipient, not the sender.
    notify_mock.assert_awaited_once()
    notify_args = notify_mock.await_args.args
    assert notify_args[1] == RECIPIENT_ID
    assert notify_args[2] == "dm"


@pytest.mark.asyncio
async def test_send_dm_ws_failure_does_not_fail_request(test_client, mock_pool, monkeypatch):
    p1, p2 = _auth_ctx(monkeypatch)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchrow = AsyncMock(side_effect=[{"user_id": RECIPIENT_ID}, _dm_row()])

    with p1, p2, patch(
        "app.modules.forum.dm.ws_manager.send_to_user", AsyncMock(side_effect=RuntimeError("down"))
    ), patch("app.modules.forum.dm.notify", AsyncMock()):
        resp = await test_client.post(
            f"/api/v1/forum/dm/{RECIPIENT_ID}",
            data={"body": "hi there"},
            headers=_auth_headers(),
        )

    assert resp.status_code == 201


@pytest.mark.asyncio
async def test_send_dm_moderation_rejected_no_insert(test_client, mock_pool, monkeypatch):
    p1, p2 = _auth_ctx(monkeypatch)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchrow = AsyncMock(side_effect=[{"user_id": RECIPIENT_ID}, _dm_row()])

    from app.modules.forum.moderation import ModerationRejected

    with p1, p2, patch(
        "app.modules.forum.dm.moderate_or_raise",
        AsyncMock(side_effect=ModerationRejected("blocked content")),
    ), patch("app.modules.forum.dm.ws_manager.send_to_user", AsyncMock()) as send_mock:
        resp = await test_client.post(
            f"/api/v1/forum/dm/{RECIPIENT_ID}",
            data={"body": "bad text"},
            headers=_auth_headers(),
        )

    assert resp.status_code == 422
    assert resp.json()["detail"]["reason"] == "blocked content"
    # only the recipient-existence lookup happened — no INSERT ran
    assert conn.fetchrow.await_count == 1
    send_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_dm_to_nonexistent_user_404(test_client, mock_pool, monkeypatch):
    p1, p2 = _auth_ctx(monkeypatch)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchrow = AsyncMock(return_value=None)

    with p1, p2:
        resp = await test_client.post(
            f"/api/v1/forum/dm/{RECIPIENT_ID}",
            data={"body": "hi there"},
            headers=_auth_headers(),
        )

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_send_dm_to_self_400(test_client, mock_pool, monkeypatch):
    p1, p2 = _auth_ctx(monkeypatch)

    with p1, p2:
        resp = await test_client.post(
            f"/api/v1/forum/dm/{SENDER_ID}",
            data={"body": "hi there"},
            headers=_auth_headers(),
        )

    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_thread_query_scoped_to_caller(test_client, mock_pool, monkeypatch):
    p1, p2 = _auth_ctx(monkeypatch)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetch = AsyncMock(return_value=[])

    with p1, p2:
        resp = await test_client.get(
            f"/api/v1/forum/dm/{RECIPIENT_ID}",
            headers=_auth_headers(),
        )

    assert resp.status_code == 200
    # other_online reflects presence (recipient has no live socket in tests → False)
    # next_cursor is None on an empty thread: nothing older to page back to.
    assert resp.json() == {
        "messages": [], "limit": 50, "offset": 0,
        "next_cursor": None, "other_online": False,
    }
    params = conn.fetch.await_args.args
    assert SENDER_ID in params
    assert RECIPIENT_ID in params


# ── delete conversation (WhatsApp-style scopes) ───────────────────────────────

@pytest.mark.asyncio
async def test_delete_for_me_soft_deletes_no_ws(test_client, mock_pool, monkeypatch):
    """scope=me (default) hides the thread from the caller only — an UPDATE that
    appends to deleted_by — and never notifies the other party."""
    p1, p2 = _auth_ctx(monkeypatch)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.execute = AsyncMock(return_value="UPDATE 3")

    with p1, p2, patch("app.modules.forum.dm.ws_manager.send_to_user", AsyncMock()) as send_mock:
        resp = await test_client.request(
            "DELETE", f"/api/v1/forum/dm/{RECIPIENT_ID}/conversation", headers=_auth_headers()
        )

    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "deleted": 3, "scope": "me"}
    assert "UPDATE" in conn.execute.await_args.args[0]
    send_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_for_everyone_when_unseen_hard_deletes_and_pushes_ws(test_client, mock_pool, monkeypatch):
    """scope=both hard-deletes when the counterpart hasn't read the caller's
    messages, and pushes a dm_deleted event so their client refreshes."""
    p1, p2 = _auth_ctx(monkeypatch)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchval = AsyncMock(return_value=False)  # not seen
    conn.execute = AsyncMock(return_value="DELETE 4")

    with p1, p2, patch("app.modules.forum.dm.ws_manager.send_to_user", AsyncMock()) as send_mock:
        resp = await test_client.request(
            "DELETE", f"/api/v1/forum/dm/{RECIPIENT_ID}/conversation?scope=both", headers=_auth_headers()
        )

    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "deleted": 4, "scope": "both"}
    assert "DELETE" in conn.execute.await_args.args[0]
    send_mock.assert_awaited_once()
    assert send_mock.await_args.args[0] == RECIPIENT_ID
    assert send_mock.await_args.args[1]["event"] == "dm_deleted"


@pytest.mark.asyncio
async def test_delete_for_everyone_blocked_when_seen_409(test_client, mock_pool, monkeypatch):
    """scope=both is refused once the counterpart has seen the messages — no
    DELETE runs and no WS fires. Enforced server-side, not just in the UI."""
    p1, p2 = _auth_ctx(monkeypatch)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchval = AsyncMock(return_value=True)  # already seen
    conn.execute = AsyncMock()

    with p1, p2, patch("app.modules.forum.dm.ws_manager.send_to_user", AsyncMock()) as send_mock:
        resp = await test_client.request(
            "DELETE", f"/api/v1/forum/dm/{RECIPIENT_ID}/conversation?scope=both", headers=_auth_headers()
        )

    assert resp.status_code == 409
    conn.execute.assert_not_awaited()
    send_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_conversation_invalid_scope_422(test_client, mock_pool, monkeypatch):
    p1, p2 = _auth_ctx(monkeypatch)
    with p1, p2:
        resp = await test_client.request(
            "DELETE", f"/api/v1/forum/dm/{RECIPIENT_ID}/conversation?scope=bogus", headers=_auth_headers()
        )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_delete_conversation_bad_uuid_404(test_client, mock_pool, monkeypatch):
    p1, p2 = _auth_ctx(monkeypatch)
    with p1, p2:
        resp = await test_client.request(
            "DELETE", "/api/v1/forum/dm/not-a-uuid/conversation", headers=_auth_headers()
        )
    assert resp.status_code == 404
