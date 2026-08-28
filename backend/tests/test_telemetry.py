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


def test_fastapi_instrument_lands_in_already_built_stack():
    """Regression for the lifespan-ordering trap: setup_telemetry() runs inside
    lifespan startup, by which point Starlette has ALREADY built+cached
    app.middleware_stack. instrument_app() only patches build_middleware_stack,
    so _fastapi_instrument() must invalidate the cached stack or the OTel HTTP
    middleware silently never fires. In-process + throwaway app + local
    uninstrument = no global TracerProvider leak into other tests."""
    from fastapi import FastAPI
    from opentelemetry.instrumentation.asgi import OpenTelemetryMiddleware
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

    app = FastAPI()

    @app.get("/")
    async def _root():
        return {"ok": True}

    # Mimic Starlette caching the stack on the lifespan __call__ (pre-instrument).
    app.middleware_stack = app.build_middleware_stack()

    try:
        telemetry_bootstrap._fastapi_instrument(app)

        # The fix nulls the cache so the next request rebuilds through the patch.
        assert app.middleware_stack is None
        rebuilt = app.build_middleware_stack()

        chain, node = [], rebuilt
        while node is not None and len(chain) < 50:
            chain.append(type(node).__name__)
            if isinstance(node, OpenTelemetryMiddleware):
                break
            node = getattr(node, "app", None)
        assert "OpenTelemetryMiddleware" in chain, chain
    finally:
        FastAPIInstrumentor.uninstrument_app(app)


def test_route_details_survives_included_router_method_mismatch():
    """Regression: fastapi >= 0.137 nests include_router() routes under
    _IncludedRouter (a BaseRoute with no .path). opentelemetry-instrumentation-fastapi
    0.62b1 read .path unguarded on a Match.PARTIAL, so ANY method mismatch — a CORS
    preflight or a plain 405 — raised AttributeError and became a 500 instead of a
    clean CORS/405 response. Fixed by the 0.65b0 bump (upstream's _flatten_routes()).

    Pure function call: no global provider, no server, so it runs under CI's unset
    OTEL_EXPORTER_OTLP_ENDPOINT — the gap that hid this from Backend Tests, since
    that job never installs the instrumentor that owns this code path."""
    from fastapi import APIRouter, FastAPI
    from opentelemetry.instrumentation.fastapi import _get_route_details

    app = FastAPI()
    router = APIRouter()

    @router.post("/analyze")
    async def _analyze():
        return {}

    # include_router() is load-bearing: a route declared directly on the
    # app is a plain Route and never reproduces this.
    app.include_router(router, prefix="/api/v1/analysis")

    scope = {
        "app": app,
        "type": "http",
        "method": "OPTIONS",   # mismatch -> Match.PARTIAL -> the bug
        "path": "/api/v1/analysis/analyze",
        "headers": [],
        "root_path": "",
    }

    # Was: AttributeError. Not raising is the load-bearing assertion.
    assert _get_route_details(scope) == "/api/v1/analysis/analyze"
