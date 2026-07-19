"""Structured (JSON) logging with request/run context — feeds the Grafana
"Logs" dashboard (Loki) so every backend/worker line is filterable by user_id
and run_id.

One StreamHandler on the root logger. A ContextVar carries per-request /
per-job fields (user_id, run_id, job_id, document_id, client_id) that a
logging.Filter copies onto every LogRecord, so downstream code logs those ids
without threading them through call signatures. Loki filters on them at QUERY
time (| json | user_id="..."); they are deliberately NOT Loki labels
(high cardinality would explode the index).

LOG_FORMAT=json emits one JSON object per line (default in Docker/compose;
tracebacks land in a single "exception" field). LOG_FORMAT=console (the code
default) keeps the old human format for bare `uvicorn`/pytest.

Trace correlation: when OpenTelemetry is enabled, its LoggingInstrumentor
record factory adds otelTraceID/otelSpanID to each record; the JSON formatter
picks them up as trace_id/span_id (absent/all-zero when OTel is off).
"""
import contextvars
import json
import logging
import os
import sys
from datetime import datetime

# The context fields carried per async task (request or worker job). Kept small
# and low-churn — add here only if a new id is worth filtering logs on.
_CONTEXT_FIELDS = ("user_id", "run_id", "job_id", "document_id", "client_id")

_log_context: contextvars.ContextVar[dict] = contextvars.ContextVar(
    "log_context", default={}
)


def bind_log_context(**fields) -> None:
    """Attach fields (user_id/run_id/...) to every log line emitted in this
    async context. Values are stringified; None values are ignored so a partial
    bind never clobbers an earlier one."""
    current = dict(_log_context.get())
    current.update({k: str(v) for k, v in fields.items() if v is not None})
    _log_context.set(current)


def clear_log_context() -> None:
    """Reset the context (call at the start of a worker job so ids don't leak
    across jobs that happen to reuse a context)."""
    _log_context.set({})


class _ContextFilter(logging.Filter):
    """Copy the current ContextVar fields onto the record so both formatters
    (and any future handler) can read them."""

    def filter(self, record: logging.LogRecord) -> bool:
        ctx = _log_context.get()
        for field in _CONTEXT_FIELDS:
            if not hasattr(record, field):
                setattr(record, field, ctx.get(field))
        return True


class _JsonFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created).astimezone().isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "service": self.service,
            "message": record.getMessage(),
        }
        for field in _CONTEXT_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        # OTel record factory (when telemetry is on) sets these; skip the
        # all-zero sentinels it uses when there's no active span.
        for otel_attr, key in (("otelTraceID", "trace_id"), ("otelSpanID", "span_id")):
            value = getattr(record, otel_attr, None)
            if value and value.strip("0"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        elif record.exc_text:
            payload["exception"] = record.exc_text
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(service_name: str = "inclusify") -> None:
    """Install the single root handler for this process. Replaces the old
    logging.basicConfig; safe to call again (the worker re-asserts it in
    on_startup after arq installs its own handlers)."""
    fmt = os.getenv("LOG_FORMAT", "console").lower()
    level = os.getenv("LOG_LEVEL", "INFO").upper()

    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(_ContextFilter())
    if fmt == "json":
        handler.setFormatter(_JsonFormatter(service_name))
    else:
        handler.setFormatter(logging.Formatter("%(levelname)s [%(name)s] %(message)s"))

    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)
    root.addHandler(handler)

    # Azure SDK request logging is noisy at INFO — keep it at WARNING (was set
    # in blob_storage.py; harmless to reassert here so it holds in the worker too).
    logging.getLogger("azure.core.pipeline.policies.http_logging_policy").setLevel(
        logging.WARNING
    )
    # arq configures its own logger+handler at CLI start; neutralise it so its
    # job-lifecycle lines propagate through our root handler once (structured),
    # not twice. No-op in the API process where the arq logger is unused.
    arq_logger = logging.getLogger("arq")
    arq_logger.handlers.clear()
    arq_logger.propagate = True


# ponytail: request_id / broad per-request user_id binding via a pure-ASGI
# middleware would widen coverage, but BaseHTTPMiddleware drops contextvars
# across its task boundary — so binding is done directly in the handlers/worker
# that own the run flow (analyze, upload_batch, process_analysis). Add a pure
# ASGI middleware only if you need every endpoint's logs tagged.
