"""
JWT authentication backend for FastAPI Users.

Features:
- Custom JWT strategy that includes role in token claims
- Bearer token transport
- Configurable token expiration
- Logout revocation via Redis denylist (T-A3.6)
"""
from fastapi_users.authentication import (
    AuthenticationBackend,
    BearerTransport,
    JWTStrategy,
)

from app.core.config import settings


class JWTStrategyWithRole(JWTStrategy):
    """JWT strategy that includes user role in token claims.

    Extends the base JWTStrategy to add the user's role to the JWT claims,
    and to make logout actually revoke the token (the base JWTStrategy's
    destroy_token always raises JWTStrategyDestroyNotSupportedError — "a JWT
    can't be invalidated, it's valid until it expires" — which is why
    /auth/jwt/logout used to return 204 without doing anything).
    """

    async def write_token(self, user) -> str:
        """Generate JWT with user_id and role in claims.

        Args:
            user: User object with id and role attributes

        Returns:
            JWT token string

        Note: Calls parent's write_token which handles the standard JWT encoding,
        but we need to add role to the claims. We use a custom encode method.
        """
        from jose import jwt
        import time

        data = {
            "sub": str(user.id),
            "role": getattr(user, "role", "user"),
            "aud": self.token_audience,
            "exp": time.time() + self.lifetime_seconds,
        }
        return jwt.encode(data, self.secret, algorithm="HS256")

    async def read_token(self, token, user_manager):
        """Reject tokens the Redis denylist marks as logged-out.

        Falls back to the base JWTStrategy's normal signature/expiry check
        (and DB user lookup) otherwise — including when Redis is down
        (fail-open, see app.core.redis).
        """
        if token is not None:
            from app.core.redis import is_token_revoked

            if await is_token_revoked(token):
                return None
        return await super().read_token(token, user_manager)

    async def destroy_token(self, token: str, user) -> None:
        """Revoke on logout instead of the base class's unsupported no-op."""
        import time
        from jose import jwt

        from app.core.redis import revoke_token

        try:
            claims = jwt.get_unverified_claims(token)
            ttl_seconds = max(int(claims["exp"] - time.time()), 1)
        except Exception:
            ttl_seconds = self.lifetime_seconds or 3600
        await revoke_token(token, ttl_seconds)


def get_jwt_strategy() -> JWTStrategyWithRole:
    """Create JWT strategy with configured settings."""
    return JWTStrategyWithRole(
        secret=settings.JWT_SECRET,
        lifetime_seconds=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        token_audience=["fastapi-users:auth"],
    )


# Bearer transport for Authorization header
bearer_transport = BearerTransport(tokenUrl="auth/jwt/login")

# Authentication backend combining transport and strategy
auth_backend = AuthenticationBackend(
    name="jwt",
    transport=bearer_transport,
    get_strategy=get_jwt_strategy,
)
