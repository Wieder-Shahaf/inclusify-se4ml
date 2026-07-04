"""Tests for T-F1.2 / CONTRACT-OTEL: telemetry bootstrap + propagation.

Deliberately does NOT exercise the "endpoint configured" path against the
real OTel SDK here: setup_telemetry() installs a process-global
TracerProvider/MeterProvider (set-once, per the OTel API), so doing that
inside the shared test process would leak into every other test module.
The disabled-by-default path (the load-bearing guard) and the failure-guard
path are covered directly instead; propagation is covered via a
manually-constructed SDK TracerProvider that's never installed globally.
"""
import pytest

from app.core.telemetry import bootstrap as telemetry_bootstrap
from app.core.telemetry.bootstrap import setup_telemetry
from app.core.telemetry.propagation import (
    NAMES,
    METRIC_PREFIX,
    SPAN_ANALYSIS_PROVIDER,
    SPAN_FORUM_MODERATION,
    SPAN_QUEUE_DISPATCH,
    SPAN_QUEUE_ENQUEUE,
    SPAN_QUEUE_JOB,
    SPAN_WS_PUSH,
    extract_context,
    inject_traceparent,
    ws_push_span,
)


def test_setup_telemetry_noop_when_endpoint_unset(monkeypatch):
    """AC-F2 default: no endpoint configured -> zero provider installation.
    This is the load-bearing guard — bare uvicorn/tests/CI must see nothing."""
    monkeypatch.setattr(telemetry_bootstrap.settings, "OTEL_EXPORTER_OTLP_ENDPOINT", "")
    monkeypatch.setattr(telemetry_bootstrap, "_initialized", False)
    setup_telemetry("test-service")
    assert telemetry_bootstrap._initialized is False


def test_setup_telemetry_swallows_provider_failure(monkeypatch):
    """Never crash startup (matches the app's degraded-start philosophy):
    a broken provider install logs and returns instead of raising."""
    monkeypatch.setattr(telemetry_bootstrap.settings, "OTEL_EXPORTER_OTLP_ENDPOINT", "http://example.invalid:4318")
    monkeypatch.setattr(telemetry_bootstrap, "_initialized", False)

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated exporter setup failure")

    monkeypatch.setattr(telemetry_bootstrap, "_install_providers", _boom)
    setup_telemetry("test-service")  # must not raise
    assert telemetry_bootstrap._initialized is False


@pytest.mark.asyncio
async def test_app_still_serves_with_telemetry_disabled(test_client):
    """CRITICAL: the existing conftest test_client fixture (and by extension
    the whole suite) must stay green with telemetry off — app.main imports
    and answers requests exactly as before this task."""
    resp = await test_client.get("/")
    assert resp.status_code == 200


def test_propagation_child_span_shares_trace_id():
    """AC-F2 parent-child assertion at unit level: inject_traceparent() inside
    a started span, then extract_context() on the carrier must yield a
    context under which a new span shares the ORIGINAL trace_id — the same
    mechanism that keeps queue.job a child of the request span, not an
    orphaned root. In-memory-only: a TracerProvider that's never installed
    globally, so nothing here touches other tests' telemetry state."""
    from opentelemetry.sdk.trace import TracerProvider

    tracer = TracerProvider().get_tracer("test_telemetry")

    with tracer.start_as_current_span("root") as root_span:
        original_trace_id = root_span.get_span_context().trace_id
        carrier = inject_traceparent()

    assert "traceparent" in carrier

    ctx = extract_context(carrier)
    with tracer.start_as_current_span("child", context=ctx) as child_span:
        assert child_span.get_span_context().trace_id == original_trace_id


def test_extract_context_empty_carrier_is_a_safe_noop():
    """Redis down / job predates telemetry -> {} carrier, not an error."""
    ctx = extract_context({})
    assert ctx is not None


def test_ws_push_span_is_a_context_manager_and_never_raises():
    with ws_push_span("user-123"):
        pass


def test_conventions_frozen_span_names():
    """Doc-freeze (CONTRACT-OTEL): T-F2.1/T-F2.2 reuse these exact names."""
    assert NAMES == {
        "queue.enqueue": SPAN_QUEUE_ENQUEUE,
        "queue.dispatch": SPAN_QUEUE_DISPATCH,
        "queue.job": SPAN_QUEUE_JOB,
        "analysis.provider": SPAN_ANALYSIS_PROVIDER,
        "forum.moderation": SPAN_FORUM_MODERATION,
        "ws.push": SPAN_WS_PUSH,
    }
    assert METRIC_PREFIX == "inclusify_"
