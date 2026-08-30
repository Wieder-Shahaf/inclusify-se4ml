<div align="center">

<img src="frontend/public/Inclusify.png" alt="Inclusify" width="220" />

**LGBTQ+ Inclusive Language Analyzer for Academic Texts**

Inclusify is an NLP-powered web platform developed in partnership with the **Achva LGBT Organization**. It helps researchers, editors, and authors identify LGBTQphobic, outdated, biased, or pathologizing language in academic texts — in both Hebrew and English — and suggests inclusive alternatives.

Built at the Technion and delivered as a working product to Achva, then hardened into a horizontally scalable, fully deployed system with a fair multi-document job queue, a moderated community forum, end-to-end observability, and automated CI/CD.

![TypeScript](https://img.shields.io/badge/TypeScript-5.0+-blue?logo=typescript&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-black?logo=next.js)
![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-316192?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

<br/>

<img src="docs/media/inclusify-demo.gif" alt="Inclusify demo — upload a paper, get severity-graded inclusive-language findings with explanations and alternatives" width="800" />

_▶️ **[Watch the full 50-second walkthrough](docs/media/inclusify-demo.mp4)**_

<sub>⚠️ The clip above was recorded for the **original Inclusify project**, which this one builds on. It shows the single-document analysis flow that predates this version. This project analyses documents **in bulk** — a batch upload feeding a fair priority queue, with per-document reports — so the UI in the clip is not the UI here. See the [screenshots](#screenshots) below for the current product.</sub>

<!-- To embed an inline video PLAYER (instead of a link): open this README in the GitHub web
     editor and drag docs/media/inclusify-demo.mp4 into it — GitHub uploads it and inserts a
     player automatically. The GIF above already autoplays inline. -->

</div>

---

## Try It Live

> ### 🔗 [sweng-group-07.eastus.cloudapp.azure.com](https://sweng-group-07.eastus.cloudapp.azure.com)
>
> **The deployed environment is running, GPU-backed, and fully functional.**

| | URL |
|---|---|
| **App** | https://sweng-group-07.eastus.cloudapp.azure.com |
| **API docs** (Swagger) | https://sweng-group-07.eastus.cloudapp.azure.com/docs |
| **Health** | https://sweng-group-07.eastus.cloudapp.azure.com/health |
| **Model status** | https://sweng-group-07.eastus.cloudapp.azure.com/api/v1/health/model |

This is the **real system**: the QLoRA fine-tuned Qwen2.5-3B model served by vLLM on a Modal GPU, the live job queue, and the moderated forum. Register an account, upload a few papers at once, and watch them analyze in parallel.

> **⚠️ Evaluate the analysis here, not on a local stack.** Inclusify's core feature — actually detecting non-inclusive language, and doing it across many documents concurrently — **requires GPU inference**. A local checkout has no GPU, so it substitutes a mock provider that is a hardcoded 8-phrase substring matcher (see [Run It Locally](#run-it-locally)). The local stack faithfully demonstrates the *engineering* — topology, queue fairness, the moderation **path** (fail-closed, semaphore-bounded, blocking before publish), WebSockets, observability — but it **cannot** demonstrate the **quality** of either model verdict. Under the mock, moderation degrades to the ~15-term lexicon in `backend/app/modules/forum/moderation.py` plus a second hardcoded phrase list, so plainly harmful text that carries no listed term will publish locally. Judge detection **and** moderation quality on the deployed URL above, where the real classifier runs.

**First request after an idle period takes ~2–3 minutes.** The GPU runs scale-to-zero on Modal, so a cold start loads the model before the first analysis; subsequent requests return in seconds. This is a deliberate cost trade-off, not a fault — the app-side `MODEL_SCALE_TO_ZERO` guard keeps the recurring health poll from pinning an idle GPU warm.

<sub>Deployed on the course-provided Azure VM. Caddy terminates Let's Encrypt TLS in front of the nginx edge, and an external uptime monitor watches `/health`.</sub>

---

## Run It Locally

Use this to inspect the **architecture and engineering**: the scalable topology, the fair multi-document queue, the moderated forum, WebSocket notifications, and the full observability stack. The whole system — Postgres, Redis, blob storage, the FastAPI backend, the queue worker, the Next.js frontend, an nginx edge, and six observability services — comes up on Docker Compose with **no GPU, no cloud account, and no API keys**.

**Prerequisites:** Docker Desktop (or Docker Engine + Compose v2) and `openssl`. Give Docker ~8 GB of RAM.

```bash
git clone https://github.com/Wieder-Shahaf/inclusify-se4ml.git
cd inclusify-se4ml

# 1. Create your env file
cp .env.example .env

# 2. Generate the ONE required secret (compose refuses to start without it)
printf 'JWT_SECRET=%s\n' "$(openssl rand -base64 48)" >> .env

# 3. No GPU locally: substitute the mock analysis provider (see caveat below)
printf 'LLM_PROVIDER=mock\nMOCK_LLM_DELAY_MS=500\n' >> .env

# 4. Start everything (first build takes a while — the backend image is large)
docker compose --profile dev up
```

Then open **<http://localhost>** — the nginx edge is the single public entry point.

| What | Where |
|---|---|
| **App** | <http://localhost> |
| **API docs** (Swagger) | <http://localhost/docs> |
| **Health check** | <http://localhost/health> |
| **Feature flags** | <http://localhost/api/v1/config> |
| **Grafana** | <http://localhost/grafana> |

The database schema and seed data (`db/schema.sql`, `db/seed.sql`) are applied **automatically** on the first Postgres start — you never run `psql` by hand. To re-seed from scratch: `docker compose down -v`.

### Is it working?

```bash
curl http://localhost/health              # {"status":"healthy",...}
curl http://localhost/api/v1/config       # {"queue":true,"forum":true}
```

Register an account at <http://localhost>, then upload several documents at once to watch the queue schedule them, stream live per-document status over WebSockets, and light up the Grafana dashboards.

### Observability — included by default

You do not opt in. `docker-compose.yml` `include:`s `docker-compose.observability.yml`, so the single `docker compose --profile dev up` above also starts six telemetry services, and the backend and worker are already pointed at them (`OTEL_EXPORTER_OTLP_ENDPOINT` defaults to the collector).

| Service | Role |
|---|---|
| **OTel Collector** | Receives OpenTelemetry traces + metrics from backend and worker |
| **Tempo** | Distributed trace storage |
| **Prometheus** | Metrics storage |
| **Loki** + **Promtail** | Log aggregation and shipping |
| **Grafana** | Provisioned dashboards — **<http://localhost/grafana>** |

Why it is on by default: this system's interesting behavior is *asynchronous and distributed*, so it is largely invisible from the UI alone. The traces are what let you actually see it — **one connected trace follows a single document from HTTP upload, through the Redis queue, into whichever worker picked it up, out to the WebSocket notification**. The dashboards make queue fairness visible per client (proof that one user's large batch is not starving another's single file) and show request load spreading across backend replicas when you scale them.

Open Grafana right after the stack is up and it will be idle — that is expected. Upload a few documents first, or run the [load demo](#observability) below to drive traffic through it.

To opt out, set `OTEL_EXPORTER_OTLP_ENDPOINT=` (empty) in `.env`; the app runs unchanged without telemetry.

### ⚠️ What the local mock is, and is not

`LLM_PROVIDER=mock` does **not** run the model. `MockLLMProvider` (`backend/app/modules/analysis/provider.py`) is a deterministic substring scan over **8 hardcoded phrases** — 6 English (`"sexual preference"`, `"transgendered"`, `"sex change"`, …) and 2 Hebrew equivalents — with an artificial `MOCK_LLM_DELAY_MS` delay so queue scheduling and fairness are observable.

It exists so the *engineering* is testable without a GPU: the queue, the per-process model-call semaphore, forum moderation, WebSockets, and the concurrency tests all exercise real code paths. It tells you **nothing** about detection quality. Text containing none of those 8 phrases returns zero findings — that is the fixture working as designed, not a bug.

**To run real analysis locally**, point the stack at a GPU-backed OpenAI-compatible vLLM endpoint instead of the mock:

```bash
# Drop the LLM_PROVIDER=mock line, then set:
VLLM_URL=https://<your-vllm-endpoint>
VLLM_API_KEY=<token>          # if the endpoint requires Bearer auth
MODEL_SCALE_TO_ZERO=true      # if it is serverless — stops the 30s health poll
                              # from cold-starting and pinning the GPU warm
```

Otherwise, evaluate analysis on the [deployed environment](#try-it-live), which is already wired to exactly that.

### Notes on configuration

- **`JWT_SECRET` is the only variable you must set.** Every other backend setting has a working default in `docker-compose.yml`. The app deliberately rejects empty and placeholder secrets at startup rather than booting insecurely.
- **Google OAuth and email are optional.** Leave `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` and the `SMTP_*` variables empty; sign-in with email/password still works and the app logs a warning instead of failing when it cannot send mail. (Email uses plain SMTP — for Gmail you need an App Password, not your account password.)

---

## What It Does

- Detects problematic language with **severity grading** (High / Medium / Low)
- Provides **educational explanations** and **inclusive alternatives** per finding
- Supports **Hebrew and English** academic texts with full RTL layout
- Parses **PDF / DOCX / PPTX / TXT**, with OCR fallback for scanned PDFs
- Generates **downloadable reports** for authors and editors
- **Private mode**: analysis without storing any text to the database, enforced down to a DB constraint
- **Admin dashboard**: usage analytics, user + role management, model performance monitoring, user feedback
- **Multi-document queue**: upload N documents and get N independently tracked jobs, scheduled fairly so one user's large batch cannot starve another user's single file
- **Community forum**: posts, comments, reactions, and direct messages, with every write scanned by LLM moderation before it is published

---

## Screenshots

### Analyze — upload a batch
Documents are analysed in bulk: drop up to 10 files at once and each becomes an
independently tracked job in the priority queue, rather than one document at a time.
![Analyze page with multi-file upload](docs/screenshots/analyze.png)

### Findings, per document
Open any completed document from My Analyses for its inclusivity score and the full
findings list — severity, category, the explanation, and the suggested rewrite.
![Findings drawer for one analysed document](docs/screenshots/findings-drawer.png)

### Downloadable report
Every analysis exports to a shareable PDF: score, findings by category, and each
finding with its suggested fix.
![First page of an exported analysis report](docs/screenshots/report-pdf.png)

### Hebrew / RTL
Full right-to-left layout with a bilingual interface.
![Hebrew RTL analyze page](docs/screenshots/analyze-he.png)

### Landing Page
![Landing Page](docs/screenshots/landing.png)

### Glossary
![Glossary](docs/screenshots/glossary.png)

### Admin Dashboard
![Admin Dashboard](docs/screenshots/admin.png)

### My Analyses — per-document status, score and findings
Every uploaded document with its inclusivity score and severity breakdown. Multi-document uploads become independently tracked jobs that appear here as they finish.
![My Analyses](docs/screenshots/dashboard.png)

### Community Forum
Threads with reactions and comment counts. Every write is screened before it publishes.
![Community forum](docs/screenshots/forum.png)

### Thread Detail
![Forum thread with comments](docs/screenshots/forum-post.png)

### Direct Messages
Real-time DMs over a per-user WebSocket channel, with unread state.
![Direct messages](docs/screenshots/forum-messages.png)

### Observability — Grafana
Live request rate and latency. Provisioned dashboards also cover queue fairness per client, per-replica HTTP, moderation cost, and logs.
![Grafana traffic dashboard](docs/screenshots/grafana-traffic.png)

<sub>These screenshots are captured from a running local stack by [`scripts/capture-screenshots.mjs`](scripts/capture-screenshots.mjs), so they can be regenerated rather than hand-collected. The forum content is seeded demo data. Two are the exception: **Findings, per document** and **Downloadable report** show a real analysis run against the GPU deployment, because a local stack substitutes an 8-phrase mock matcher and cannot produce a representative result.</sub>

---

## Architecture

<img src="docs/architecture.png" width="900" alt="Inclusify system architecture: a browser reaches an nginx edge (Caddy terminates TLS in the deployed environment) which routes the Next.js frontend, the scaled FastAPI backends and WebSockets. Document analysis is enqueued in Redis, fairly scheduled to Arq workers, and sent through a swappable analysis port and a circuit breaker to vLLM on a serverless Modal GPU, then persisted to PostgreSQL and blob storage before a report-ready WebSocket push. An always-on OpenTelemetry stack traces the whole path." />

<sub>Source: [`docs/diagrams/architecture.html`](docs/diagrams/architecture.html) — regenerate with `node docs/diagrams/render.mjs`.</sub>

The backend and worker are stateless and share one image, so both scale horizontally; nginx round-robins across backend replicas via Docker DNS. Analysis runs behind a pluggable provider interface, so the local mock and the production GPU endpoint are a single environment variable apart — the same code path with different configuration.

**Engineering highlights**

- **Fair multi-document queue** — a two-level scheduler: weighted fair queueing across users so one client's 100-document batch cannot bury another's single file, plus urgency / shortest-job-first / aging within each user. Processed by scalable Arq workers, with per-user WebSocket "report ready" notifications and live per-document status.
- **Resilience** — a circuit breaker wraps every model call; when the upstream model is down, requests fail fast with a clear error and a UI banner instead of silently returning "no issues found".
- **Security** — Redis-backed rate limiting that holds across replicas, a strict CORS allowlist, security headers, OAuth CSRF protection, and real refresh-token revocation on logout. A `gitleaks` scan over the full git history gates every commit.
- **Moderated forum** — posts, comments, reactions, and real-time DMs over per-user WebSocket channels. Every write is screened before publish (lexicon plus a one-shot classifier, bounded by the backend's own model-call semaphore — the worker holds a separate instance for analysis) and shielded by per-user caps, a burst guard, and a media size cap. Screening is fail-closed: if the classifier can't be reached the write is refused with a 503 rather than published unchecked, so a cold-starting GPU can make a submit take a couple of minutes (the composer says so).
- **Observability** — OpenTelemetry traces and metrics from both backend and worker flow to an OTel Collector, then Tempo / Prometheus / Loki, with provisioned Grafana dashboards. One connected trace follows a document from upload, through the async queue, to its WebSocket notification.
- **Cost-aware GPU** — inference is remote and serverless (scale-to-zero), so an idle system bills nothing. The `MODEL_SCALE_TO_ZERO` guard makes the recurring model-health poll infer state from the circuit breaker rather than pinging the endpoint, which would otherwise cold-start and pin the GPU warm around the clock.
- **Feature flags** — `GET /api/v1/config` reports which post-baseline features are live, so the frontend degrades cleanly rather than calling endpoints that are switched off.

---

## Tech Stack

| Layer | Technologies |
|-------|-------------|
| **Frontend** | Next.js 16 (App Router), TypeScript, Tailwind v4, Framer Motion, next-intl (HE/EN, RTL), SWR |
| **Backend** | FastAPI, Python 3.11, Pydantic v2, asyncpg |
| **Queue & caching** | Redis 7 — Arq job queue, rate limiting, refresh tokens |
| **Database** | PostgreSQL 16 |
| **Storage** | Azure Blob, with the Azurite emulator locally, behind a storage port |
| **ML / AI** | QLoRA fine-tuned Qwen2.5-3B-Instruct served by vLLM — serverless on a Modal GPU (scale-to-zero) in the deployed environment, or any OpenAI-compatible endpoint via `VLLM_URL`; Docling + Tesseract OCR for document parsing |
| **Observability** | OpenTelemetry, OTel Collector, Tempo, Prometheus, Loki, Grafana |
| **Edge & infra** | Caddy (Let's Encrypt TLS) → nginx edge, Docker multi-stage builds, GitHub Actions → GHCR → SSH auto-deploy |

---

## Development

### Scaling the stateless tiers

`backend` and `worker` publish no host ports, so both can be replicated freely:

```bash
docker compose --profile dev up --scale backend=3 --scale worker=4
```

### Observability

The stack comes up by default — see [Observability — included by default](#observability--included-by-default) for what runs and why.

Grafana is served **behind the edge at <http://localhost/grafana>** and deliberately publishes no host port, because a direct port would 404 under the subpath. Prometheus is on `:9090`, Tempo on `:3200`, Loki on `:3100`, and the collector's OTLP/HTTP receiver on `:4318`.

For a split-screen load demo, mock the model and scale the backend so the per-replica panels visibly diverge:

```bash
LLM_PROVIDER=mock MOCK_LLM_DELAY_MS=250 \
  docker compose --profile dev up --scale backend=3
```

The mock keeps forum moderation off the external model while still exercising the per-process model-call semaphore, so every panel moves under load without stressing a GPU.

### Tests

```bash
# Backend (from backend/)
pip install -r requirements-dev.txt
pip install ruff==0.16.4          # ruff is pinned in CI but not in requirements-dev.txt
ruff check .
python -m pytest tests/ -v         # tests needing a live GPU endpoint skip themselves

# Frontend (from frontend/)
npm ci
npm run lint
npx tsc --noEmit                  # typecheck (no npm script — this is the path CI uses)
npm test                          # jest + Testing Library + jest-axe
```

A backend run reports **22 skipped**, and that is the intended result. The
`tests/test_vllm_integration.py` suite talks to a real model server, so it is
gated on `VLLM_URL` being set to something other than `localhost` and answering
on `/v1/models` — CI deliberately points that variable at localhost so the
suite never burns GPU time on every push. Run it deliberately, against a live
endpoint, when you want it:

```bash
VLLM_URL=http://<host>:8001 python -m pytest tests/test_vllm_integration.py -v
```

The two `test_blob_storage_integration.py` cases skip on the same principle and
run as soon as Azurite is reachable — they pass against the Compose stack.

### CI/CD

CI runs **9 jobs** on every push and pull request: backend lint and tests, `pip-audit`, frontend lint and `npm audit`, frontend typecheck, frontend unit tests, an **end-to-end browser test** driving the real UI through the nginx edge against a full Compose stack, a repo-structure check, a **queue stress test** against that stack with the mock model, and a **`gitleaks`** scan over the full git history.

Deployment is **gated on that CI run**: `Build & Deploy` triggers on the CI workflow *completing* for `main` and refuses to run unless its conclusion is `success`, so a commit whose tests failed — or whose run was cancelled — never ships. On a green run, images are built to GHCR (tagged `latest` plus short-SHA) and **auto-deployed to the Azure VM over SSH** (`docker compose pull && up -d` — the VM never builds), after which the public HTTPS endpoint is health-checked.

`main` only moves via reviewed pull requests, enforced locally by a `pre-push` hook — enable it once per clone:

```bash
git config core.hooksPath .githooks
```

### Production images

```bash
BUILD_TARGET=runtime docker compose build
```

`BUILD_TARGET` selects the Dockerfile stage for both services. The default (`development`) ships hot-reload and full dependencies; `runtime` produces the optimized, slim production images.

The backend installs **CPU-only PyTorch** on purpose. Inference runs remotely over HTTP (`VLLM_URL`), so the CUDA build of torch — pulled transitively by Docling — would add ~3.5 GB of `nvidia`/`triton` libraries that are never executed in this container. Do not "upgrade" to the default torch wheel.

---

## Project Poster

<div align="center">

<img src="docs/poster/poster-preview.png" width="620" alt="Inclusify conference poster: purpose, system architecture, the multi-document priority queue, the moderated forum, model and evaluation, deployment and CI/CD, observability, testing, the analysis pipeline, and limitations." />

_📄 **[View the full poster (PDF, B1 700×1000mm)](docs/Inclusify-Poster-SE4ML.pdf)**_

</div>

<sub>Authored as HTML at [`docs/poster/poster.html`](docs/poster/poster.html) — regenerate the PDF and preview with `node docs/poster/render.mjs`.</sub>

---

## Team

**Shahaf Wieder · Barak Sharon · Maxim Budnev**
Technion — Israel Institute of Technology

---

## Acknowledgments

- [Achva LGBT Organization](https://www.achvalgbt.org.il) — partner organization and domain expertise
- [Qwen](https://huggingface.co/Qwen) — base model
- [Docling](https://github.com/DS4SD/docling) — document parsing
