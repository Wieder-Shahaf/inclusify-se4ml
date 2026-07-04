# T-F2.1 — Queue telemetry: fairness/scalability metrics + dispatch spans

| Field | Value |
|---|---|
| Epic / Story | F · F-S3 (Queue telemetry) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no (but produces the AC-B2/AC-B3 evidence) |
| Wave | 2 |

**Depends on:** T-F1.2 (OTel contract), T-B2.2, T-B2.3, T-B2.4 (the scheduler/dispatcher/semaphore to instrument) · **Blocks:** T-F3.1
**Consumes contracts:** CONTRACT-OTEL, CONTRACT-JOBS, CONTRACT-SEM · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/core/telemetry/queue_metrics.py` (metric definitions + emit helpers)
- **+ thin emit hooks** at the dispatch/worker/semaphore points (landed after the B queue tasks merge)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_B_Document-Queue.md` §6 (NFR-B1/B2/B3), §9 (AC-B2/B3), §7.3
- the CONTRACT-OTEL naming conventions (T-F1.2)

### Build
Emit the metrics that make the queue's graded qualities visible:
- `job_wait_seconds{client,urgent}` (histogram) — **fairness**
- `queue_depth`, `worker_active`, `semaphore_in_use` / `semaphore_capacity` — **scalability / saturation**
- `job_processing_seconds`, `jobs_completed_total` — **throughput**
Plus custom spans for dispatch → worker → agent so a slow/starved job is traceable. These feed the "Queue Fairness" dashboard (T-F3.1) and the report (T-B2.6).

### Definition of Done (acceptance test)
- **AC-F3 (queue half):** the metrics populate in Prometheus and the per-client wait histogram is queryable under the stress test (T-B3.1).
- Tests: integration asserting metrics are emitted during a multi-client batch.

### Out of scope
The SDK/contract (T-F1.2), forum metrics (T-F2.2), the dashboards (T-F3.1), the scheduler logic itself (Epic B).

## Status — ✅ done (2026-07-04) — PR #44
job_wait/processing histograms {client,urgent}, completions, queue_depth,
semaphore in_use/capacity. Review fixed queue_depth double-decrement under
saturation (re-pop rounds) by moving the −1 to the queued→running transition.
AC-F3 verified live in Prometheus under multi-client load.
