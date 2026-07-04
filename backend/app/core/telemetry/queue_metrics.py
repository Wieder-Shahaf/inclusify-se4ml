"""Queue telemetry metrics (T-F2.1, CONTRACT-OTEL) — the fairness/scalability/
throughput numbers the graded queue needs visible in Prometheus: how long a
job waited, how long it took to process, how many finished (and how), how
deep the backlog is, and how saturated the shared model-call semaphore is.

get_meter() (see bootstrap.py) returns a no-op meter until setup_telemetry()
installs a real MeterProvider, so every instrument below is a harmless no-op
when telemetry is disabled — call sites never need to guard emission. The
record_*() helpers additionally swallow any exception themselves (wrapped by
_safe): a metrics failure must never fail a job.

Metric names (CONTRACT-OTEL: prefix inclusify_, snake_case) — verbatim for
T-F3.1's dashboards/alerts:

    inclusify_job_wait_seconds        histogram        attrs: client, urgent
    inclusify_job_processing_seconds  histogram        attrs: client
    inclusify_jobs_completed_total    counter          attrs: client, status (done|failed)
    inclusify_queue_depth             up-down counter  no attrs
    inclusify_semaphore_in_use        up-down counter  no attrs
    inclusify_semaphore_capacity      observable gauge no attrs
"""
import logging

from opentelemetry.metrics import Observation, get_meter

from app.core.config import settings

logger = logging.getLogger(__name__)

meter = get_meter("inclusify.queue")

job_wait_seconds = meter.create_histogram(
    "inclusify_job_wait_seconds",
    unit="s",
    description="Time a job spent queued (submitted_at) before a worker picked it up.",
)
job_processing_seconds = meter.create_histogram(
    "inclusify_job_processing_seconds",
    unit="s",
    description="Time a worker spent processing one job (analyze + persist + notify).",
)
jobs_completed_total = meter.create_counter(
    "inclusify_jobs_completed_total",
    description="Jobs that reached a terminal state, by outcome.",
)
# ponytail: a plain per-process counter incremented on enqueue / decremented
# when a worker picks the job up (queued→running), not a Redis-backed gauge —
# simplest thing that's still accurate in the steady state. Decrement lives at
# the queued→running transition (worker.process_job), not at dispatch: the
# dispatcher re-pops a still-'queued' job every round until a worker takes it
# (reprioritize_client re-ZADDs it), so a pop-side decrement would double-count
# under load. Ceiling: drifts from the true Redis index size if a
# process crashes between the two hooks, and doesn't sum across replicas
# (Prometheus sums the counter series itself). Upgrade to an observable gauge
# reading queue:clients/ZSETs only if that drift ever actually matters.
queue_depth = meter.create_up_down_counter(
    "inclusify_queue_depth",
    description="Jobs enqueued but not yet dispatched (this process).",
)
semaphore_in_use = meter.create_up_down_counter(
    "inclusify_semaphore_in_use",
    description="Model-call slots currently held (this process).",
)


def _capacity_callback(options):
    yield Observation(settings.QUEUE_MAX_CONCURRENT)


semaphore_capacity = meter.create_observable_gauge(
    "inclusify_semaphore_capacity",
    callbacks=[_capacity_callback],
    description="Configured QUEUE_MAX_CONCURRENT, read once per scrape.",
)


def _safe(fn):
    def _wrapped(*args, **kwargs):
        try:
            fn(*args, **kwargs)
        except Exception:
            logger.debug("queue metric emit failed", exc_info=True)
    return _wrapped


@_safe
def record_enqueue() -> None:
    queue_depth.add(1)


@_safe
def record_dispatch() -> None:
    queue_depth.add(-1)


@_safe
def record_job_start(client: str, urgent: bool, wait_s: float) -> None:
    job_wait_seconds.record(max(wait_s, 0.0), {"client": client, "urgent": urgent})


@_safe
def record_job_end(client: str, status: str, processing_s: float) -> None:
    job_processing_seconds.record(max(processing_s, 0.0), {"client": client})
    jobs_completed_total.add(1, {"client": client, "status": status})


@_safe
def record_semaphore_acquire() -> None:
    semaphore_in_use.add(1)


@_safe
def record_semaphore_release() -> None:
    semaphore_in_use.add(-1)
