"""
Redis-backed JWT denylist (T-A3.6).

Access tokens are stateless JWTs (app.auth.backend.JWTStrategyWithRole) — no
server-side session record — so "revoke on logout" means tracking which
tokens have been explicitly killed, not deleting a session row. logout()
stores a SHA-256 hash of the token here with a TTL equal to its remaining
validity; read paths (JWTStrategyWithRole.read_token, app.auth.deps and the
admin websocket handlers) reject any token found here even though its
signature/expiry still check out.

This replaces the old RefreshTokenStore, which had zero call sites (dead
code) — the app never implemented a refresh-token flow, only long-lived
access tokens. Its store/validate/invalidate-by-user-id API doesn't fit a
denylist anyway (keying revocation by user would kill every other session
for that user, e.g. other devices, which "logout" was never meant to do).
The connection/pool scaffolding is reused as-is; init_redis/close_redis and
the app.state.redis wiring in main.py are unchanged.

Fails open: if Redis is unreachable, revocation checks report "not revoked"
and revoke() is a no-op, so auth keeps working degraded rather than 500ing
every request (matches the app's existing degraded-start philosophy — see
main.py's lifespan). Logged loudly so the outage is visible; the practical
exposure is narrow (a logged-out token stays valid until its natural
expiry, same as before this fix existed).
"""
import hashlib
import logging
from typing import Optional

import redis.asyncio as redis

from app.core.config import settings

logger = logging.getLogger(__name__)

_DENYLIST_PREFIX = "revoked:"


def _key(token: str) -> str:
    return _DENYLIST_PREFIX + hashlib.sha256(token.encode()).hexdigest()


class TokenDenylist:
    """Redis connection pool + revoked-token lookups."""

    def __init__(self, url: str, max_connections: int = 50):
        """Initialize Redis manager with connection pool.

        Args:
            url: Redis connection URL (e.g., redis://localhost:6379)
            max_connections: Maximum pool connections
        """
        self.pool = redis.ConnectionPool.from_url(url, max_connections=max_connections)
        self.client = redis.Redis(connection_pool=self.pool)

    async def revoke(self, token: str, ttl_seconds: int) -> None:
        """Mark a token revoked until it would have expired naturally anyway."""
        await self.client.setex(_key(token), max(int(ttl_seconds), 1), "1")

    async def is_revoked(self, token: str) -> bool:
        return bool(await self.client.exists(_key(token)))

    async def close(self):
        """Close Redis connections and pool."""
        await self.client.close()
        await self.pool.disconnect()


# Global Redis manager instance (initialized in lifespan)
redis_manager: Optional["TokenDenylist"] = None


async def init_redis() -> TokenDenylist:
    """Initialize Redis manager (called during app startup).

    Returns:
        Initialized TokenDenylist instance
    """
    global redis_manager
    redis_manager = TokenDenylist(settings.REDIS_URL)
    return redis_manager


async def close_redis():
    """Close Redis manager (called during app shutdown)."""
    global redis_manager
    if redis_manager is not None:
        await redis_manager.close()
        redis_manager = None


async def revoke_token(token: str, ttl_seconds: int) -> None:
    """Best-effort revoke. Fail-open: swallow Redis errors, see module docstring."""
    if redis_manager is None:
        logger.warning(
            "Logout requested but Redis denylist is unavailable — token "
            "remains valid until it expires naturally (fail-open)"
        )
        return
    try:
        await redis_manager.revoke(token, ttl_seconds)
    except Exception:
        logger.exception(
            "Failed to write token revocation to Redis — token remains valid (fail-open)"
        )


async def is_token_revoked(token: str) -> bool:
    """Best-effort revocation check. Fail-open: see module docstring."""
    if redis_manager is None:
        return False
    try:
        return await redis_manager.is_revoked(token)
    except Exception:
        logger.exception(
            "Redis denylist check failed — treating token as not revoked (fail-open)"
        )
        return False
