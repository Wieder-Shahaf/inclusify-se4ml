"""Moderation must not run while a pool connection is held.

Regression for the audit finding: create_comment and send_dm awaited
moderate_or_raise() inside `async with pool.acquire()`. That call waits on the
shared model semaphore and then on the model, so with the pool at max_size=10
a handful of concurrent comments held every connection and stalled unrelated
requests. Measured against the correct sibling (create_post, which moderates
outside its acquire):

    POST /forum/posts     unrelated GET max 0.04s
    POST .../comments     unrelated GET max 3.78s
    POST /forum/dm/{id}   unrelated GET max 3.77s

These tests assert the structural property that produced that difference: at
the moment moderation is awaited, no connection is checked out.
"""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import settings

AUTH_PATCH = "app.auth.deps.jwt.decode"
USER_ID = "11111111-1111-1111-1111-111111111111"
OTHER_ID = "33333333-3333-3333-3333-333333333333"
POST_ID = "22222222-2222-2222-2222-222222222222"


def _authed():
    return (
        patch(AUTH_PATCH, return_value={"sub": USER_ID, "role": "user", "aud": "fastapi-users:auth"}),
        patch("app.auth.deps.is_token_revoked", AsyncMock(return_value=False)),
    )


class _CountingPool:
    """Pool that tracks how many connections are checked out right now."""

    def __init__(self, conn):
        self._conn = conn
        self.checked_out = 0
        self.peak = 0

    def acquire(self, *a, **kw):
        pool = self

        class _Ctx:
            async def __aenter__(self):
                pool.checked_out += 1
                pool.peak = max(pool.peak, pool.checked_out)
                return pool._conn

            async def __aexit__(self, *exc):
                pool.checked_out -= 1
                return False

        return _Ctx()

    # main.py's health check pokes these
    def get_size(self):
        return 5

    def get_idle_size(self):
        return 3


def _comment_row():
    return {
        "comment_id": "44444444-4444-4444-4444-444444444444",
        "post_id": POST_ID,
        "user_id": USER_ID,
        "body": "hello",
        "media_ref": None,
        "media_type": None,
        "created_at": datetime.now(timezone.utc),
        "author": "maya",
    }


def _dm_row():
    return {
        "message_id": "55555555-5555-5555-5555-555555555555",
        "sender_id": USER_ID,
        "recipient_id": OTHER_ID,
        "body": "hello",
        "media_ref": None,
        "media_type": None,
        "created_at": datetime.now(timezone.utc),
        "read_at": None,
        "sender_name": "maya",
    }


@pytest.fixture
def counting_client(monkeypatch):
    """(client, pool) with a connection-counting pool injected."""
    from app.main import app
    from httpx import ASGITransport, AsyncClient

    conn = MagicMock()
    conn.fetchval = AsyncMock(return_value=1)  # post/recipient exists
    pool = _CountingPool(conn)
    app.state.db_pool = pool
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)

    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://test"), pool, conn


@pytest.mark.asyncio
async def test_comment_moderation_runs_with_no_connection_held(counting_client):
    client, pool, conn = counting_client
    conn.fetchrow = AsyncMock(return_value=_comment_row())
    held_during_moderation = []

    async def _spy(text):
        held_during_moderation.append(pool.checked_out)

    p1, p2 = _authed()
    async with client:
        with p1, p2, patch("app.modules.forum.comments.moderate_or_raise", _spy), patch(
            "app.modules.forum.comments.check_forum_limits", AsyncMock(return_value=None)
        ):
            resp = await client.post(
                f"/api/v1/forum/posts/{POST_ID}/comments",
                data={"body": "hello"},
                headers={"Authorization": "Bearer t"},
            )

    assert resp.status_code == 201
    assert held_during_moderation == [0], (
        "a pool connection was checked out while the moderation model call ran"
    )


@pytest.mark.asyncio
async def test_dm_moderation_runs_with_no_connection_held(counting_client):
    client, pool, conn = counting_client
    conn.fetchrow = AsyncMock(side_effect=[{"user_id": OTHER_ID}, _dm_row()])
    held_during_moderation = []

    async def _spy(text):
        held_during_moderation.append(pool.checked_out)

    p1, p2 = _authed()
    async with client:
        with p1, p2, patch("app.modules.forum.dm.moderate_or_raise", _spy), patch(
            "app.modules.forum.dm.check_forum_limits", AsyncMock(return_value=None)
        ), patch("app.modules.forum.dm.notify", AsyncMock(return_value=None)):
            resp = await client.post(
                f"/api/v1/forum/dm/{OTHER_ID}",
                data={"body": "hello"},
                headers={"Authorization": "Bearer t"},
            )

    assert resp.status_code == 201
    assert held_during_moderation == [0], (
        "a pool connection was checked out while the moderation model call ran"
    )
