<div align="center">

<img src="frontend/public/Inclusify.png" alt="Inclusify" width="220" />

**LGBTQ+ Inclusive Language Analyzer for Academic Texts — SE4ML Engineering Hardening**

Inclusify is an NLP-powered web platform developed in partnership with the **Achva LGBT Organization**. It detects LGBTQphobic, outdated, biased, or pathologizing language in academic texts — Hebrew and English — and returns severity-graded findings, educational explanations, and inclusive alternatives.

This repository is the **SE4ML fork** (Software Engineering for ML, Technion Spring 2026): it takes the working Inclusify product as an immutable baseline and builds production-grade software engineering on top — scalable topology, a fair multi-document job queue, resilience, security hardening, and cloud CI/CD.

![TypeScript](https://img.shields.io/badge/TypeScript-5.0+-blue?logo=typescript&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-black?logo=next.js)
![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-316192?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)

</div>

---

## What this repo is

Two layers, one codebase:

1. **The baseline product** (`github.com/Wieder-Shahaf/Inclusify`) — the B.Sc. capstone NLP webapp, delivered to Achva. Its model quality and core product are *given*; this fork does not retrain or re-grade the model, and never breaks baseline behavior.
2. **The SE4ML work** — everything this fork adds is *software engineering on top*: the graded deliverable is concurrency, deployment, resilience, and CI — not NLP.

The plan lives in the repo: **`sw4ml docs/`** holds the PRDs (read `SE4ML_PRD_0_Overview.md` first), and **`backlog/`** is the dependency-aware execution spine — epics → stories → 55 task briefs, frozen interface contracts, and a wave plan, with per-task delivery status.

## What it does

**Baseline product:**
- Detects problematic language with **severity grading** (High / Medium / Low)
- **Educational explanations** and **inclusive alternatives** per finding
- **Hebrew + English** academic texts, full RTL layout
- **Downloadable PDF reports** (including Hebrew bidi)
- **Private mode** — analysis with no text stored, enforced down to a DB constraint
- **Admin dashboard** — usage analytics, glossary management, model metrics

**Added by this fork (SE4ML):**
- **Multi-document upload → fair priority queue**: N documents become N jobs, scheduled by a two-level scheduler — weighted-fair-queueing across clients (anti-starvation: one client's 100-doc batch cannot bury another's single document) and urgent/shortest-job-first/aging within a client — processed by scalable Arq workers, with per-user WebSocket "report ready" notifications and live per-document status in the personal dashboard
- **Single-entry, horizontally scaled topology**: an nginx edge fronts N stateless backend replicas (`--scale backend=N`)
- **Resilience**: pluggable analysis provider with instant HybridDetector fallback; circuit-breaker outages return a clean 503 + banner instead of silent false negatives
- **Security hardening**: Redis-backed cross-replica rate limiting, strict CORS allowlist, security headers, OAuth CSRF protection, real logout revocation
- **Grounded findings seam**: citations persisted and rendered when the analysis provider supplies them; findings without one are explicitly marked *unverified* (the audit-agent that fills them is a separate, later project)
- **Community forum with pre-publish LLM moderation**: posts, comments, reactions, real-time DMs and live notifications over per-user WebSocket channels — every write scanned before publish (lexicon + one-shot classifier on the *same* GPU semaphore as the document queue) and shielded by layered anti-spam (per-user caps, burst guard, 50MB media cap)
- **Observability**: OpenTelemetry traces + metrics from backend and worker, exported to an independent Collector→Tempo/Prometheus→Grafana stack on the shared container network; one connected trace follows a document from upload through the async queue to its WebSocket notification, and provisioned dashboards make queue fairness visible per client
- **Feature-flagged delivery** (`GET /api/v1/config`): every post-baseline feature can be switched off, leaving the unchanged baseline product

## The build plan (epics → status)

| Epic | What | Points | Status |
|---|---|---|---|
| **A** | Faithful proposal delivery — topology, personal area, security, citation seam | ~60–70 | ✅ **complete** |
| **B** | Parallelization I — multi-document priority queue (fairness + scalability stress-proven) | 10 | ✅ **complete** |
| **C** | Parallelization II — online forum with pre-publish LLM moderation + anti-spam | 10 | ✅ **complete** |
| **D** | Deployment & CI/CD (course Azure VM) | 10 | ✅ **complete** — CI gates every commit + **auto-deploys to the course VM** (SSH → GHCR pull, Let's Encrypt HTTPS, external uptime monitor with a demonstrated down→up) |
| **E** | Grade protection — bug hunt, report, demo, release freeze | protects all | 🔁 continuous |
| **F** | Observability — OpenTelemetry traces/metrics → Grafana (evidence for B/C claims) | 0 (support) | ✅ **complete** |

Epic D is **live**. On a green push to `main`, GitHub Actions builds images to GHCR and deploys to the course-staff Azure VM over SSH (`docker compose pull && up -d` — the VM never builds), where **Caddy issues Let's Encrypt HTTPS** in front of the nginx edge and an external uptime monitor watches `/health` (a down→up incident was demonstrated for the staff R9 requirement). The app runs publicly at **https://sweng-group-07.eastus.cloudapp.azure.com**. The earlier self-managed Azure Container Apps target was **removed** in favour of the instructor-provisioned VM — the full staff requirement map (R1–R10, all satisfied) is in `backlog/epic-D/STAFF-CI-RECONCILIATION.md`.

Ways of working: **contract-first** (shared seams — the storage port, WS protocol, job schema, rate limiter, model-call semaphore, provider interface — are frozen and merged before dependent work fans out), **PR-only main** (every change lands via a reviewed pull request; CI gates each one), and a delivery log in `backlog/README.md` mapping every merged PR to its task.

## Architecture

```
                       ┌─────────────────────────────┐
 browser ── :80 ──────▶│  nginx edge                 │  single public entry
                       │  rate limit, WS upgrade     │
                       └──────┬──────────────┬───────┘
             /api, /auth, /users, /health    │  everything else
                       ┌──────▼───────┐  ┌───▼───────────┐
                       │ backend ×N   │  │ frontend      │
                       │ FastAPI      │  │ Next.js       │
                       │ (stateless)  │  └───────────────┘
                       └┬────┬────┬───┘
        ┌───────────────┘    │    └──────────┬──────────────┐
        ▼                    ▼               ▼              ▼
  ┌───────────┐       ┌───────────┐   ┌────────────┐ ┌──────────────┐
  │ postgres  │       │ redis     │   │ blob store │ │ vLLM (remote)│
  │           │       │ queue+auth│   │ Azurite/   │ │ Qwen2.5-3B + │
  └───────────┘       │ +ratelimit│   │ Azure Blob │ │ LoRA (Modal) │
        ▲             └───────────┘   └────────────┘ └──────────────┘
        └────── worker ×M (Arq job queue, same image as backend) ─────
```

- **Local-first**: the entire stack runs on Docker Compose with no GPU or cloud keys — `LLM_PROVIDER=mock` gives a deterministic model with configurable latency for concurrency testing; the real model is one env var away (`vllm`). Cloud deployment (Epic D) is an env-var swap, not a rewrite: the deployed course VM runs the same compose with **Caddy terminating Let's Encrypt TLS in front of the nginx edge**, and `LLM_PROVIDER=vllm` pointed at a **serverless Modal vLLM** (Qwen2.5-3B + the inclusify LoRA, scales the GPU to zero — the app-side `MODEL_SCALE_TO_ZERO` guardrail keeps a health poll from pinning it warm).
- Full service map and topology decisions: `report/epic-A-service-map.md`. Queue algorithm and fairness/scalability justification: `report/epic-B-queue.md`.

## Tech stack

| Layer | Technologies |
|-------|-------------|
| **Frontend** | Next.js 16 (App Router), TypeScript, Tailwind v4, Framer Motion, next-intl (HE/EN, RTL), SWR |
| **Backend** | FastAPI, Python 3.11, Pydantic v2, asyncpg |
| **Queue & caching** | Redis 7 — Arq job queue (WFQ dispatcher + priority scheduler), rate limiting, refresh tokens |
| **Database** | PostgreSQL 16 |
| **Storage** | Azure Blob (Azurite emulator locally) behind a storage port |
| **ML/AI** | QLoRA fine-tuned Qwen2.5-3B-Instruct served by vLLM — **serverless on Modal (scale-to-zero)** in the deployed env, or any OpenAI-compatible vLLM via `VLLM_URL`; Docling + Tesseract OCR for parsing |
| **Observability** | OpenTelemetry (traces + metrics, auto-instrumented FastAPI/asyncpg/redis/httpx), OTel Collector, Tempo, Prometheus, Grafana (provisioned dashboards) |
| **Edge & infra** | Caddy (Let's Encrypt TLS) → nginx edge, Docker multi-stage builds, GitHub Actions → GHCR → SSH auto-deploy to an Azure VM |

## Local development

```bash
# Copy env template and fill JWT / Google OAuth / Resend / VLLM_URL
cp .env.example .env

# Start everything with hot-reload. Single entry: http://localhost (nginx edge).
docker compose --profile dev up

# Scale the stateless tiers
docker compose --profile dev up --scale backend=3 --scale worker=4

# No GPU? Run the analysis pipeline on the deterministic mock model:
#   LLM_PROVIDER=mock (optionally MOCK_LLM_DELAY_MS=500 to simulate latency)

# Optional: add the observability stack (Grafana :3001, Prometheus :9090, Tempo)
# — four independent containers joining the same network; base stack runs
# unchanged without it. Telemetry is off unless OTEL_EXPORTER_OTLP_ENDPOINT is set.
docker compose -f docker-compose.yml -f docker-compose.observability.yml --profile dev up
```

**Live-load demo (Grafana → "Live Demo" dashboard, :3001).** For a split-screen "flood
the forum" demo, run the observability stack with the analysis LLM mocked and the backend
scaled so the per-replica panels show load spreading:

```bash
LLM_PROVIDER=mock MOCK_LLM_DELAY_MS=250 \
  docker compose -f docker-compose.yml -f docker-compose.observability.yml \
  --profile dev up --scale backend=3
```

Mock keeps forum moderation off the external vLLM while still exercising the shared
model-call semaphore, so every panel moves under load *without* stressing the model.
The dashboard auto-refreshes every 5s: HTTP RED metrics per replica, forum writes/sec by
action (post/comment/DM/reaction), semaphore saturation, and rate-limit rejections.

DB schema + seed (`db/schema.sql`, `db/seed.sql`) auto-apply on first Postgres start. The canonical schema is `db/schema.sql`; incremental changes live in `db/migrations/`.

### Tests & CI

```bash
# Backend (from backend/): lint + tests
ruff check . && python -m pytest tests/ -v

# Frontend (from frontend/): lint + types + tests
npm run lint && npx tsc --noEmit && npm test

# Queue stress harness (≥50 docs, fairness + scalability assertions)
# see backend/loadtests/locustfile_queue_stress.py
```

CI runs all of the above on **every push and pull request** (`.github/workflows/ci.yml`), plus two required gates: the **queue stress test** (the harness above against a real compose stack with the mock model) and a **gitleaks secret scan** over the full git history. On green pushes to `main`, `.github/workflows/deploy.yml` builds images to GHCR (tagged `latest` + short-SHA) and **auto-deploys to the course VM** over SSH (`docker compose pull && up -d`; the VM never builds), then health-checks the public HTTPS endpoint. `main` only moves via reviewed PRs (enforced by a `pre-push` hook — enable once per clone: `git config core.hooksPath .githooks`).

### Production images

```bash
BUILD_TARGET=runtime docker compose build
```

| Image | Dev | Prod (`runtime`) |
|-------|-----|------------------|
| backend | ~9.6 GB | **~2 GB** |
| frontend | ~1.7 GB | **~250 MB** |

The backend installs **CPU-only PyTorch** on purpose: inference is remote over HTTP, so the CUDA torch wheel (pulled transitively by Docling, ~3.5 GB of `nvidia`/`triton`) would never be executed here. Do not "upgrade" it.

## Timeline

| Date | Milestone |
|------|-----------|
| **Apr 15, 2026** | Second results presentation |
| **Jul 8, 2026** | Final presentation (Part B) |
| **Aug 6, 2026** | All documents & fixes submitted |

## Team

**Shahaf Wieder · Barak Sharon · Maxim Budnev**
Technion — Israel Institute of Technology · SE4ML, Spring 2026

## Acknowledgments

- [Achva LGBT Organization](https://achva-lgbt.org.il/) — partner organization and domain expertise
- The original **Inclusify** B.Sc. team — the baseline product this work builds on
- [Qwen](https://huggingface.co/Qwen) — base model · [Docling](https://github.com/DS4SD/docling) — document parsing
