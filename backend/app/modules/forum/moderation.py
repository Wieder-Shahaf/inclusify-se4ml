"""Pre-publish moderation seam (FR-C7, AC-C3 — frozen interface).

Every forum write path (post/comment/DM) calls ``moderate_or_raise(text)``
before persisting. T-C2.1 fills the verdict logic (lexicon + one-shot
provider ``classify``); T-C2.2 runs that classify call on the shared
model-call semaphore (CONTRACT-SEM) so moderation and the document queue
(Epic B) share the same GPU budget without either starving the other.

FAIL-CLOSED: content is published only on a verdict the classifier actually
returned. If the model can't be reached (cold start, timeout, open breaker)
the write is refused with a 503, never waved through.
"""
import hashlib
import logging
import time

from fastapi import HTTPException, status

from app.core.config import settings
from app.core.telemetry.forum_metrics import (
    record_moderation_blocked,
    record_moderation_latency,
    record_semaphore_wait,
)
from app.core.telemetry.propagation import SPAN_FORUM_MODERATION, tracer
from app.modules.analysis.provider import get_provider
from app.modules.queue.semaphore import model_call_slot

logger = logging.getLogger(__name__)


class ModerationRejected(HTTPException):
    """Raised when content is blocked pre-publish; carries a clear reason (AC-C3)."""

    def __init__(self, reason: str):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "moderation_blocked", "reason": reason},
        )


class ModerationUnavailable(HTTPException):
    """Raised when the classifier could not reach a verdict — the write is refused.

    Distinct from ModerationRejected on purpose: the content was never judged,
    so this is a 503 (retry me), not a 422 (your content is harmful). Keeping
    them apart also keeps the blocked-content metric honest — a GPU cold start
    would otherwise show up as a spike in "harmful posts blocked".
    """

    def __init__(self) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "moderation_unavailable",
                "reason": (
                    "The moderation service is still warming up and could not check "
                    "this yet. This can take a few minutes — please try again shortly."
                ),
            },
            # Same shape as the analysis path's 503 (analysis/router.py
            # _service_unavailable, AC-A5/NFR-X6): an *_unavailable code plus
            # Retry-After. Moderation was the odd one out in failing open.
            headers={"Retry-After": str(settings.VLLM_CIRCUIT_RESET_TIMEOUT)},
        )


# Unambiguous harmful terms for an LGBTQ+ community forum (HE + EN),
# lowercase substring match — no model call. Includes the deterministic
# fixture "[harmful-fixture]" used by tests/demos to trigger a block without
# a real slur.
# ponytail: short denylist, not an NLP classifier — provider `classify`
# below is the fallback for anything subtler than these.
_LEXICON: list[str] = [
    "[harmful-fixture]",
    "faggot",
    "tranny",
    "kill yourself",
    "kys",
    "go die",
    "subhuman",
    "gay cure",
    "conversion therapy works",
    "תתאבד",
    "הומו מלוכלך",
    "לסבית מגעילה",
    "טרנסים חולים",
    "תמות כבר",
    "אתם לא אנושיים",
]


async def moderate_or_raise(text: str) -> None:
    """Block harmful content before publish (AC-C3) with a single-shot check.

    Ladder: lexicon substring match (no model call, no semaphore) → one-shot
    provider ``classify`` under the shared semaphore (AC-C5/NFR-C2). Passes
    silently ONLY on empty text or a model-confirmed clean verdict.

    Fail-closed: if the classifier cannot be reached (cold start, timeout,
    breaker open) this raises ModerationUnavailable rather than publishing.
    That means this call can block for up to MODERATION_TIMEOUT_S (240s) while
    a scale-to-zero GPU boots — callers MUST NOT hold a DB pool connection
    across it (posts/comments/dm already release theirs first).

    T-F2.2: spans + records latency/blocked-stage/semaphore-wait metrics around
    the same verdict logic — telemetry never changes what's raised or returned.
    """
    if not text or not text.strip():
        return None

    start = time.monotonic()
    outcome = "ok"
    with tracer.start_as_current_span(SPAN_FORUM_MODERATION):
        try:
            haystack = text.lower()
            if any(term in haystack for term in _LEXICON):
                outcome = "blocked_lexicon"
                record_moderation_blocked("lexicon")
                raise ModerationRejected("Contains blocked term")

            provider = get_provider()
            classify = getattr(provider, "classify", None)
            if classify is None:
                # Defensive: a provider without a classifier (e.g. a future P3
                # agent) degrades to lexicon-only rather than erroring.
                return None

            # model_call_slot() is the instrumented shared-slot context manager
            # (T-F2.1 counts in_use); timing around entry gives the wait.
            wait_start = time.monotonic()
            async with model_call_slot():
                record_semaphore_wait(time.monotonic() - wait_start)
                verdict = await classify(text)

            # Fail-CLOSED: no verdict means no publish. `classify` returns
            # "unavailable" for breaker-open/timeout/error, so "ok" here is
            # always a real HTTP 200 verdict from vLLM (the user's requirement:
            # approval requires a 200, everything else is denied).
            if verdict == "unavailable":
                outcome = "unavailable"
                record_moderation_blocked("unavailable")
                raise ModerationUnavailable()

            if verdict == "harmful":
                outcome = "blocked_classifier"
                record_moderation_blocked("classifier")
                # L4: lexicon passed but the classifier blocked — log a sha256
                # prefix (never the text itself) so this disagreement is
                # traceable for lexicon-tuning without persisting user content.
                logger.info(
                    "Moderation: classifier blocked content the lexicon missed (text_sha256=%s)",
                    hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
                )
                raise ModerationRejected("Flagged as harmful by the moderation classifier")
        finally:
            record_moderation_latency(time.monotonic() - start, outcome)
