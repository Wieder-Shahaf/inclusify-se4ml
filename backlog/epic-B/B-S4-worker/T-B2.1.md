# T-B2.1 — Adopt Arq; wire Redis broker + worker entrypoint

| Field | Value |
|---|---|
| Epic / Story | B · B-S4 (Broker + worker pool) |
| Tags | [NEW] |
| Priority | P0 |
| Point-bearing | no (infra for the 7 quality pts) |
| Wave | 0 |

**Depends on:** — (Redis already in compose) · **Blocks:** T-B2.2, T-B2.3, T-B2.4, T-B2.5
**Consumes contracts:** CONTRACT-JOBS · **Freezes contract:** — (B-S4 split: T-B2.4 owns the semaphore contract)

### Owns (may edit — exclusive)
- `backend/app/modules/queue/worker.py` (worker entrypoint, Arq settings)
- `docker-compose.yml` → add the `worker` service (coordinate; A-S1 owns the compose edge)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_B_Document-Queue.md` §7.1 (broker & workers — **use a proven lib, do not hand-roll**), §7.2

### Build
Adopt **Arq** (async-native, Redis-backed; default per PRD — staff: "don't reinvent the
wheel"). Wire the Redis broker and a worker entrypoint that pulls jobs from the
scheduler. Keep the worker stateless (NFR-X5) so it scales with replicas. Do **not**
implement scheduling/fairness here (B-S5/B-S6) or the semaphore (T-B2.4) — just the
broker + worker skeleton and job lifecycle (`queued→processing→done|failed`).

### Definition of Done (acceptance test)
- A queued job is picked up by the worker, transitions through states, and a worker restart does not lose it (**NFR-B4 durability**, idempotent processing).
- Tests: unit (lifecycle); integration (enqueue → process → done; restart mid-flight → resumes).

### Out of scope
Priority order (T-B2.2), fairness (T-B2.3), semaphore (T-B2.4), the audit call (T-B2.5).

## Status — ✅ done (2026-07-02)
Merged in PR #8. Arq worker + Redis broker + job lifecycle shipped.
