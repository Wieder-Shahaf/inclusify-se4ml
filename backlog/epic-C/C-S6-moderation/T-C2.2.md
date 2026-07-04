# T-C2.2 — Concurrent moderation on shared async/semaphore infra

| Field | Value |
|---|---|
| Epic / Story | C · C-S6 (Pre-publish moderation) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | **yes** (quality) |
| Wave | 3 |

**Depends on:** T-C2.1 (moderation logic), T-B2.4 (semaphore) · **Blocks:** —
**Consumes contracts:** CONTRACT-SEM · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/forum/moderation` (concurrency wiring only)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_C_Forum-Moderation.md` §6 (NFR-C2), §9 (AC-C5), §10 (concurrency test)

### Build
Moderation runs **concurrently** (async + the **shared semaphore from Epic B**, CONTRACT-SEM) so the forum stays responsive **and does not stall the document queue** under combined load. No new semaphore — reuse T-B2.4's.

### Definition of Done (acceptance test)
- **AC-C5:** under simultaneous document-queue load + forum moderation, both share the semaphore without deadlock/starvation; the queue is not stalled.
- Tests: concurrency test combining queue load + moderation.

### Out of scope
The verdict logic (T-C2.1), the semaphore definition (T-B2.4).

## Status — ✅ done (2026-07-04) — PR #33 (quality)
The classify call acquires Epic B's shared model semaphore
(CONTRACT-SEM) — one GPU budget for queue + moderation. AC-C5 evidence:
8 concurrent moderations + 4 queue-style calls under QUEUE_MAX_CONCURRENT=2 —
peak in-semaphore concurrency == bound, all queue calls complete (no
starvation), no deadlock (5s deadline).
