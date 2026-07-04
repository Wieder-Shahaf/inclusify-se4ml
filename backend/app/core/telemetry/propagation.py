"""Trace-context propagation across the queue's process/transport hops
(T-F1.2, CONTRACT-OTEL — frozen by this task; T-F2.1/T-F2.2 build on it).

The document flow crosses three async boundaries that OTel's auto-instrumentation
can't see through on its own: HTTP request -> Redis scheduling index -> Arq job
-> WS notify. Each hop that hands work off to a later hop must carry a W3C
``traceparent`` explicitly so the eventual child span still lands in the
original trace instead of starting a new root:

    inject_traceparent()          -- call while the upstream span is current,
                                      stash the returned dict in whatever the
                                      next hop reads (arq kwargs, a redis key).
    extract_context(carrier)      -- call on the receiving side; start the
                                      next span with context=extract_context(...)
                                      so it becomes a CHILD, not a new root.
    ws_push_span(user_id)         -- context manager for the WS notify site.

Example (queue worker, child of the request span that enqueued the job)::

    with tracer.start_as_current_span(
        SPAN_QUEUE_JOB, context=extract_context(job_kwargs.get("otel") or {})
    ):
        ...

Naming conventions (FROZEN — downstream tasks must reuse, not invent new ones):

Span names, dotted ``<domain>.<action>``:
    queue.enqueue       -- request-side: job handed to the scheduling index
    queue.dispatch      -- dispatcher: job popped off the WFQ index, sent to Arq
    queue.job           -- Arq worker: one job's full lifecycle
    analysis.provider   -- one call to the analysis provider (MockLLM/vLLM)
    forum.moderation    -- one moderation pass over a forum post/comment
    ws.push             -- one per-user WebSocket notify

Metric names: prefix every metric ``inclusify_``, snake_case after that
(e.g. ``inclusify_queue_job_duration_seconds``, ``inclusify_analysis_provider_calls_total``).
"""
import contextlib

from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.propagate import extract, inject

SPAN_QUEUE_ENQUEUE = "queue.enqueue"
SPAN_QUEUE_DISPATCH = "queue.dispatch"
SPAN_QUEUE_JOB = "queue.job"
SPAN_ANALYSIS_PROVIDER = "analysis.provider"
SPAN_FORUM_MODERATION = "forum.moderation"
SPAN_WS_PUSH = "ws.push"

# Doc-freeze: importing this module exposes the full set of span names above,
# so a downstream task can assert against NAMES instead of hardcoding strings.
NAMES = {
    "queue.enqueue": SPAN_QUEUE_ENQUEUE,
    "queue.dispatch": SPAN_QUEUE_DISPATCH,
    "queue.job": SPAN_QUEUE_JOB,
    "analysis.provider": SPAN_ANALYSIS_PROVIDER,
    "forum.moderation": SPAN_FORUM_MODERATION,
    "ws.push": SPAN_WS_PUSH,
}

METRIC_PREFIX = "inclusify_"

# Shared tracer for the manual spans this module wires up. get_tracer() is a
# no-op tracer until setup_telemetry() installs a real TracerProvider, so
# every span below is a harmless no-op when telemetry is disabled.
tracer = trace.get_tracer("inclusify")


def inject_traceparent() -> dict:
    """Snapshot the current span's context as a W3C traceparent carrier dict.
    Empty ``{}`` if there's no current span (telemetry disabled, or nothing
    started a span here) — safe to stash/forward unconditionally."""
    carrier: dict = {}
    inject(carrier)
    return carrier


def extract_context(carrier: dict) -> Context:
    """Rebuild an otel Context from a carrier produced by inject_traceparent().
    An empty/missing carrier yields the current (background) context — starting
    a span under it just makes a new root, never an error."""
    return extract(carrier or {})


@contextlib.contextmanager
def ws_push_span(user_id):
    """Span around one per-user WebSocket notify (SPAN_WS_PUSH)."""
    with tracer.start_as_current_span(
        SPAN_WS_PUSH, attributes={"user_id": str(user_id)}
    ) as span:
        yield span
