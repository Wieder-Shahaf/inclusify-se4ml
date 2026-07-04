"""Forum posts/comments (T-C1.1, T-C1.2, AC-C1)."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import settings
from app.modules.forum.moderation import ModerationRejected

AUTH_PATCH = "app.auth.deps.jwt.decode"
USER_ID = "11111111-1111-1111-1111-111111111111"
POST_ID = "22222222-2222-2222-2222-222222222222"


def _auth_headers():
    return {"Authorization": "Bearer test-token"}


def _jwt_payload():
    return {"sub": USER_ID, "role": "user", "aud": "fastapi-users:auth"}


def _authed():
    """Two patches (valid JWT decode + not-revoked) — unpack into a `with p1, p2:`."""
    return (
        patch(AUTH_PATCH, return_value=_jwt_payload()),
        patch("app.auth.deps.is_token_revoked", AsyncMock(return_value=False)),
    )


def _post_row(**overrides):
    row = {
        "post_id": POST_ID,
        "user_id": USER_ID,
        "title": "Hello",
        "body": "World",
        "media_ref": None,
        "media_type": None,
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
        "author": "maya",
        "comment_count": 0,
    }
    row.update(overrides)
    return row


@pytest.mark.asyncio
async def test_create_post_inserts_and_moderates(test_client, mock_pool, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchrow = AsyncMock(return_value=_post_row())

    p1, p2 = _authed()
    with p1, p2, patch(
        "app.modules.forum.posts.moderate_or_raise", AsyncMock(return_value=None)
    ) as mock_moderate:
        resp = await test_client.post(
            "/api/v1/forum/posts",
            data={"title": "Hello", "body": "World"},
            headers=_auth_headers(),
        )

    assert resp.status_code == 201
    body = resp.json()
    assert body["author"] == "maya"
    assert body["comment_count"] == 0

    mock_moderate.assert_awaited_once_with("Hello\nWorld")
    args = conn.fetchrow.call_args.args
    # sql, user_id, title, body, media_ref, media_type
    assert args[1:] == (USER_ID, "Hello", "World", None, None)


@pytest.mark.asyncio
async def test_create_post_blocked_by_moderation(test_client, mock_pool, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchrow = AsyncMock(return_value=_post_row())

    p1, p2 = _authed()
    with p1, p2, patch(
        "app.modules.forum.posts.moderate_or_raise",
        AsyncMock(side_effect=ModerationRejected("slur detected")),
    ):
        resp = await test_client.post(
            "/api/v1/forum/posts",
            data={"title": "Hello", "body": "World"},
            headers=_auth_headers(),
        )

    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "moderation_blocked"
    conn.fetchrow.assert_not_called()


@pytest.mark.asyncio
async def test_create_post_rejects_unsupported_media_type(test_client, mock_pool, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchrow = AsyncMock(return_value=_post_row())

    p1, p2 = _authed()
    with p1, p2:
        resp = await test_client.post(
            "/api/v1/forum/posts",
            data={"title": "Hello", "body": "World"},
            files={"file": ("doc.pdf", b"%PDF-1.4 fake", "application/pdf")},
            headers=_auth_headers(),
        )

    assert resp.status_code == 400
    conn.fetchrow.assert_not_called()


@pytest.mark.asyncio
async def test_list_posts_maps_rows(test_client, mock_pool, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetch = AsyncMock(return_value=[_post_row(comment_count=3)])

    p1, p2 = _authed()
    with p1, p2:
        resp = await test_client.get("/api/v1/forum/posts", headers=_auth_headers())

    assert resp.status_code == 200
    posts = resp.json()["posts"]
    assert len(posts) == 1
    assert posts[0]["author"] == "maya"
    assert posts[0]["comment_count"] == 3


@pytest.mark.asyncio
async def test_comment_on_missing_post_404(test_client, mock_pool, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_FORUM", True)
    conn = mock_pool.acquire.return_value.__aenter__.return_value
    conn.fetchval = AsyncMock(return_value=None)
    conn.fetchrow = AsyncMock(return_value=_post_row())

    p1, p2 = _authed()
    with p1, p2:
        resp = await test_client.post(
            f"/api/v1/forum/posts/{POST_ID}/comments",
            data={"body": "nice post"},
            headers=_auth_headers(),
        )

    assert resp.status_code == 404
    conn.fetchrow.assert_not_called()
