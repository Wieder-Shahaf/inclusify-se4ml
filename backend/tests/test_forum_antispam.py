"""Tests for forum anti-spam limits (FR-C8, AC-C4, T-C2.3)."""
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.modules.forum.antispam import check_forum_limits


class _FakeRedis:
    def __init__(self):
        self.counts, self.ttls = {}, {}

    async def incr(self, key):
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def expire(self, key, ttl):
        self.ttls[key] = ttl

    async def ttl(self, key):
        return self.ttls.get(key, -1)


def _request(redis_client=None):
    """Mirror the real shape: app.state.redis is a wrapper carrying .client."""
    req = MagicMock()
    req.app.state.redis = MagicMock(client=redis_client) if redis_client else None
    return req


@pytest.mark.asyncio
async def test_under_limit_passes(monkeypatch):
    monkeypatch.setattr(settings, "FORUM_RATE_LIMIT_PER_MIN", 3)
    monkeypatch.setattr(settings, "FORUM_BURST_LIMIT", 100)
    req = _request(_FakeRedis())
    for _ in range(3):
        await check_forum_limits(req, "user1", "post")


@pytest.mark.asyncio
async def test_over_per_scope_limit_raises_429_with_retry_after(monkeypatch):
    monkeypatch.setattr(settings, "FORUM_RATE_LIMIT_PER_MIN", 2)
    monkeypatch.setattr(settings, "FORUM_BURST_LIMIT", 100)
    req = _request(_FakeRedis())
    await check_forum_limits(req, "user1", "post")
    await check_forum_limits(req, "user1", "post")
    with pytest.raises(HTTPException) as exc:
        await check_forum_limits(req, "user1", "post")
    assert exc.value.status_code == 429
    assert "Retry-After" in exc.value.headers


@pytest.mark.asyncio
async def test_burst_guard_trips_across_scopes(monkeypatch):
    # Per-scope caps are generous, but the shared burst counter is tight —
    # spreading writes across post/comment/dm still trips it.
    monkeypatch.setattr(settings, "FORUM_RATE_LIMIT_PER_MIN", 100)
    monkeypatch.setattr(settings, "FORUM_BURST_LIMIT", 3)
    monkeypatch.setattr(settings, "FORUM_BURST_WINDOW_S", 10)
    req = _request(_FakeRedis())
    await check_forum_limits(req, "user1", "post")
    await check_forum_limits(req, "user1", "comment")
    await check_forum_limits(req, "user1", "dm")
    with pytest.raises(HTTPException) as exc:
        await check_forum_limits(req, "user1", "post")
    assert exc.value.status_code == 429


@pytest.mark.asyncio
async def test_media_just_under_cap_passes(monkeypatch):
    monkeypatch.setattr(settings, "FORUM_RATE_LIMIT_PER_MIN", 100)
    monkeypatch.setattr(settings, "FORUM_BURST_LIMIT", 100)
    req = _request(_FakeRedis())
    await check_forum_limits(req, "user1", "post", media_size=settings.FORUM_MEDIA_MAX_BYTES - 1)


@pytest.mark.asyncio
async def test_media_over_cap_raises_413():
    req = _request(_FakeRedis())
    with pytest.raises(HTTPException) as exc:
        await check_forum_limits(req, "user1", "post", media_size=settings.FORUM_MEDIA_MAX_BYTES + 1)
    assert exc.value.status_code == 413
    assert "50" in exc.value.detail


@pytest.mark.asyncio
async def test_media_cap_fires_even_without_redis():
    # Media cap is a hard limit, not fail-open — no redis client at all.
    req = _request(None)
    with pytest.raises(HTTPException) as exc:
        await check_forum_limits(req, "user1", "post", media_size=settings.FORUM_MEDIA_MAX_BYTES + 1)
    assert exc.value.status_code == 413


@pytest.mark.asyncio
async def test_rate_checks_fail_open_without_redis(monkeypatch):
    monkeypatch.setattr(settings, "FORUM_RATE_LIMIT_PER_MIN", 1)
    monkeypatch.setattr(settings, "FORUM_BURST_LIMIT", 1)
    req = _request(None)
    for _ in range(10):
        await check_forum_limits(req, "user1", "post")


@pytest.mark.asyncio
async def test_scopes_are_isolated(monkeypatch):
    monkeypatch.setattr(settings, "FORUM_RATE_LIMIT_PER_MIN", 1)
    monkeypatch.setattr(settings, "FORUM_BURST_LIMIT", 100)
    req = _request(_FakeRedis())
    await check_forum_limits(req, "user1", "post")
    with pytest.raises(HTTPException):
        await check_forum_limits(req, "user1", "post")
    # Different scope, own key — still allowed.
    await check_forum_limits(req, "user1", "dm")
