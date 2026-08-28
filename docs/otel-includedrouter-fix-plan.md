# Fix plan: OTel instrumentation crashes on every method mismatch

**Status:** confirmed, reproduced live against the running stack on 2026-08-28.
**Owner:** Barak · **Estimated effort:** ~30 min · **Rollback:** revert 8 version pins.

A pinned OpenTelemetry version predates FastAPI 0.141's router internals. Every CORS
preflight and every 405 returns 500 instead. The fix is a version bump plus one
regression test.

---

## 1. What actually breaks

The trigger is a **partial route match** — the path matches but the HTTP method
doesn't. That covers CORS preflights *and* every ordinary 405. Measured against the
running stack, through nginx on port 80:

| Request | Expected | Actual |
| --- | --- | --- |
| `OPTIONS /api/v1/analysis/analyze` + `Origin` | 200 | **500** |
| `OPTIONS` — no `Origin` header at all | 200 | **500** |
| `GET` on a POST-only route | 405 | **500** |
| `PUT` / `DELETE` on a POST-only route | 405 | **500** |
| `POST` valid (control) | 422 | 422 ✅ |

The last row matters: **normal traffic is fine.** Upload and Analyze work. Only
non-matching methods break, so this is not an Epic A outage — unless a browser ever
issues a genuine cross-origin preflight, which would then fail.

```
AttributeError: '_IncludedRouter' object has no attribute 'path'
  File ".../opentelemetry/instrumentation/fastapi/__init__.py", line 490,
    in _get_route_details
      route = starlette_route.path
```

### Root cause

In `_get_route_details`, the `Match.FULL` branch *is* wrapped in
`try/except AttributeError`. The `Match.PARTIAL` branch on line 490 is not.

FastAPI >= 0.137 keeps routers added via `include_router()` as lazy `_IncludedRouter`
nodes — a `BaseRoute` with no `.path` — and those return `Match.PARTIAL` on a method
mismatch.

> `_instrument_guarded` in `backend/app/core/telemetry/bootstrap.py` wraps only the
> *installation* of instrumentation at startup, not the per-request span computation.
> The module's degraded-start philosophy offers no protection here.

---

## 2. Why nobody caught it

Two CI jobs, two different blind spots — neither of which is the
same-origin-nginx explanation:

- **Backend Tests** (`.github/workflows/ci.yml:58`) runs `python -m pytest tests/`
  bare — no compose, so `OTEL_EXPORTER_OTLP_ENDPOINT` is genuinely unset and
  `setup_telemetry()` no-ops. `backend/tests/test_cors.py` already issues three
  `OPTIONS` preflights, and they pass **vacuously**: the OTel middleware that crashes
  is never installed.
- **Queue Stress Test** (`.github/workflows/ci.yml:224`) runs the real compose stack,
  where telemetry *is* on — but it only POSTs to `/upload/batch`. It never sends an
  `OPTIONS` or a mismatched method, so it never reaches the broken branch.

`.github/workflows/deploy.yml:133` exports `http://otel-collector:4318` explicitly,
so **the VM has telemetry on and the bug is live there.**

---

## 3. The fix

### Step 1 — Bump the pins

`backend/requirements.txt`, lines 36–43. Upstream already fixed this in `0.65b0` by
adding `_flatten_routes()`, whose docstring names our exact cause. Don't hand-write a
guard.

```diff
-opentelemetry-api==1.41.1
-opentelemetry-sdk==1.41.1
-opentelemetry-exporter-otlp-proto-http==1.41.1
-opentelemetry-instrumentation-fastapi==0.62b1
-opentelemetry-instrumentation-asyncpg==0.62b1
-opentelemetry-instrumentation-redis==0.62b1
-opentelemetry-instrumentation-httpx==0.62b1
-opentelemetry-instrumentation-logging==0.62b1
+opentelemetry-api==1.44.0
+opentelemetry-sdk==1.44.0
+opentelemetry-exporter-otlp-proto-http==1.44.0
+opentelemetry-instrumentation-fastapi==0.65b0
+opentelemetry-instrumentation-asyncpg==0.65b0
+opentelemetry-instrumentation-redis==0.65b0
+opentelemetry-instrumentation-httpx==0.65b0
+opentelemetry-instrumentation-logging==0.65b0
```

> **All eight move together.** OTel core and instrumentation are paired releases:
> SDK `1.44.0` corresponds to instrumentation `0.65b0`. Bumping only the FastAPI
> package will fail dependency resolution.

### Step 2 — Add the regression test

Append to `backend/tests/test_telemetry.py`. It calls the function directly — no HTTP
server, no global `TracerProvider`, no exporter. That keeps it green in CI even with
telemetry off, which is precisely the gap that hid the bug.

```python
def test_route_details_survives_included_router_method_mismatch():
    """Regression: fastapi >= 0.137 nests include_router() routes under
    _IncludedRouter (a BaseRoute with no .path). otel 0.62b1 read .path
    unguarded on a Match.PARTIAL, so ANY method mismatch — a CORS
    preflight or a plain 405 — raised AttributeError and became a 500.

    Pure function call: no global provider, no server, so it runs under
    CI's unset OTEL_EXPORTER_OTLP_ENDPOINT."""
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
```

> **If the assertion trips:** the crash was verified on the current pin, but `0.65b0`
> could not be executed locally. If the bumped version returns a different-but-sane
> value, adjust the equality — what must hold is that **it does not raise**. Confirm
> the test fails before the bump and passes after; if it passes on the old pin,
> something is wrong with the test, not the diagnosis.

### Step 3 — Verify against the running stack

The unit test pins the defect; these three curls prove the user-visible behavior.

```bash
docker compose build backend && docker compose up -d backend worker

# full suite: the bump touches asyncpg, redis, httpx and the worker too
docker compose exec backend pytest tests/ -q

# expect 200 — CORS preflight
curl -s -o /dev/null -w '%{http_code}\n' -X OPTIONS \
  http://localhost/api/v1/analysis/analyze \
  -H 'Origin: http://localhost:3000' -H 'Access-Control-Request-Method: POST'

# expect 405 — clean method mismatch, not 500
curl -s -o /dev/null -w '%{http_code}\n' -X GET \
  http://localhost/api/v1/analysis/analyze

# expect 422 — control, must not regress
curl -s -o /dev/null -w '%{http_code}\n' -X POST \
  http://localhost/api/v1/analysis/analyze
```

Also confirm `docker compose logs backend` shows `OTel telemetry enabled` and no
instrumentation warnings — a silently failed instrumentor would make the curls pass
for the wrong reason.

### Step 4 — Check the two API surfaces the bump touches

SDK `1.41.1 -> 1.44.0` is three minor versions. The APIs used in `bootstrap.py`
(`TracerProvider`, `BatchSpanProcessor`, `OTLPSpanExporter`,
`PeriodicExportingMetricReader`, `MeterProvider`, `Resource.create`) are stable, but
two things are worth eyeballing:

- `LoggingInstrumentor().instrument(set_logging_format=True,
  enable_log_auto_instrumentation=False)` — confirm both kwargs are still accepted,
  or JSON log correlation loses `trace_id`/`span_id` silently.
- Grafana/Tempo still receiving spans after the bump — the collector is on `0.110.0`
  and the OTLP/HTTP wire format is stable, but a smoke check beats an assumption.

---

## 4. Separate finding: the documented opt-out doesn't work

Three places claim an empty `OTEL_EXPORTER_OTLP_ENDPOINT` disables telemetry:

```
docker-compose.yml:18   "Set ... an empty OTEL_EXPORTER_OTLP_ENDPOINT to opt back out."
docker-compose.yml:170  "set this empty to run backend+worker exporter-free"
.env.example:115        "Empty = telemetry disabled"
```

It doesn't. The substitution is
`${OTEL_EXPORTER_OTLP_ENDPOINT:-http://otel-collector:4318}`, and `:-` substitutes
the default when the variable is unset **or empty**. An empty value in `.env`
therefore yields the collector URL, not an opt-out. Verified on the running
container:

```console
$ grep OTEL .env
OTEL_EXPORTER_OTLP_ENDPOINT=            # empty

$ docker exec ...backend-1 sh -c 'echo "[$OTEL_EXPORTER_OTLP_ENDPOINT]"'
[http://otel-collector:4318]            # not empty

$ docker logs ...backend-1 | grep telemetry
"OTel telemetry enabled: endpoint=http://otel-collector:4318"
```

**Fix the prose, not the substitution.** The current behavior is the one we want —
`docker compose --profile dev up` is documented to bring up Grafana and Tempo, and
the shipped `.env.example` is empty, so switching to `${VAR-default}` would silently
turn observability off for everyone. Correct the three comments to say: *compose
always enables telemetry; run bare uvicorn to opt out.*

---

## 5. Rollback

Revert the eight pins. Nothing else changes — no migration, no state. The bug
degrades non-matching methods to 500; it is not a data-loss or security issue, so a
revert is safe to sit on until the bump is re-attempted.

---

## 6. Two things to avoid

- **Don't patch the symptom.** Wrapping the span-details call in `try/except`, or
  monkeypatching `_get_route_details`, buys the same outcome while pinning us to a
  stale OTel and hiding the next incompatibility. The upstream fix exists; take it.
- **Don't add a CORS test and call it done.** The framing as a CORS bug is
  misleading — `test_cors.py` would still miss it: the job that runs it has telemetry
  disabled, and the real trigger is any method mismatch, not the `Origin` header.

---

*Verified against `inclusify-se4ml-backend-1` on 2026-08-28: reproduced directly and
through nginx, traceback matched from container logs, minimal reproducer isolated to
`include_router()`, and the upstream `_flatten_routes()` fix in `0.65b0` confirmed to
address this exact root cause. No application code was changed.*
