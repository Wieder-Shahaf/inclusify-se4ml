"""Self-check for the structured-logging seam (feeds the Grafana Logs
dashboard). Verifies the JSON formatter carries the bound context fields
(user_id/run_id), that clear() drops them, and that tracebacks are captured —
the load-bearing bits the dashboard's | json filters rely on."""
import json
import logging
import sys

from app.core.logging_config import (
    _ContextFilter,
    _JsonFormatter,
    bind_log_context,
    clear_log_context,
)


def _format(record: logging.LogRecord) -> dict:
    _ContextFilter().filter(record)
    return json.loads(_JsonFormatter("inclusify-test").format(record))


def _info_record(msg="hello %s", args=("world",)) -> logging.LogRecord:
    return logging.LogRecord("app.test", logging.INFO, __file__, 1, msg, args, None)


def test_bound_context_fields_land_in_json():
    clear_log_context()
    bind_log_context(user_id="u1", run_id="r1", job_id="j1")
    out = _format(_info_record())
    assert out["user_id"] == "u1"
    assert out["run_id"] == "r1"
    assert out["job_id"] == "j1"
    assert out["level"] == "INFO"
    assert out["service"] == "inclusify-test"
    assert out["message"] == "hello world"


def test_partial_bind_does_not_clobber_and_none_ignored():
    clear_log_context()
    bind_log_context(user_id="u1")
    bind_log_context(run_id="r1", user_id=None)  # None must not wipe user_id
    out = _format(_info_record())
    assert out["user_id"] == "u1"
    assert out["run_id"] == "r1"


def test_clear_drops_fields():
    clear_log_context()
    bind_log_context(user_id="u1")
    clear_log_context()
    out = _format(_info_record())
    assert "user_id" not in out
    assert "run_id" not in out


def test_exception_traceback_captured():
    clear_log_context()
    try:
        raise ValueError("boom")
    except ValueError:
        record = logging.LogRecord(
            "app.test", logging.ERROR, __file__, 1, "failed", (), sys.exc_info()
        )
    out = _format(record)
    assert "exception" in out
    assert "ValueError: boom" in out["exception"]
