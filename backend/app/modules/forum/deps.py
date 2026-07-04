"""Shared forum dependencies (Epic C foundation).

Every forum route is gated on the FEATURE_FORUM capability (NFR-X9/FR-C9)
via the existing `require_feature` factory: flag off → 404, indistinguishable
from the baseline product.
"""
from fastapi import HTTPException, Request, status

from app.auth.deps import get_current_user_from_token
from app.core.deps import require_feature

require_forum = require_feature("forum")


def db_pool(request: Request):
    """The asyncpg pool, or 503 when the DB is down."""
    pool = getattr(request.app.state, "db_pool", None)
    if pool is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database not available"
        )
    return pool


# Re-export so feature modules import all forum-auth needs from one place.
current_user = get_current_user_from_token
