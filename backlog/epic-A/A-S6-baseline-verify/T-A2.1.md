# T-A2.1 — Verify Argon2/JWT/OAuth/RBAC live

| Field | Value |
|---|---|
| Epic / Story | A · A-S6 (Baseline verification) |
| Tags | [BASELINE] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 0 |

**Depends on:** — · **Blocks:** T-A2.2, T-A2.3
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- — **verify-only.** Do not edit baseline code; if a defect is found, file a `[NEW]` follow-up task rather than silently patching.

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §4 (current state), §5 (NFR-X1)
- `SE4ML_PRD_0_Overview.md` §5 (NFR-X1)

### Verify
Confirm the baseline security stack is live and correct: **Argon2** hashing, **JWT + revocable refresh**, **Google OAuth** (CSRF state), **3-tier RBAC**. Produce a short verification note with evidence.

### Definition of Done (acceptance test)
- Each control demonstrated working (test or recorded evidence); any gap raised as a `[NEW]` task, not hidden.

### Out of scope
Building new auth; CORS/rate-limit (T-A3.x); the dashboard (T-A2.2).
