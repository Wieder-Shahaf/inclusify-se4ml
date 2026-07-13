"""Forum-quality metrics (T-F2.2, AC-F3 forum half).

Naming follows the frozen conventions in propagation.py: ``inclusify_`` prefix,
snake_case. Instruments via the plain OTel API ``metrics.get_meter()`` — same
pattern as propagation.py's module-level ``tracer`` — which is a documented
no-op until bootstrap.setup_telemetry() installs a real MeterProvider, so
every emit call below is safe (never raises) whether telemetry is on or off.
"""
from opentelemetry import metrics

_meter = metrics.get_meter("inclusify.forum")

_moderation_latency = _meter.create_histogram(
    "inclusify_moderation_latency_seconds",
    unit="s",
    description="moderate_or_raise total duration, by outcome",
)
_moderation_blocked_total = _meter.create_counter(
    "inclusify_moderation_blocked_total",
    description="Moderation rejections, by stage",
)
_moderation_semaphore_wait_seconds = _meter.create_histogram(
    "inclusify_moderation_semaphore_wait_seconds",
    unit="s",
    description="Time moderation waited to acquire the shared model-call slot (AC-C5)",
)
_ratelimit_rejected_total = _meter.create_counter(
    "inclusify_ratelimit_rejected_total",
    description="Forum writes rejected by the rate limiter, by scope",
)
_upload_rejected_oversize_total = _meter.create_counter(
    "inclusify_upload_rejected_oversize_total",
    description="Forum media rejected for exceeding the size cap, by scope",
)
_forum_actions_total = _meter.create_counter(
    "inclusify_forum_actions_total",
    description="Successful forum writes by action (post|comment|dm|reaction) — live engagement rate.",
)


def record_moderation_latency(seconds: float, outcome: str) -> None:
    _moderation_latency.record(seconds, {"outcome": outcome})


def record_moderation_blocked(stage: str) -> None:
    _moderation_blocked_total.add(1, {"stage": stage})


def record_semaphore_wait(seconds: float) -> None:
    _moderation_semaphore_wait_seconds.record(seconds)


def record_ratelimit_rejected(scope: str) -> None:
    _ratelimit_rejected_total.add(1, {"scope": scope})


def record_upload_rejected_oversize(scope: str) -> None:
    _upload_rejected_oversize_total.add(1, {"scope": scope})


def record_forum_action(action: str) -> None:
    """Count one successfully persisted forum write. Call after the INSERT
    commits (past moderation + rate limits) so the rate reflects real activity."""
    _forum_actions_total.add(1, {"action": action})
