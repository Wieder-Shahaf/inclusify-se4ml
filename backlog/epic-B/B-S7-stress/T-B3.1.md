# T-B3.1 — Stress test: ≥50 docs, many clients, fairness + scalability assertions

| Field | Value |
|---|---|
| Epic / Story | B · B-S7 (Stress harness) |
| Tags | [NEW] |
| Priority | P0 |
| Point-bearing | **yes** (the proof behind the 7 quality pts) |
| Wave | 3 |

**Depends on:** T-B2.2, T-B2.3, T-B2.4, T-B2.5, T-B3.2 · **Blocks:** T-D1.2 (added to CI gate)
**Consumes contracts:** CONTRACT-JOBS, CONTRACT-SEM · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/loadtests/locustfile_queue_stress.py` (+ `fixtures/`) — reuse the existing **Locust** harness (alongside `locustfile_analyze_*.py`, `locustfile_upload.py`)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_B_Document-Queue.md` §9 (AC-B2/B3), §10 (test plan — mandatory stress)

### Build
The **mandatory** stress test: submit **≥50 documents across many clients at once**
against the MockLLM-with-artificial-delay (T-B3.2). Assert, as first-class checks:
(a) **no starvation** — per-client max-wait bound holds; (b) **urgent-first** ordering;
(c) **throughput scales** with worker count; (d) **all jobs complete**. This is the
evidence the report (T-B2.6) cites — make fairness a hard assertion, not a vibe.

### Definition of Done (acceptance test)
- **AC-B2 + AC-B3:** the harness runs in CI (no GPU/keys), and all four assertions pass deterministically.
- Runs headless in GitHub Actions (Epic D gate, T-D1.2).

### Out of scope
The scheduler internals (B-S5/B-S6), the mock delay provider (T-B3.2), the prose writeup (T-B2.6).

## Status — ✅ done (2026-07-02)
Merged in PRs #14 + #17. Stress harness shipped in #14; found two queue bugs (dispatcher
never started, duplicate Arq deliveries) both fixed in PR #16. PR #17 reconciled the
harness to the now-live dispatcher and is the authoritative run.
