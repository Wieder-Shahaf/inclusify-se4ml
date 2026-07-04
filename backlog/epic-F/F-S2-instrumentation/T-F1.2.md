# T-F1.2 — OTel SDK bootstrap + auto-instrument + trace-context propagation

| Field | Value |
|---|---|
| Epic / Story | F · F-S2 (Instrumentation contract) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 0 |

**Depends on:** T-A4.1 (sidecar client), T-B1.1 (job payload), T-B2.1 (worker) · **Blocks:** T-F2.1, T-F2.2
**Consumes contracts:** CONTRACT-AGENT, CONTRACT-JOBS · **Freezes contract:** CONTRACT-OTEL

### Owns (may edit — exclusive)
- `backend/app/core/telemetry/` (new): SDK bootstrap, resource attributes, span/metric naming conventions, **log `trace_id`/`span_id` injection**, the **Arq `traceparent` inject/extract helper**, a WS-span helper.
- **+ thin propagation hooks** registered at the Arq worker lifecycle (`on_job_start`) and enqueue site — landed **after** T-B2.1/T-A4.1 merge (this is the one task allowed to add a few lines at others' seams, precisely because it sequences after them).

### Reads (context to load — and nothing else)
- `SE4ML_PRD_0_Overview.md` §5 (NFR-X8), §4 (provider-swap philosophy — mirrors `OTEL_EXPORTER_OTLP_ENDPOINT`)
- `SE4ML_PRD_B_Document-Queue.md` §7.1 (Arq), §7.5 (ws push)

### Build
Bootstrap the OTel SDK (OTLP exporter → the Collector from T-F1.1). **Auto-instrument** FastAPI, asyncpg, redis, httpx (the httpx→sidecar hop propagates `traceparent` automatically). The manual work — and the reason this **freezes CONTRACT-OTEL** — is **trace-context propagation across the async queue boundary**: inject `traceparent` into the Arq job on enqueue, extract it in the worker so the worker span is a child of the request span; do the same for the WS push. Define the span/metric naming + resource attrs so T-F2.1/T-F2.2 emit consistently. Inject `trace_id` into structured logs (the log-correlation half of the "traces + metrics, logs = stdout" scope).

### Definition of Done (acceptance test)
- **AC-F2:** a single upload→report flow produces **one connected trace** — request → enqueue → worker → sidecar (httpx) → DB → notify — visible end-to-end in Tempo (no orphaned worker root span).
- Tests: integration asserting the worker span's parent is the request span.

### Out of scope
The stack (T-F1.1), domain metrics (T-F2.1/T-F2.2), dashboards (T-F3.1).

## Status — ✅ done (2026-07-04) — PR #42 (CONTRACT-OTEL frozen)
No-op-when-unset SDK bootstrap; FastAPI/asyncpg/redis/httpx auto-instrumented;
trace_id in logs; traceparent carried across the dispatcher-mediated queue via
a TTL'd Redis key. AC-F2 verified against live Tempo: ONE 34-span trace across
backend+worker (upload → queue.enqueue → queue.dispatch → queue.job →
analysis.provider → ws.push). Review caught HTTP instrumentation landing on a
pre-built middleware stack (zero spans) — fixed + regression-tested.
