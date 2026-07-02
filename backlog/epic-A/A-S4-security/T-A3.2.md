# T-A3.2 — CORS allowlist (no *+credentials), per-env origins, preflight cache

| Field | Value |
|---|---|
| Epic / Story | A · A-S4 (Security, CORS & rate limiting) |
| Tags | [GAP] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 1 |

**Depends on:** — · **Blocks:** —
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/main.py` (the `CORSMiddleware` block — currently reads `ALLOWED_ORIGINS` env)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §6 (NFR-A2), §9 (AC-A4)
- `SE4ML_PRD_0_Overview.md` §5 (NFR-X2)

### Build
Explicit CORS **method/header allowlist**; **never `*` with credentials**; **per-environment origins**; preflight caching. Verified against each environment's origins.

### Definition of Done (acceptance test)
- **AC-A4:** CORS rejects a disallowed origin and never returns `*` with credentials (a test asserts this).
- Tests: unit/integration asserting allowed vs rejected origins and the no-wildcard-with-credentials rule.

### Out of scope
Rate limiting (T-A3.3), header verification (T-A3.1).

## Status — ✅ done (2026-07-02)
Merged in PR #23. Explicit CORS allowlist shipped — no `*` with credentials, preflight
cache added.
