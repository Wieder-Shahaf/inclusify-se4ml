# Backlog ↔ Codebase Reconciliation

Read-only pass over `/Users/shahafwieder/inclusify` (2026-06-25). Corrects `owns:` paths, tags, and contract interfaces in `index.yaml` and the briefs against the real baseline. **No source code was modified.**

> **rev. 2026-06-28 — Azure alignment.** Reconciled the deploy/storage track to PRD 0 §4 (rev 2026-06-26): SE4ML targets **Azure** (Container Apps + PostgreSQL Flexible Server + Cache for Redis + Blob + T4 vLLM VM); container images from **GHCR** (not ACR). Storage stays on the existing **Azure Blob** module (`CONTRACT-S3` → **`CONTRACT-BLOB`**) — no S3/boto3/MinIO/R2 migration (that is the separate P1/client track). Epic D briefs (T-D2.1–2.4), T-A1.4, and Modal/Railway references across the briefs updated accordingly.

## Baseline facts (verified)
- **Git repo ✓** — worktree isolation works; the earlier "git init" prerequisite is moot. Repo already uses Claude Code (`.claude/`, `.planning/` GSD phases, `.claude/worktrees/`, `CLAUDE.md`, `ONBOARDING.md`). Put the SE4ML `backlog/` at repo top-level alongside `.planning/`.
- **Backend convention:** `backend/app/modules/<x>/` (modules: `admin, analysis, contact, feedback, ingestion, profile`). Cross-cutting in `backend/app/core/` (`config.py`, `redis.py`, `blob_storage.py`). DB layer `backend/app/db/repository.py`. Extra routers in `backend/app/routers/`.
- **Frontend:** Next.js App Router — `frontend/app/[locale]/{analyze,history,admin,glossary,...}`. Finding/suggestion UI in `frontend/components/{ResultCard,AnnotationSidePanel,AnnotatedText}.tsx`. `components/dashboard/*` is the **admin analytics** dashboard, NOT the user area (user history = `app/[locale]/history/`).
- **DB schema** (`db/schema.sql` + `db/migrations/00N_*.sql`): flow is `documents → analysis_runs → findings → suggestions`. **`analysis_runs.status` already includes `queued`/`running`.** Also present: `report_exports` (pdf/docx/json), `rules`, `model_metrics`, `feedback`, `audit_log`, `usage_events`.
- **Citation tables EXIST:** `guideline_sources`, `glossary_terms`, `suggestions.source_id`, `rules.source_id`. `seed.sql` has 1 row each → **not literally empty**; the real gap is the **unused `suggestions.source_id` linkage** (the actual work for T-A4.2).
- **Greenfield confirmed:** no `analysis_jobs` table, no forum tables, no nginx/MinIO/queue/sidecar/observability services. Compose = postgres+redis+azurite+backend+frontend, **single file with `dev`/`prod` profiles** (prod already omits the data services).
- **Storage:** Azure Blob via `backend/app/core/blob_storage.py` (`azure-storage-blob`), refs in `documents.{text,file}_storage_ref`. No boto3/MinIO.
- **ws_manager:** `class AdminWSManager` in `backend/app/modules/admin/router.py` — a **flat broadcast list** (`connect/disconnect/broadcast`), **no per-user routing** yet.
- **Analyze:** `backend/app/modules/analysis/{router,hybrid_detector,llm_client,circuit_breaker,call_metrics}.py`; `pybreaker` present. **`classify_span`/`run_audit` are NOT in this repo** → the audit agent is a separate project; sidecar integration is genuinely greenfield.
- **Rate limiting:** only an ad-hoc **in-memory per-IP limiter** in `feedback/router.py` (10/min, not cross-replica). No slowapi.
- **Load testing:** `backend/loadtests/` already uses **Locust** (`locustfile_analyze_*.py`, `locustfile_upload.py`, `fixtures/`) → the queue stress test belongs here.
- **CI:** `.github/workflows/{ci.yml, deploy.yml, vllm-integration.yml}`. **Deps absent → to add:** `arq`, `opentelemetry-*`, `slowapi`. (No `boto3`/`minio` — storage stays on `azure-storage-blob`.) Present: fastapi-users 13, pwdlib[argon2], python-jose, redis 5, asyncpg, httpx, pybreaker, azure-storage-blob, docling/pypdf, pysbd.

## Path / tag corrections applied
| Task | was → now |
|---|---|
| T-A1.2 | `backend/app/config` → `backend/app/core/config.py` |
| T-A1.3 | `docker-compose.prod.yml` → `docker-compose.yml` (prod profile; already omits data svcs) |
| T-A1.4 | `.../storage/` (new S3 adapter) → **keep `backend/app/core/blob_storage.py`** (Azure Blob); formalize a port interface, no S3/MinIO migration |
| T-A3.2 | `.../cors.py` → `backend/app/main.py` (CORS middleware) |
| T-A3.3 | `.../ratelimit.py` → `backend/app/core/ratelimit.py` + refactor `feedback/router.py` in-memory limiter |
| T-A3.4 | `.../analyze` → `modules/analysis/circuit_breaker.py` + `router.py` (pybreaker exists) |
| T-A4.1 | `.../agent_client.py` → `modules/analysis/agent_client.py` (new); swap at `llm_client.py` |
| T-A4.2 | "four empty tables" → `repository.py` `insert_finding`/`insert_suggestion` + `source_id`; tables EXIST, gap = `suggestions.source_id` linkage |
| T-A4.3 | `.../why-explanation` → `components/ResultCard.tsx` + `AnnotationSidePanel.tsx` |
| T-A4.4 | `.../analyze flag` → `modules/analysis/router.py` (HybridDetector fallback flag) |
| T-B1.1 | `modules/upload` → `modules/ingestion/router.py`; `analysis_jobs` relates to existing `analysis_runs` |
| T-B1.2 | `modules/reports` + `frontend/reports` → `repository.py` listing + `frontend/app/[locale]/history/` (+ `report_exports`) |
| T-B1.3 | `ws_manager` → `AdminWSManager` (flat broadcast → per-user) |
| T-B3.1 | `tests/stress/` → `backend/loadtests/locustfile_queue_stress.py` (reuse Locust harness) |
| T-F1.2 / T-F2.1 / T-F2.2 | `backend/app/.../telemetry/` → `backend/app/core/telemetry/` |

Contract interfaces (BLOB, RL, AGENT, JOBS, WS, SEM, OTEL) updated to match.

## Design calls left for build time
- Whether the queue's `analysis_jobs` should **extend `analysis_runs`** (status already has `queued`/`running`) or be a separate scheduling table — decide in T-B1.1.
- Staff Q1 is **resolved → Azure** (Container Apps + PostgreSQL + Cache for Redis + Blob + T4 vLLM VM; GHCR images). Q2 (moderation model) remains open.
