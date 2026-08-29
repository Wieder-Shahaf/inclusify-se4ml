"""OpenTelemetry SDK bootstrap (T-F1.2, CONTRACT-OTEL).

Telemetry is OFF by default: ``OTEL_EXPORTER_OTLP_ENDPOINT`` unset/empty means
``setup_telemetry()`` is a no-op — no TracerProvider/MeterProvider ever
installed, so bare uvicorn, pytest, and CI see exactly today's behavior with
zero exporter noise. Compose dev sets the endpoint to the otel-collector;
that env var is the only difference between local dev and CI/tests. This
no-op-when-unset guard is the load-bearing design point of the whole module —
everything else (auto-instrumentation, log correlation) hangs off it.

Call once per process, as early as practical:
  - app.main's lifespan startup:     setup_telemetry("inclusify-backend", app)
  - the Arq worker's on_startup:     setup_telemetry("inclusify-worker")

Every instrumentor is wired independently and guarded — one failing
integration (e.g. a version mismatch) logs a warning and never takes the
process down, matching the rest of the app's degraded-start philosophy
(see app/main.py's lifespan).
"""
import logging
import os
import socket

from app.core.config import settings

logger = logging.getLogger(__name__)

_initialized = False


def setup_telemetry(service_name: str, app=None) -> None:
    """Bootstrap tracing + metrics export for this process.

    No-op when settings.OTEL_EXPORTER_OTLP_ENDPOINT is falsy. Safe to call
    more than once per process (e.g. worker on_startup running again after a
    reconnect) — the provider setup only happens the first time; a later call
    still runs FastAPI instrumentation if it's now passed an ``app`` it didn't
    have before.
    """
    global _initialized

    endpoint = settings.OTEL_EXPORTER_OTLP_ENDPOINT
    if not endpoint:
        return

    if _initialized:
        _instrument_fastapi(app)
        return

    try:
        _install_providers(service_name, endpoint)
    except Exception:
        logger.warning(
            "OTel provider setup failed for endpoint=%s — continuing without telemetry",
            endpoint, exc_info=True,
        )
        return

    _initialized = True
    _instrument_fastapi(app)
    _instrument_guarded("asyncpg", _instrument_asyncpg)
    _instrument_guarded("redis", _instrument_redis)
    _instrument_guarded("httpx", _instrument_httpx)
    _instrument_guarded("logging", _instrument_logging)
    logger.info("OTel telemetry enabled: service=%s endpoint=%s", service_name, endpoint)


def _install_providers(service_name: str, endpoint: str) -> None:
    from opentelemetry import metrics, trace
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    base = endpoint.rstrip("/")
    resource = Resource.create({
        "service.name": service_name,
        "service.version": os.environ.get("GIT_COMMIT") or "unknown",
        # Per-replica identity so `docker compose up --scale backend=N` shows N
        # distinct series in Grafana instead of collapsing into one. In Docker
        # HOSTNAME is the container id; falls back to the OS hostname.
        "service.instance.id": os.environ.get("HOSTNAME") or socket.gethostname(),
    })

    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{base}/v1/traces"))
    )
    trace.set_tracer_provider(tracer_provider)

    reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=f"{base}/v1/metrics")
    )
    metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))


def _instrument_guarded(name: str, fn) -> None:
    try:
        fn()
    except Exception:
        logger.warning("OTel auto-instrumentation for %s failed", name, exc_info=True)


def _instrument_fastapi(app) -> None:
    if app is None:
        return
    _instrument_guarded("fastapi", lambda: _fastapi_instrument(app))


def _patch_otel_route_details_for_included_routers() -> None:
    """Work around a crash in opentelemetry-instrumentation-fastapi's route
    lookup on this fastapi version's ``_IncludedRouter`` wrapper.

    fastapi==0.141.1 wraps routers added via ``include_router`` (every
    ``/api/v1/<feature>`` mount in main.py) in a ``fastapi.routing._IncludedRouter``
    that has no ``.path`` attribute. opentelemetry-instrumentation-fastapi==0.62b1's
    ``_get_route_details`` already guards the FULL-match branch against that
    (AttributeError -> falls back to scope["path"]), but the PARTIAL-match
    branch — hit on every method that isn't registered on the matched route,
    e.g. a CORS preflight OPTIONS against a POST-only endpoint — has no such
    guard and raises, crashing the ASGI call before CORSMiddleware ever runs.
    That turns every cross-origin OPTIONS to a sub-router route (analyze,
    ingestion/upload, ...) into a 500 the browser reports as a CORS failure.
    Mirrors the library's own FULL-match fallback for the PARTIAL branch.
    Safe to drop once upstream ships a fix for newer fastapi routers.
    """
    import opentelemetry.instrumentation.fastapi as _mod
    from starlette.routing import Match, Route

    def _get_route_details(scope):
        app = scope["app"]
        route = None
        for starlette_route in app.routes:
            match, _ = (
                Route.matches(starlette_route, scope)
                if isinstance(starlette_route, Route)
                else starlette_route.matches(scope)
            )
            if match == Match.FULL:
                try:
                    route = starlette_route.path
                except AttributeError:
                    route = scope.get("path")
                break
            if match == Match.PARTIAL:
                try:
                    route = starlette_route.path
                except AttributeError:
                    route = scope.get("path")
        return route

    _mod._get_route_details = _get_route_details


def _fastapi_instrument(app) -> None:
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    _patch_otel_route_details_for_included_routers()
    FastAPIInstrumentor.instrument_app(app)
    # We're called from lifespan startup, and Starlette has ALREADY built and
    # cached app.middleware_stack on the lifespan __call__ that got us here.
    # instrument_app only patches build_middleware_stack (it doesn't touch a
    # live stack), so without this the OTel HTTP middleware never lands in the
    # running stack — server spans would silently never fire. Nulling the cache
    # makes the next request rebuild through the patched builder. Harmless if
    # the stack wasn't built yet (None -> None).
    app.middleware_stack = None


def _instrument_asyncpg() -> None:
    from opentelemetry.instrumentation.asyncpg import AsyncPGInstrumentor
    AsyncPGInstrumentor().instrument()


def _instrument_redis() -> None:
    from opentelemetry.instrumentation.redis import RedisInstrumentor
    RedisInstrumentor().instrument()


def _instrument_httpx() -> None:
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    HTTPXClientInstrumentor().instrument()


def _instrument_logging() -> None:
    """Patch the logging record factory to carry otelTraceID/otelSpanID on
    every record — only reached when telemetry is enabled.

    The format itself is owned by app.core.logging_config (_JsonFormatter reads
    those attrs as trace_id/span_id), so we do NOT rewrite handler formatters
    here — doing so would clobber the JSON handler.

    set_logging_format=True is required for the record factory to actually
    populate otelTraceID/otelSpanID (default False leaves them unset).
    enable_log_auto_instrumentation=False skips the OTel Logs SDK bridge
    handler — we correlate ids into our own stdout format, not a separate
    log-export pipeline.
    """
    from opentelemetry.instrumentation.logging import LoggingInstrumentor
    LoggingInstrumentor().instrument(
        set_logging_format=True, enable_log_auto_instrumentation=False
    )
