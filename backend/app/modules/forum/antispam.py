"""Anti-spam seam (FR-C8, AC-C4 — frozen interface).

Every forum write path calls ``check_forum_limits`` before doing work:
per-user rate caps + burst rejection (429) and the media size cap (413).
T-C2.3 fills the limits on the Redis rate limiter (CONTRACT-RL); until then
this is a pass-through so feature work builds against the final call shape.
"""
from typing import Optional

from fastapi import Request


async def check_forum_limits(
    request: Request,
    user_id: str,
    scope: str,
    media_size: Optional[int] = None,
) -> None:
    """Raise 429 on rate/burst violations, 413 on oversized media.

    scope: the write kind being limited — "post" | "comment" | "dm".
    T-C2.3 implements the limits.
    """
    return None
