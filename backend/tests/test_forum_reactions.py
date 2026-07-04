"""Forum reactions (T-C1.3, AC-C1): like/dislike toggle + counts + my-stats."""
import pytest
from unittest.mock import AsyncMock, patch

from app.core.config import settings

AUTH_PATCH = "app.auth.deps.jwt.decode"
USER_ID = "11111111-1111-1111-1111-111111111111"
OTHER_USER_ID = "22222222-2222-2222-2222-222222222222"
POST_ID = "33333333-3333-3333-3333-333333333333"
COMMENT_ID = "44444444-4444-4444-4444-444444444444"


def _auth_headers():
    return {"Authorization": "Bearer test-token"}


def _jwt_payload(sub=USER_ID):
    return {"sub": sub, "role": "user", "aud": "fastapi-users:auth"}


def _authed(sub=USER_ID):
    return (
        patch(AUTH_PATCH, return_value=_jwt_payload(sub)),
        patch("app.auth.deps.is_token_revoked", AsyncMock(return_value=False)),
    )


@pytest.mark.asyncio
async def test_like_upserts_and_returns_counts(test_client, mock_pool, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchrow = AsyncMock(side_effect=[
        {"user_id": OTHER_USER_ID, "post_id": POST_ID},  # target lookup
        {"likes": 1, "dislikes": 0, "my_reaction": "like"},  # fresh counts
    ])
    conn.execute = AsyncMock()

    p1, p2 = _authed()
    with p1, p2, patch("app.modules.forum.reactions.notify", AsyncMock()) as notify_mock:
        resp = await test_client.put(
            f"/api/v1/forum/reactions/post/{POST_ID}",
            json={"reaction": "like"},
            headers=_auth_headers(),
        )

    assert resp.status_code == 200
    assert resp.json() == {"likes": 1, "dislikes": 0, "my_reaction": "like"}

    conn.execute.assert_awaited_once()
    sql, *args = conn.execute.await_args.args
    assert "ON CONFLICT" in sql
    assert args[:2] == [USER_ID, "post"]

    # Reacting on someone else's content notifies the owner, not the caller.
    notify_mock.assert_awaited_once()
    notify_args = notify_mock.await_args.args
    assert notify_args[1] == OTHER_USER_ID
    assert notify_args[2] == "reaction"


@pytest.mark.asyncio
async def test_null_reaction_clears(test_client, mock_pool, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchrow = AsyncMock(side_effect=[
        {"user_id": OTHER_USER_ID, "post_id": POST_ID},
        {"likes": 0, "dislikes": 0, "my_reaction": None},
    ])
    conn.execute = AsyncMock()

    p1, p2 = _authed()
    with p1, p2, patch("app.modules.forum.reactions.notify", AsyncMock()) as notify_mock:
        resp = await test_client.put(
            f"/api/v1/forum/reactions/post/{POST_ID}",
            json={"reaction": None},
            headers=_auth_headers(),
        )

    assert resp.status_code == 200
    assert resp.json() == {"likes": 0, "dislikes": 0, "my_reaction": None}

    conn.execute.assert_awaited_once()
    sql, *args = conn.execute.await_args.args
    assert sql.strip().startswith("DELETE")
    assert args[:2] == [USER_ID, "post"]
    notify_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_reaction_on_missing_target_404(test_client, mock_pool, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchrow = AsyncMock(return_value=None)
    conn.execute = AsyncMock()

    p1, p2 = _authed()
    with p1, p2:
        resp = await test_client.put(
            f"/api/v1/forum/reactions/comment/{COMMENT_ID}",
            json={"reaction": "like"},
            headers=_auth_headers(),
        )

    assert resp.status_code == 404
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_self_reaction_no_notification(test_client, mock_pool, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchrow = AsyncMock(side_effect=[
        {"user_id": USER_ID, "post_id": POST_ID},  # caller owns the post
        {"likes": 1, "dislikes": 0, "my_reaction": "like"},
    ])
    conn.execute = AsyncMock()

    p1, p2 = _authed()
    with p1, p2, patch("app.modules.forum.reactions.notify", AsyncMock()) as notify_mock:
        resp = await test_client.put(
            f"/api/v1/forum/reactions/post/{POST_ID}",
            json={"reaction": "like"},
            headers=_auth_headers(),
        )

    assert resp.status_code == 200
    notify_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_my_stats_maps_aggregates(test_client, mock_pool, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchrow = AsyncMock(side_effect=[
        {"posts": 3, "comments": 5},
        {"likes_received": 10, "dislikes_received": 2},
    ])

    p1, p2 = _authed()
    with p1, p2:
        resp = await test_client.get("/api/v1/forum/reactions/my-stats", headers=_auth_headers())

    assert resp.status_code == 200
    assert resp.json() == {"posts": 3, "comments": 5, "likes_received": 10, "dislikes_received": 2}
