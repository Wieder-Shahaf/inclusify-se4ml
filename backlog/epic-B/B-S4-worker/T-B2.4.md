# T-B2.4 — Worker pool scaling + concurrency semaphore

| Field | Value |
|---|---|
| Epic / Story | B · B-S4 (Broker + worker pool) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | yes (scalability — part of the 7 quality pts) |
| Wave | 1 |

**Depends on:** T-B2.1 (worker), T-A1.2 (stateless backend scales) · **Blocks:** T-C2.2
**Consumes contracts:** CONTRACT-TOPO · **Freezes contract:** CONTRACT-SEM (concurrency semaphore)

### Owns (may edit — exclusive)
- `backend/app/modules/queue/semaphore.py`
- worker pool / replica config

### Reads (context to load — and nothing else)
- `SE4ML_PRD_B_Document-Queue.md` §7.4 (concurrency bound), §6 (NFR-B2 scalability)

### Build
The worker pool **scales** (more workers / replicas) and a **semaphore caps concurrent
model calls** (local: MockLLM concurrency; cloud: vLLM on the Azure T4 GPU VM). **This task owns the SEM
contract** — Epic C's concurrent moderation (T-C2.2) shares this exact semaphore so
moderation never starves the document queue. Define the semaphore interface and
acquisition discipline and write it down.

### Definition of Done (acceptance test)
- **AC-B3 (scaling half):** doubling workers measurably increases throughput; concurrent model calls never exceed the semaphore bound.
- Tests: unit (semaphore bound under contention); integration (throughput rises with worker count).

### Out of scope
The scheduling order (B-S5/B-S6), the stress harness that measures throughput (T-B3.1).

## Status — ✅ done (2026-07-02)
Merged in PR #12. Shared model-call concurrency semaphore shipped; CONTRACT-SEM frozen.
Dispatcher lifecycle wiring + Arq job-id dedup landed later in PR #16.
