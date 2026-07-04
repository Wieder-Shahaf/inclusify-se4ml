# T-A2.3 — Verify history / export (PDF) / private-mode vs proposal

| Field | Value |
|---|---|
| Epic / Story | A · A-S6 (Baseline verification) |
| Tags | [BASELINE] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 1 |

**Depends on:** T-A2.1 · **Blocks:** —
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- — **verify-only.** Defects → `[NEW]` follow-up, not a silent baseline edit.

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §5 (FR-A4), §4

### Verify
Confirm **history**, **report export (PDF)**, and **private-mode** (no text stored) work as the proposal claims. Verification note with evidence per feature.

### Definition of Done (acceptance test)
- Each feature demonstrated against its proposal claim; gaps raised as `[NEW]` tasks.

### Out of scope
Building the dashboard (T-A2.2).

## Status — ✅ done (2026-07-04)
Verified against the proposal claims; no gaps → no `[NEW]` follow-ups. Evidence:

- **History ✓** — `GET /api/v1/users/me/history` (+ KPIs) and
  `GET /users/me/history/{run_id}` in `backend/app/modules/profile/router.py`;
  every query is scoped `WHERE d.user_id = $1` (another user's run 404s), soft
  delete via `documents.deleted_at`. UI: `frontend/app/[locale]/history/page.tsx`
  (list, KPI cards, per-finding detail modal, delete-with-confirm).
- **Report export (PDF) ✓** — client-side `frontend/lib/exportReport.ts`:
  jsPDF + autoTable, embedded Hebrew font + bidi reordering for RTL, downloads
  `<name>_inclusify_report.pdf`; covered by `frontend/__tests__/exportReport.test.ts`.
- **Private mode (no text stored) ✓** — enforced at every layer:
  `/analyze` skips `_persist_results` entirely when `private_mode=true`
  (in-memory run, no `run_id` returned); `/upload` skips blob storage for the
  original file; DB constraint `chk_private_storage` (db/schema.sql) rejects a
  private document with a `text_storage_ref`; `model_metrics` stores aggregate
  timing only (no text, documented privacy-safe); feedback UI is disabled in
  private mode (`AnnotationSidePanel` `isPrivate` branch).
