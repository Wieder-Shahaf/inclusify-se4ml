# T-A4.2 — Persist findings + citations into the four (currently empty) tables

| Field | Value |
|---|---|
| Epic / Story | A · A-S5 (Agent sidecar + cited analysis) |
| Tags | [AGENT] |
| Priority | P0 |
| Point-bearing | no |
| Wave | 1 |

**Depends on:** T-A4.1 (sidecar interface) · **Blocks:** T-A4.3
**Consumes contracts:** CONTRACT-AGENT · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/db/repository.py` (`insert_finding` / `insert_suggestion` — add `source_id` population)
- `backend/app/modules/analysis/router.py` (agent-output → DB mapping)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §5 (FR-A6), §7 (data model — tables exist), §9 (AC-A3)
- `SE4ML_PRD_0_Overview.md` §2 (the dead/empty citation tables)

### Build
Flow is `documents → analysis_runs → findings → suggestions` (all via `repository.py`). The citation tables **exist** (`guideline_sources`, `glossary_terms`, `suggestions.source_id`, `rules.source_id`) and `seed.sql` even has a row each — so this is **NOT a schema task**. The real gap is the **unused `suggestions.source_id` linkage**: populate it from agent output (and insert agent-derived `guideline_sources` rows), then read it back. No schema change.

### Definition of Done (acceptance test)
- **AC-A3 (persist half):** an analyzed finding shows a citation sourced from `guideline_sources`; the row is persisted and re-loadable.
- Tests: integration (analyze → citation row written → reloaded).

### Out of scope
The sidecar (T-A4.1), the "Why?" UI (T-A4.3).

## Status — ✅ done (2026-07-04) — PR #27
`Issue.citation {name,url,publisher}` on the provider seam; citations resolved
to `guideline_sources` (get-or-create, cached per run) and linked via
`suggestions.source_id`; read back through `get_run_details` → history detail.
MockLLM/HybridDetector supply none (correct: unverified) — the P3 agent fills them.
