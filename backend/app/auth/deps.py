"""
RBAC (Role-Based Access Control) dependencies for FastAPI.

Provides role-based access control using JWT claims. Roles are embedded in
tokens at login time, enabling fast authorization checks without database lookups.

Role hierarchy: site_admin > user

Per CONTEXT.md decisions:
- 403 Forbidden with "Insufficient permissions" (not 404)
- Roles stored in JWT claims
- Higher roles inherit lower role permissions
"""
import uuid
from typing import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError

from app.core.config import settings
from app.core.redis import is_token_revoked


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/jwt/login")


# Role hierarchy: higher number = more privileges
ROLE_HIERARCHY = {
    "site_admin": 2,
    "user": 1,
}


async def get_current_user_from_token(token: str = Depends(oauth2_scheme)) -> dict:
    """Extract user info from JWT token claims.

    Returns dict with 'sub' (user_id) and 'role' from JWT claims.
    Raises 401 if token is invalid or expired.

    Args:
        token: Bearer token from Authorization header

    Returns:
        JWT payload dict containing 'sub' (user_id), 'role', 'aud', 'exp'

    Raises:
        HTTPException: 401 Unauthorized if token is invalid, expired, or revoked
    """
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=["HS256"],
            audience="fastapi-users:auth"
        )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # T-A3.6: reject tokens killed by /auth/jwt/logout (fail-open if Redis is down)
    if await is_token_revoked(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return payload


async def resolve_site_admin_role(pool, sub: str, jwt_role: str) -> str:
    """M4: re-check a claimed site_admin role against the DB (used by both the
    HTTP role_checker and the admin WS handshake). JWT roles are cached for
    the token/ticket's life, so a demoted admin would otherwise keep access
    until it expires. Falls back to `jwt_role` unchanged when there's no pool,
    the lookup fails, or the DB returns anything other than a non-empty role
    string (e.g. the mocked test pool's fetchval default of 0) — degraded/
    no-DB mode and existing tests keep working exactly as before.
    """
    if pool is None:
        return jwt_role
    try:
        async with pool.acquire(timeout=5.0) as conn:
            db_role = await conn.fetchval("SELECT role FROM users WHERE user_id = $1", uuid.UUID(sub))
        if isinstance(db_role, str) and db_role:
            return db_role
    except Exception:
        pass  # DB hiccup or non-UUID sub — fall back to the JWT claim
    return jwt_role


def require_role(required_role: str) -> Callable:
    """Dependency factory for role-based access control.

    Creates a FastAPI dependency that validates the current user has at least
    the specified role level. Uses role hierarchy so higher roles can access
    endpoints requiring lower roles.

    Args:
        required_role: Minimum role required ('user', 'site_admin')

    Returns:
        Dependency that validates user has sufficient role level.
        Returns the user dict (JWT claims) if authorized.
        Raises 403 with "Insufficient permissions" if role check fails.

    Usage:
        @router.get("/admin", dependencies=[Depends(require_role("site_admin"))])
        async def admin_endpoint():
            ...

        @router.get("/data")
        async def get_data(user: dict = Depends(require_role("user"))):
            # user dict available with 'sub' and 'role'
            ...
    """
    async def role_checker(request: Request, user: dict = Depends(get_current_user_from_token)) -> dict:
        user_role = user.get("role", "user")

        # M4: the only role that matters for privilege escalation is
        # site_admin — re-check it against the DB (see resolve_site_admin_role).
        if required_role == "site_admin":
            pool = getattr(request.app.state, "db_pool", None)
            user_role = await resolve_site_admin_role(pool, user.get("sub"), user_role)

        user_level = ROLE_HIERARCHY.get(user_role, 0)
        required_level = ROLE_HIERARCHY.get(required_role, 0)

        if user_level < required_level:
            # Per CONTEXT.md: Return 403 with "Insufficient permissions"
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions"
            )
        return user

    return role_checker


# Convenience dependencies for common role checks
require_admin = require_role("site_admin")
require_authenticated = require_role("user")
