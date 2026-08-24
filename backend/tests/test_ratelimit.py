"""Tests for the Redis-backed rate limiter (CONTRACT-RL, T-A3.3)."""
import pytest
from fastapi import HTTPException

from app.core.ratelimit import check_rate_limit, rl_key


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


def test_rl_key_convention():
    assert rl_key("feedback", "1.2.3.4") == "ratelimit:feedback:1.2.3.4"


@pytest.mark.asyncio
async def test_allows_up_to_limit_then_blocks_with_retry_after():
    r = _FakeRedis()
    k = rl_key("feedback", "ip")
    for _ in range(3):
        await check_rate_limit(r, k, limit=3, window_s=60)  # allowed
    with pytest.raises(HTTPException) as exc:
        await check_rate_limit(r, k, limit=3, window_s=60)  # 4th blocked
    assert exc.value.status_code == 429
    assert exc.value.headers["Retry-After"] == "60"


@pytest.mark.asyncio
async def test_expire_set_once_on_first_hit():
    r = _FakeRedis()
    k = rl_key("x", "y")
    await check_rate_limit(r, k, limit=10, window_s=30)
    assert r.ttls[k] == 30  # window TTL applied on the first request


@pytest.mark.asyncio
async def test_fail_open_without_redis():
    # Redis down → allow (no raise), limiter is defense-in-depth.
    for _ in range(100):
        await check_rate_limit(None, rl_key("x", "y"), limit=1, window_s=60)


@pytest.mark.asyncio
async def test_separate_keys_independent():
    r = _FakeRedis()
    await check_rate_limit(r, rl_key("feedback", "a"), limit=1, window_s=60)
    await check_rate_limit(r, rl_key("feedback", "b"), limit=1, window_s=60)  # different key, allowed
    with pytest.raises(HTTPException):
        await check_rate_limit(r, rl_key("feedback", "a"), limit=1, window_s=60)


@pytest.mark.asyncio
async def test_contact_endpoint_429s_after_limit_with_retry_after():
    """A5: end-to-end wiring check on a live route (not just the check_rate_limit
    helper) — a fake redis on app.state.redis.client trips H4's real per-IP
    limiter on /contact (cheapest limited route: 5/600s) and the caller gets a
    429 with Retry-After."""
    from unittest.mock import MagicMock
    from httpx import AsyncClient, ASGITransport
    from app.main import app

    fake_redis = _FakeRedis()
    had_redis = hasattr(app.state, "redis")
    original_redis = app.state.redis if had_redis else None
    app.state.redis = MagicMock(client=fake_redis)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for _ in range(5):
                await client.post("/api/v1/contact", data={"subject": "s", "message": "m"})
            resp = await client.post("/api/v1/contact", data={"subject": "s", "message": "m"})
    finally:
        if had_redis:
            app.state.redis = original_redis
        else:
            del app.state.redis

    assert resp.status_code == 429
    assert "Retry-After" in resp.headers
