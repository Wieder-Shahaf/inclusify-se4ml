# T-A2.2 — Personal dashboard: per-document list + status

| Field | Value |
|---|---|
| Epic / Story | A · A-S3 (Personal area) |
| Tags | [NEW] |
| Priority | P0 |
| Point-bearing | no |
| Wave | 1 |

**Depends on:** T-A2.1 (auth/RBAC verified) · **Blocks:** T-B1.2
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `frontend/.../dashboard` (personal-area UI)
- `backend/app/modules/documents` (per-user document listing endpoints)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §5 (FR-A3), §9 (AC-A2)

### Build
An authenticated **personal area** listing the user's uploaded documents and each report, with per-document status. This is the shell that Epic B's per-document report rows (T-B1.2) extend — keep the component seam clean for that handoff.

### Definition of Done (acceptance test)
- **AC-A2:** a logged-in user sees only their own documents/reports; another user cannot access them (RBAC enforced).
- Tests: integration (RBAC isolation between two users).

### Out of scope
Per-doc report rows fed by the queue (T-B1.2), history/export verification (T-A2.3).

## Status — ✅ done (2026-07-02)
Merged in PR #20. `GET /api/v1/documents` + `/{locale}/dashboard` shipped; AC-A2 RBAC
isolation proven.
