# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# Inclusify — SE4ML Hardening Repo

## What this repo is (read this first)
This is **`inclusify-se4ml`**, a fork of the B.Sc. `Inclusify` project
(`github.com/Wieder-Shahaf/Inclusify.git`). Its purpose is **not** to keep building
the NLP product — it is to implement the **SE4ML course** ("Software Engineering for
ML", Technion Spring 2026) work *on top of* the existing Inclusify app.

- **The B.Sc. Inclusify app is the immutable baseline.** Its NLP/model quality and core
  product are *given*. SE4ML does **not** re-grade the model. **Do not break or remove
  baseline functionality.** The grade is for the *software engineering* added on top.
- **Where the actual work is specified:** `sw4ml docs/`. **Read `SE4ML_PRD_0_Overview.md`
  first** (index + shared context), then the epic PRD you're implementing. Work is tracked
  in `backlog/` (epics A–F map to the PRDs).
- **What is graded (≈100 pts):** faithful delivery of the proposed webapp (Epic A, ~60–70);
  parallelization — multi-document priority queue (Epic B, 10) + online forum with LLM
  moderation (Epic C, 10); deployment & CI/CD on Azure (Epic D, 10); grade protection
  (Epic E). **Points are in concurrency, deployment, and CI — not NLP quality.** Each bug
  is −5, so **fewer features shipped clean beats more features with defects.**

### SE4ML conventions that shape every change
- **Local-first:** build and verify everything on `docker compose` with mock/local
  providers; cloud (Azure) is a later env-var swap (Epic D). No GPU/keys needed locally.
- **Analysis-provider seam (ports & adapters):** analysis/moderation runs behind a
  pluggable provider chosen by `LLM_PROVIDER` — **MockLLM** (local/tests, artificial delay),
  and the product provider `HybridDetector`→vLLM (LLM-only despite the legacy name; see
  "Analysis pipeline" below). "Local vs cloud" is config, not a rewrite.
- **The `inclusify-audit-agent` (LangGraph) is P3 / out of SE4ML scope.** P2 builds only the
  *seam* (provider interface, citation-display plumbing, a documented sidecar slot) tagged
  `[AGENT-SEAM]`. Actual agent wiring is `[AGENT]` = out of grade. The empty citation
  tables (`guideline_sources` / `glossary_terms` / `suggestions.source_id`) are theirs.
- **Feature-flag UX (NFR-X9):** every P2-only feature (queue, forum) is gated in both API
  and UI via one backend capability check (`GET /api/v1/config` → e.g. `{"queue":true,
  "forum":false}`). Flag off ⇒ the unchanged baseline P1 product; flag on ⇒ purely additive.
- Requirement/task IDs follow `FR-/NFR-/AC-/T-<epic><n>`; tags `[BASELINE]` / `[GAP]` /
  `[NEW]` / `[AGENT-SEAM]` / `[AGENT]`. See PRD 0 §9.

---

## The baseline product (Inclusify)
NLP web platform built for the Achva LGBT organization. Detects LGBTQphobic, outdated,
biased, or pathologizing language in academic texts (Hebrew + English) and returns
severity-graded findings, educational explanations, inclusive alternatives, and
downloadable reports. Everything below documents this baseline you build *on top of*.

## Tech Stack
- Frontend: Next.js 16 (App Router), TypeScript, Tailwind v4, next-intl (HE/EN, RTL), Framer Motion, shadcn-style components (Radix), SWR
- Backend: FastAPI (Python 3.11+), async, Pydantic v2, uvicorn
- Auth: FastAPI Users (JWT + Google OAuth), Redis for refresh-token storage
- Database: PostgreSQL 16 via asyncpg (app data) **and** SQLAlchemy (auth tables only)
- ML Model: Qwen2.5-3B-Instruct, QLoRA fine-tuned; adapters in `ml/adapters/`
- Inference: vLLM over HTTP (`VLLM_URL`) — the deployed env uses a serverless **Modal** vLLM (Qwen2.5-3B + the inclusify LoRA, scales to zero); a self-hosted GPU VM also works. Any OpenAI-compatible vLLM.
- Document parsing: Docling (+ Tesseract OCR for scanned PDFs)
- Storage: Azure Blob (Azurite emulator locally)
- Infrastructure: Microsoft Azure, Docker multi-stage builds, GitHub Actions

## Commands
Run the whole stack (Postgres, Redis, Azurite, backend :8000, frontend :3000) via Compose:
- Dev (hot-reload): `docker compose --profile dev up`
- Build prod images: `BUILD_TARGET=runtime docker compose build` (then `--profile prod up`)

Backend (from `backend/`):
- Run dev server standalone: `uvicorn app.main:app --reload --port 8000`
- Install dev deps (adds pytest): `pip install -r requirements-dev.txt`
- Lint: `ruff check .` (CI gate)
- Run tests: `python -m pytest tests/ -v`
- Single test: `python -m pytest tests/test_hybrid_detection.py::test_name -v`
- Tests run without a real DB/vLLM — `conftest.py` injects a mocked asyncpg pool. The
  `test_vllm_deployment.py` and `test_vllm_integration.py` files hit a live VM and are
  **excluded in CI**; don't expect them to pass locally without the tunnel.

Frontend (from `frontend/`):
- Dev: `npm run dev` · Build: `npm run build` · Lint: `npm run lint` (CI gate)
- Typecheck (CI gate, no script): `npx tsc --noEmit`
- Tests (Jest + Testing Library + jest-axe): `npm test`

Database (canonical source of truth is `db/schema.sql`, NOT `frontend/prisma/schema.prisma`):
- Apply schema/seed: `psql -f db/schema.sql && psql -f db/seed.sql` (auto-applied on first Compose postgres start)
- Incremental changes live in `db/migrations/` (numbered). Some are also applied
  idempotently at backend startup (see `_migrate_feedback_table` in `app/main.py`).

## Backend Architecture
- `app/main.py` is the composition root: it builds the asyncpg pool, runs idempotent
  startup migrations, creates SQLAlchemy auth tables, ensures the blob container, warms
  up Docling, and connects Redis — all in the `lifespan` context. Each failure is caught
  so the app starts degraded rather than crashing.
- Feature modules live in `app/modules/<feature>/` (analysis, ingestion, admin, profile,
  contact, feedback), each exposing a `router.py` mounted in `main.py` under
  `/api/v1/<feature>`. Auth routers are mounted separately under `/auth/*` and `/users/*`.
- **Two DB layers coexist**: raw asyncpg (pool on `app.state.db_pool`, queries in
  `app/db/repository.py` and `app/modules/admin/queries.py`) for application data, and
  SQLAlchemy/FastAPI-Users for the users/auth tables only. Don't unify them.

### Analysis pipeline (the core)
- Endpoint: `POST /api/v1/analysis/analyze` → `AnalysisResponse { issues: Issue[], analysis_mode, ... }`.
- **Detection is LLM-only.** Despite the `hybrid_detector.py` name (legacy), there is no
  rule-based path — `analysis_mode` is always `'llm'`. The detector splits text into
  sentences with char offsets, calls the remote vLLM per chunk, and maps phrases back to
  exact text offsets (`_repair_phrase` handles model near-misses that would break offsets).
- Resilience: `circuit_breaker.py` (`vllm_breaker`) wraps vLLM calls; when open or all
  chunks fail, `analyze` returns empty results instead of erroring. `call_metrics.py`
  records latency/usage. The references/bibliography section is cut off before analysis,
  and foreign-script (CJK/cyrillic) output from the small base model is filtered out.
- **Private mode**: the analyze request body defaults to `private_mode=False` (results are
  persisted for authenticated users). When `True`, the run is fully in-memory and nothing
  is stored — enforced downstream by the DB column default and constraints in `db/schema.sql`.

### Ingestion
- `POST /api/v1/ingestion/upload` parses PDF/DOCX/PPTX/TXT via Docling
  (`modules/ingestion/service.py`), falling back to Tesseract OCR (heb+eng) for scanned
  PDFs and failing fast on empty extraction. Docling weights are pre-warmed at startup.

## Frontend Architecture
- App Router with locale segment: `app/[locale]/...` where locale ∈ {`en`, `he`};
  next-intl drives translations and RTL. Routes: analyze, history, glossary, admin,
  profile, login/register, OAuth callback, password reset.
- `lib/api/client.ts` is the single API client. Base URL: `NEXT_PUBLIC_API_URL`
  (default `http://localhost:8000`). All app calls go through it; it handles auth headers
  and the analyze/upload/history/feedback endpoints.
- `@prisma/client` is present but the backend does NOT use Prisma — Postgres access is
  pure asyncpg/SQLAlchemy on the FastAPI side.

## Infrastructure & Deployment
- Dockerfiles: `infra/docker/{backend,frontend}.Dockerfile` (multi-stage; `development`
  vs `runtime` targets selected by `BUILD_TARGET`). Azure scripts in `infra/scripts/` and
  the vLLM VM systemd setup in `infra/azure/vllm-vm/`.
- **The backend image installs CPU-only PyTorch on purpose.** Inference is remote over
  HTTP, so the CUDA torch wheel (pulled transitively by Docling, ~3.5 GB of nvidia/triton)
  is never executed here. Do not "upgrade" to the default torch wheel — it bloats the image.
- CI (`.github/workflows/ci.yml`): backend ruff + pytest, frontend eslint + `tsc --noEmit`,
  repo-structure sanity, and a guard that fails if `.env` is committed.

## Key Conventions
- Two severity vocabularies: API/UI issues use categories (`outdated` / `biased` /
  `potentially_offensive` / `factually_incorrect`, see `analysis/router.py::Issue`);
  the DB stores the mapped grade `low` / `medium` / `high`. Languages are `he` / `en` / `auto`.
- vLLM access depends on the endpoint: the deployed **Modal** endpoint is public
  HTTPS + Bearer (`VLLM_API_KEY`) and needs `follow_redirects=True` on the client
  (Modal 303s to a polling URL during cold start); a self-hosted VNet-only GPU VM
  instead needs an SSH tunnel (`ssh -L 8001:localhost:8001 azureuser@<vm>`, reached
  via `host.docker.internal`). Serverless scale-to-zero is gated by `MODEL_SCALE_TO_ZERO`.
- Copy `.env.example` → `.env` and fill JWT, Google OAuth, Resend, and `VLLM_URL` before running.

## Deadlines
- Apr 15, 2026: Second results presentation
- Jul 8, 2026: Final presentation (Part B)
- Aug 6, 2026: All documents and fixes submitted

## Team
Shahaf Wieder, Barak Sharon, Maxim Budnev

## Git Rules
- **Never push directly to `main`.** All remote changes land via Pull Request.
- To implement and ship work: create a **new branch with a meaningful name**
  (`<type>/<short-description>`, e.g. `feat/queue-scheduler`, `fix/ws-per-user`,
  `docs/azure-reconcile`), commit there, push the branch, and open a PR with `gh pr create`.
- `main` is updated only by merging a reviewed PR.
- A `pre-push` hook in `.githooks/` enforces this locally. **Enable it once per clone:**
  `git config core.hooksPath .githooks` (emergency override: `git push --no-verify`).
  Server-side branch protection is unavailable (private repo on a free plan).
- Do NOT add "Co-Authored-By" lines to commit messages
- Commits should only include the committer, not AI attribution
