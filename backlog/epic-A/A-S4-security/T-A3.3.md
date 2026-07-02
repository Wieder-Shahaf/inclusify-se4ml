# T-A3.3 — Redis-backed rate limiter (cross-replica) + 429/Retry-After

| Field | Value |
|---|---|
| Epic / Story | A · A-S4 (Security, CORS & rate limiting) |
| Tags | [GAP] |
| Priority | P0 |
| Point-bearing | no |
| Wave | 0 |

**Depends on:** — · **Blocks:** T-C2.3
**Consumes contracts:** — · **Freezes contract:** CONTRACT-RL (Redis rate limiter)

### Owns (may edit — exclusive)
- `backend/app/core/ratelimit.py` (new, Redis-backed)
- `backend/app/modules/feedback/router.py` — **replace** the existing in-memory `_check_rate_limit` (10/min per IP, not cross-replica) with the shared limiter

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §6 (NFR-A1), §5
- `SE4ML_PRD_0_Overview.md` §5 (NFR-X3)

### Build
A **Redis-backed rate limiter** correct **across replicas** (shared counters), strict on `/analyze`, `/upload`, `/auth`; returns **429 + `Retry-After`**. **Freezes CONTRACT-RL** — Epic C anti-spam (T-C2.3) reuses it for per-user message caps + burst detection.

### Definition of Done (acceptance test)
- The limiter enforces caps correctly across ≥2 replicas; returns 429 + `Retry-After`.
- Tests: integration asserting cross-replica correctness (no per-instance bypass).

### Out of scope
Forum anti-spam rules (T-C2.3), CORS (T-A3.2).

## Status — ✅ done (2026-07-02)
Merged in PR #7. Redis-backed rate limiter shipped, cross-replica; CONTRACT-RL frozen.
