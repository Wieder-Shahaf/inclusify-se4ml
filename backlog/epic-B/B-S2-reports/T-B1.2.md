# T-B1.2 — Per-document report rows + status in personal area

| Field | Value |
|---|---|
| Epic / Story | B · B-S2 (Per-document reports) |
| Tags | [NEW] |
| Priority | P0 |
| Point-bearing | no |
| Wave | 1 |

**Depends on:** T-B1.1 (jobs exist), T-A2.2 (personal dashboard) · **Blocks:** —
**Consumes contracts:** CONTRACT-JOBS · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/db/repository.py` (per-run listing query) — reuse existing `analysis_runs` / `findings` / `report_exports`
- `frontend/app/[locale]/history/` (the user's per-document analysis history)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_B_Document-Queue.md` §5 (FR-B3), §9 (AC-B4)
- `SE4ML_PRD_A_Core-Webapp.md` §5 (FR-A3, personal area shape)

### Build
Each document yields **its own report** surfaced in the uploading client's personal
area, with per-document status (`queued|processing|done|failed`) reflecting the
`analysis_jobs` row. Coordinate with T-A2.2 on the dashboard component; this task adds
the per-report rows, not the dashboard shell.

### Definition of Done (acceptance test)
- **AC-B4 (reports half):** after a multi-doc upload, each document has a distinct report row with live status in the owner's personal area; another user cannot see them (RBAC).
- Tests: integration (N uploads → N report rows, status transitions).

### Out of scope
The WebSocket "ready" push (T-B1.3), queue scheduling, RBAC primitives (verified in A-S6).

## Status — ✅ done (2026-07-02)
Merged in PR #24. Per-document report rows re-sourced from `analysis_jobs` with live
polling; AC-B4 satisfied.
