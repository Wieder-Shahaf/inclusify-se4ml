# T-A3.4 — Circuit breaker → clean 503 + banner

| Field | Value |
|---|---|
| Epic / Story | A · A-S4 (Security, CORS & rate limiting) |
| Tags | [BASELINE] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 1 |

**Depends on:** — · **Blocks:** —
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/analysis/circuit_breaker.py` (existing `pybreaker`) + `backend/app/modules/analysis/router.py` — verify; minimal wiring only if the clean-503+banner response is missing.

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §9 (AC-A5)
- `SE4ML_PRD_0_Overview.md` §5 (NFR-X6 graceful degradation)

### Build / Verify
Confirm the existing circuit breaker returns a **clean 503 + banner** on LLM/store failure and **never crashes** ("never *it crashes*"). If the clean response path is absent, wire it minimally.

### Definition of Done (acceptance test)
- **AC-A5 (breaker half):** LLM circuit-breaker open → clean 503 + banner, not a crash.
- Tests: integration forcing the breaker open → assert 503 + banner.

### Out of scope
The agent-sidecar fallback flag (T-A4.4).

## Status — ✅ done (2026-07-04) — PR #28
Verification found the gap: breaker-open returned a silent 200 with zero
issues (false negative, persisted as an empty run). Now: no LLM success and
(calls attempted or breaker open) → 503 `analysis_unavailable` + Retry-After;
partial results still 200; failure metrics still recorded. The health-check
banner already surfaced breaker state; the analyze error path now maps the
503 to a localized message.
