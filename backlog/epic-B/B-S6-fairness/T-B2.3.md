# T-B2.3 — Per-client fair-share dispatcher (WFQ / round-robin)

| Field | Value |
|---|---|
| Epic / Story | B · B-S6 (Fair-share dispatcher) |
| Tags | [NEW] |
| Priority | P0 |
| Point-bearing | **yes** — the single anti-starvation core; richest quality point |
| Wave | 2 |

**Depends on:** T-B2.1 (worker), T-B2.2 (intra-client priority) · **Blocks:** T-B3.1
**Consumes contracts:** CONTRACT-JOBS · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/queue/dispatcher.py`

### Reads (context to load — and nothing else)
- `SE4ML_PRD_B_Document-Queue.md` §7.3 (two-level scheduler — outer loop), §6 (NFR-B1/B3), §9 (AC-B2)
- `SE4ML_PRD_0_Overview.md` §10 glossary (Fair-share / WFQ)

### Build
The **outer** level of the two-level scheduler. A dispatcher selects the next **client**
to service by **weighted-fair-queueing / round-robin** over clients with pending jobs,
then defers to T-B2.2 for *which* document of that client. This is what guarantees
Client A (1 doc) is not stuck behind Client B (100 docs) — **the explicit
anti-starvation requirement**. Per-client round-robin must dominate raw per-job score.

### Definition of Done (acceptance test)
- **AC-B2:** with Client B = 100 docs and Client A = 1 doc submitted together, A's doc completes with **bounded wait** (assert a per-client max-wait bound), not after all of B's.
- Tests: unit (client-selection order under skewed backlogs); integration via the stress harness (T-B3.1).

### Out of scope
Intra-client ordering (T-B2.2), the broker (T-B2.1), the throughput/scaling proof (T-B2.4 + T-B3.1).

## Status — ✅ done (2026-07-02)
Merged in PR #10. Fair-share WFQ dispatcher shipped as the anti-starvation core.
`run_dispatcher` had no caller until PR #16 wired it into the worker's `on_startup`
(bug found by T-B3.1).
