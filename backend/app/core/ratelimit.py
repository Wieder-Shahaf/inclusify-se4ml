"""Redis-backed rate limiter (CONTRACT-RL, T-A3.3).

Cross-replica fixed-window counter: INCR a per-key counter and EXPIRE it once
per window. Over the limit → HTTP 429 with a `Retry-After` header (seconds until
the window resets). Reused by Epic C anti-spam (per-user caps, burst detection).

Key convention: ``ratelimit:{scope}:{identifier}`` — use `rl_key()`.

Redis is optional: if it's unavailable the limiter **fails open** (allows the
request) — it's defense-in-depth, not the only control, and a Redis blip must
not lock everyone out.
# ponytail: fixed-window (cheap, one INCR). Boundary bursts are possible; upgrade
# to a sliding-window ZSET only if edge bursts measurably matter.
"""
import logging

from fastapi import HTTPException

logger = logging.getLogger(__name__)


def rl_key(scope: str, identifier: str) -> str:
    """Build a rate-limit key: ratelimit:{scope}:{identifier}."""
    return f"ratelimit:{scope}:{identifier}"


def client_ip(request) -> str:
    """Best-effort client identity for fixed-window limits.
    Behind the edge (Caddy→nginx on the VM, nginx alone locally) the real
    client is the leftmost X-Forwarded-For entry; without a proxy (bare
    uvicorn) there is no XFF and request.client is the client. A client CAN
    spoof XFF to dodge these app-layer limits — the nginx edge zones are the
    floor instead: unspoofable behind the VM edge (Caddy overwrites XFF,
    nginx real_ip trusts only the docker-internal hop); best-effort in bare
    local dev.
    # ponytail: no trusted-proxy plumbing; add uvicorn ProxyHeaders with an
    # explicit trusted-hop list if client IPs ever gate anything stronger
    # than a rate limit.
    """
    xff = request.headers.get("x-forwarded-for", "")
    first = xff.split(",")[0].strip()
    return first or (request.client.host if request.client else "unknown")


async def check_rate_limit(redis_client, key: str, limit: int, window_s: int) -> None:
    """Raise 429 (+ Retry-After) if `key` exceeds `limit` within `window_s`.

    No-op (allows) when redis is unavailable.
    """
    if redis_client is None:
        return
    try:
        count = await redis_client.incr(key)
        if count == 1:
            await redis_client.expire(key, window_s)
    except Exception:
        logger.warning("Rate limiter unavailable — allowing request (fail-open)", exc_info=True)
        return

    if count > limit:
        try:
            ttl = await redis_client.ttl(key)
        except Exception:
            ttl = window_s
        retry_after = ttl if isinstance(ttl, int) and ttl > 0 else window_s
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )


if __name__ == "__main__":
    # ponytail: runnable self-check with a fake async redis (no server needed).
    import asyncio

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

    async def _main():
        r = _FakeRedis()
        k = rl_key("feedback", "1.2.3.4")
        for _ in range(3):
            await check_rate_limit(r, k, limit=3, window_s=60)  # 1,2,3 — all allowed
        try:
            await check_rate_limit(r, k, limit=3, window_s=60)  # 4th — blocked
            raise AssertionError("expected 429")
        except HTTPException as e:
            assert e.status_code == 429 and e.headers["Retry-After"] == "60", e.headers
        await check_rate_limit(None, k, limit=1, window_s=60)  # no redis → fail-open, no raise
        print("OK — limiter blocks over cap with Retry-After and fails open without redis")

    asyncio.run(_main())
