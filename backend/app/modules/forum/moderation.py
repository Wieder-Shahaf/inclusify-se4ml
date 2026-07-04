"""Pre-publish moderation seam (FR-C7, AC-C3 — frozen interface).

Every forum write path (post/comment/DM) calls ``moderate_or_raise(text)``
before persisting. T-C2.1 fills the verdict logic (lexicon + provider
classify on the shared model semaphore); until then this is a pass-through
so feature work builds against the final call shape.
"""
from fastapi import HTTPException, status


class ModerationRejected(HTTPException):
    """Raised when content is blocked pre-publish; carries a clear reason (AC-C3)."""

    def __init__(self, reason: str):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "moderation_blocked", "reason": reason},
        )


async def moderate_or_raise(text: str) -> None:
    """Block harmful content before publish. T-C2.1 implements the verdict."""
    return None
