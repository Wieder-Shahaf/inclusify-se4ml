"""Shared FastAPI dependencies for cross-cutting concerns (see app/db/deps.py,
app/auth/deps.py for sibling per-area dependencies)."""
from fastapi import HTTPException

from app.core.config import settings


def require_feature(flag: str):
    """Dependency factory: 404s when the named feature flag is off (NFR-X9).

    404 (not 403) keeps flag-off indistinguishable from the baseline product —
    the route simply doesn't exist, matching the pre-Epic-B/C API surface.

    Usage:
        @router.post("/upload/batch", dependencies=[Depends(require_feature("queue"))])
    """
    attr = f"FEATURE_{flag.upper()}"

    async def _check() -> None:
        if not getattr(settings, attr, False):
            raise HTTPException(status_code=404, detail="Not Found")

    return _check
