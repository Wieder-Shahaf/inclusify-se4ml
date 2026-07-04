# T-A3.1 — Verify parameterized SQL, Pydantic validation, security headers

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
- — **verify-only.** Defects → `[NEW]` follow-up.

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §6 (NFR)
- `SE4ML_PRD_0_Overview.md` §5 (NFR-X1)

### Verify
Confirm **100% parameterized SQL**, **Pydantic validation on every input**, and **security headers** present across the API. Verification note with evidence.

### Definition of Done (acceptance test)
- Evidence for each control; any gap raised as a `[NEW]` task.

### Out of scope
CORS (T-A3.2), rate limiting (T-A3.3).

## Status — ✅ done (2026-07-04) · raised + fixed T-A3.8
- **Parameterized SQL ✓** — every query in `backend/app/db/repository.py` and
  `backend/app/modules/admin/queries.py` uses asyncpg `$n` placeholders; no
  string interpolation of values anywhere. One dynamic statement exists
  (profile `PATCH` builds its `SET` clause), but the column names come from
  `ProfileUpdate.model_dump()` — a closed Pydantic whitelist of 3 fields —
  and all values are parameterized. Safe; documented here for the record.
- **Pydantic validation ✓** — every request body is a typed Pydantic model
  (e.g. `AnalysisRequest`: `min_length`, `Literal` languages/input types);
  path/query params are typed (UUID coercion 422s bad input); uploads use
  typed `File`/`Form` with an explicit content-type allowlist.
- **Security headers ✗ → T-A3.8 `[NEW]`, fixed in this PR** — the audit found
  NO security headers anywhere (only CORS middleware in `main.py`; no
  `add_header` in `nginx/nginx.conf`). Fixed at the root (middleware in
  `main.py`, so every topology — with or without the nginx edge — is covered):
  `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: strict-origin-when-cross-origin`, asserted by
  `tests/test_security_headers.py`. HSTS deliberately deferred to Epic D
  (TLS terminates at the cloud ingress; local dev is plain HTTP).
