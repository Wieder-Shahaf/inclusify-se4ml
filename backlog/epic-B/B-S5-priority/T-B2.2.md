# T-B2.2 — Intra-client priority: urgent-tier + SJF-by-length + aging

| Field | Value |
|---|---|
| Epic / Story | B · B-S5 (Intra-client priority) |
| Tags | [NEW] |
| Priority | P0 |
| Point-bearing | **yes** (core of the 7 quality pts) |
| Wave | 2 |

**Depends on:** T-B2.1 (worker), T-B1.1 (jobs + schema) · **Blocks:** T-B2.3, T-B3.1
**Consumes contracts:** CONTRACT-JOBS · **Freezes contract:** — (B-S6 dispatcher wraps this)

### Owns (may edit — exclusive)
- `backend/app/modules/queue/scheduler.py`

### Reads (context to load — and nothing else)
- `SE4ML_PRD_B_Document-Queue.md` §7.3 (scheduling algorithm), §9 (AC-B1), §10 glossary (SJF, aging)

### Build
The **inner** level of the two-level scheduler. Within a chosen client, pick **urgent
first**, then **shortest-job-first by `doc_length`** (length predicts processing time),
with **aging**: a job's effective priority rises with wait time so long/deferred docs
are eventually scheduled (the standard SJF-starvation fix). Either the explicit
two-level form or the single-score form (`score = urgent·W_u + wait·W_age − len·W_len`)
is acceptable — **state which and why** (feeds T-B2.6). Expose a clean selection hook the
fair-share dispatcher (T-B2.3) calls.

### Definition of Done (acceptance test)
- **AC-B1:** urgent docs processed before non-urgent; among non-urgent, shorter first; a long doc is not starved indefinitely (aging promotes it).
- Tests: unit (ordering + aging promotion over simulated wait).

### Out of scope
Cross-client fairness (T-B2.3 — that's the outer loop), the worker loop (T-B2.1).

## Status — ✅ done (2026-07-02)
Merged in PR #9. Intra-client urgent/SJF/aging scheduler shipped.
