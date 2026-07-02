# T-B1.1 — POST /upload accepts N docs → N jobs (+urgent)

| Field | Value |
|---|---|
| Epic / Story | B · B-S1 (Multi-doc upload) |
| Tags | [NEW] |
| Priority | P0 |
| Point-bearing | no (feature enabler) |
| Wave | 0 |

**Depends on:** — · **Blocks:** T-B1.2, T-B2.2, T-B2.3, T-B2.5
**Consumes contracts:** — · **Freezes contract:** CONTRACT-JOBS (`analysis_jobs` schema + Redis scheduling index)

### Owns (may edit — exclusive)
- `backend/app/modules/ingestion/router.py` (the existing upload/ingestion module)
- `db/migrations/00N_analysis_jobs.sql` + `db/schema.sql` → the `analysis_jobs` table
- the Redis key layout for the scheduling index (document it in the brief output)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_0_Overview.md` §2 (baseline), §9 (conventions)
- `SE4ML_PRD_B_Document-Queue.md` §5 (FR-B1/B2), §7.2 (job model)

### Build
Accept **N documents in a single `POST /upload`** request; create one independent
`analysis_jobs` row per document with `{job_id, client_id, document_id, doc_length,
urgent (bool, set by client at upload), submitted_at, status=queued, report_id?}`.
**This task owns the JOBS contract** — Postgres is source of truth for status/results;
Redis holds the scheduling index. Define both precisely and write them down; B-S4/S5/S6
build against this and must not redefine it. Note: `analysis_runs.status` **already** has `queued`/`running` — decide whether `analysis_jobs` extends `analysis_runs` or is a separate scheduling table; don't duplicate run state.

### Definition of Done (acceptance test)
- Uploading N files creates exactly N `queued` jobs, each carrying its `urgent` flag and `doc_length`.
- Tests: unit (request → N rows); integration (multi-file upload → N jobs visible).

### Out of scope
The scheduler/dispatcher (B-S5/B-S6), the worker (B-S4), report rendering (B-S2).

## Status — ✅ done (2026-07-02)
Merged in PR #5. `analysis_jobs` schema + multi-doc upload shipped; CONTRACT-JOBS
frozen. Batch-upload user-attribution gap fixed later in PR #24; NFR-X9 queue feature
gate added in PR #18.
