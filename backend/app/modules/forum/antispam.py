"""Anti-spam seam (FR-C8, AC-C4 — frozen interface).

Every forum write path calls ``check_forum_limits`` before doing work:
per-user rate caps + burst rejection (429) and the media size cap (413).
T-C2.3 fills the limits on the Redis rate limiter (CONTRACT-RL).
"""
from typing import Optional

from fastapi import HTTPException, Request

from app.core.config import settings
from app.core.ratelimit import check_rate_limit, rl_key
from app.core.telemetry.forum_metrics import (
    record_ratelimit_rejected,
    record_upload_rejected_oversize,
)


async def check_forum_limits(
    request: Request,
    user_id: str,
    scope: str,
    media_size: Optional[int] = None,
) -> None:
    """Raise 429 on rate/burst violations, 413 on oversized media.

    scope: the write kind being limited — "post" | "comment" | "dm".
    """
    # Cheap local check first — no redis round trip, and not fail-open (a
    # missing/down limiter must not let oversized media through).
    if media_size is not None and media_size > settings.FORUM_MEDIA_MAX_BYTES:
        record_upload_rejected_oversize(scope)
        raise HTTPException(
            status_code=413,
            detail=f"Media exceeds the {settings.FORUM_MEDIA_MAX_BYTES // (1024 * 1024)}MB limit.",
        )

    # app.state.redis is the TokenDenylist wrapper; the raw client lives at
    # .client (same accessor the feedback limiter uses).
    redis_client = getattr(getattr(request.app.state, "redis", None), "client", None)

    # Per-scope per-user cap. Wrapped separately from the burst check below so
    # each 429 is attributed to the check that actually raised it, rather than
    # guessed from the exception (T-F2.2).
    try:
        await check_rate_limit(
            redis_client,
            rl_key(f"forum:{scope}", user_id),
            limit=settings.FORUM_RATE_LIMIT_PER_MIN,
            window_s=60,
        )
    except HTTPException:
        record_ratelimit_rejected(scope)
        raise

    # Burst guard: tighter window shared across all of the user's forum writes.
    try:
        await check_rate_limit(
            redis_client,
            rl_key("forum:burst", user_id),
            limit=settings.FORUM_BURST_LIMIT,
            window_s=settings.FORUM_BURST_WINDOW_S,
        )
    except HTTPException:
        record_ratelimit_rejected("burst")
        raise
