# SE4ML PRD — 0 · Overview & Shared Context

**Project:** Inclusify (SE4ML hardening of the B.Sc. NLP webapp)
**Course:** Software Engineering for ML — Technion, Spring 2026
**Team:** Shahaf Wieder (318159506) · Max Budenv (323651281) · Barak Sharon (207283888)
**Final due:** ≈ 23 Aug 2026 · **Penalties:** −5 / bug · −5 / week late
**Status:** Draft v1 · 2026-06-22 · **rev. 2026-06-26** (deploy target → **Azure**; agent integration → **P3**, P2 builds the seam only)
**Companion:** `Inclusify_SE4ML_Staff-Alignment_Integration_PRD-Foundation_2026-06-22.html` (strategy dossier)

---

## 1. Purpose & how to use this PRD set

This is the index and shared context for the SE4ML PRD set. **Cross-cutting facts live here; each epic PRD references this file instead of repeating it.** Read this first, then the epic PRD you're implementing.

| PRD | Epic | Points | File |
|---|---|---|---|
| **0** | Overview & shared context | — | `SE4ML_PRD_0_Overview.md` |
| **A** | Faithful Proposal Delivery (Core Webapp) | ≈60–70 | `SE4ML_PRD_A_Core-Webapp.md` |
| **B** | Parallelization I — Multi-Document Priority Queue | 10 | `SE4ML_PRD_B_Document-Queue.md` |
| **C** | Parallelization II — Online Forum + LLM Moderation | 10 | `SE4ML_PRD_C_Forum-Moderation.md` |
| **D** | Deployment & CI/CD | 10 | `SE4ML_PRD_D_Deployment-CICD.md` |
| **E** | Grade Protection | (protects all 100) | `SE4ML_PRD_E_Grade-Protection.md` |

---

## 2. The product & the immutable baseline

**Inclusify** is a bilingual (HE/EN) NLP web platform that detects LGBTQphobic / biased / pathologizing language in academic texts and proposes inclusive rewrites, powered by a fine-tuned **Qwen2.5-3B LoRA**. Built for the Achva LGBT organization.

The **B.Sc. final project is the immutable baseline** — its NLP quality and core product are *given*. SE4ML does **not** re-grade the model; it grades the **software engineering** added on top. Do not break or remove baseline functionality.

**Verified baseline state (2026-06-22):**
- Backend: FastAPI (async, Pydantic v2, asyncpg); auth via FastAPI-Users (JWT + Google OAuth); analysis via `HybridDetector` → vLLM client; circuit breaker (`pybreaker`).
- Frontend: Next.js 16 (App Router, HE/EN, RTL).
- DB: PostgreSQL 16, canonical schema in `db/schema.sql`. **Citation tables `guideline_sources` / `glossary_terms` / `suggestions.source_id` exist but are unused (empty).**
- A **WebSocket manager (`ws_manager`) already exists** in `backend/app/modules/admin/router.py` (`/ws`).
- `docker-compose.yml` has **postgres, redis, azurite, backend, frontend** — **no nginx, no backend scaling, no queue, no forum** (all greenfield).
- CI: GitHub Actions runs lint + tests on PR; `deploy.yml` builds images but does **not** deploy.

---

## 3. Grade rubric & strategy

| Component | Points | Split |
|---|---|---|
| Project Proposal (working webapp delivering everything promised) | **60–70** | likely carries the extra 10 toward 100 |
| Parallelization | **20** | doc queue 10 (3 feature + 7 quality) · forum 10 (5 feature + 5 quality) |
| Deployment & CI/CD | **10** | 5 partial if CI-only |
| **Total (team-confirmed)** | **100** | |

**Strategy (the dominant insight):** the staff explicitly de-emphasized backend/containers and added features to **force concurrency engineering**. Points are in queues, fairness, concurrent moderation, deployment, CI — **not** NLP quality. Each bug is −5, so **fewer features shipped clean** beats more features with defects. Partial credit per feature ⇒ go breadth-first, then depth on the 7-pt queue-quality and 5-pt moderation-quality items.

---

## 4. Architecture — local-first; deploy target **Azure** (P2)

> **Scope split (rev. 2026-06-26):** P2 (SE4ML) deploys to the **Azure** stack the brief offered. The cost-driven migration to **Railway · Modal · Cloudflare R2 is a P1/client-only track** — it shares this repo but is **out of SE4ML scope**.

The app uses **ports & adapters**, so "local vs cloud" is a config swap, not a rewrite.

| Concern | **Local — build & verify now** | Cloud — deploy (later, Epic D) — **Azure** |
|---|---|---|
| App · API · frontend | `docker-compose` services | Azure Container Apps |
| Postgres | `postgres:16` container | Azure Database for PostgreSQL (Flexible Server) |
| Redis (cache + queue broker) | `redis:7` container | Azure Cache for Redis |
| Object storage | **Azurite** (Azure Blob emulator) — matches the cloud target | Azure Blob Storage |
| LLM (Qwen) | **MockLLM** (no GPU/keys) · optional local model | vLLM on the Azure **T4 GPU VM** |
| Public entry / scaling | nginx (optional) + `--scale backend=N` | Azure Container Apps ingress (TLS + replicas) |
| CI / deploy | GitHub Actions — tests only (partial 5 pts) | + ACR build/push + `az containerapp update` on green (full 10) |

**Analysis-provider seam:** P2 builds a **pluggable analysis/moderation provider** behind a stable interface — default **MockLLM** (local/tests) and **HybridDetector** (product fallback), selected by `LLM_PROVIDER` (mock locally → vLLM on the Azure T4 VM in cloud). The **`inclusify-audit-agent`** (a LangGraph ReAct + Reflection + Agentic-RAG agent from the parallel AI-Agents course) is an **optional provider**: P2 lays the seam (interface, citation-display plumbing, a documented sidecar slot); **the actual agent wiring — and the citation tables it would populate — is a P3 deliverable, not part of the SE4ML grade.** The agent's standalone profile (MockLLM + Chroma) must stay green for the **AI-Agents Demo Day (6–20 Jul 2026)**.

---

## 5. Cross-cutting non-functional requirements (apply to all epics)

- **NFR-X1 Security:** Argon2 hashing; JWT + revocable refresh; Google OAuth (CSRF state); 3-tier RBAC [editorial note, T-A3.7, 2026-07-02: verification found the middle tier (`org_admin`) unreachable by design — no schema value, no assignment path; the shipped/graded system is two-tier, `user`/`site_admin`. See `backlog/epic-A/A-S6-baseline-verify/T-A2.1.md`.]; 100% parameterized SQL; Pydantic validation on every input; security headers.
- **NFR-X2 CORS:** explicit method/header allowlist; **no wildcard with credentials**; per-environment origins; preflight caching.
- **NFR-X3 Rate limiting:** Redis-backed, correct across replicas; 429 + `Retry-After`. (Built in Epic A, reused by Epic C.)
- **NFR-X4 Async-everywhere:** non-blocking I/O (asyncpg + async HTTP); no sync calls on the request path.
- **NFR-X5 Statelessness:** backend holds no per-request state in memory → horizontally scalable.
- **NFR-X6 Graceful degradation:** LLM/store failures return clean 5xx + banner; never crash ("never *it crashes*").
- **NFR-X7 Reproducibility:** pinned deps; `docker compose up` self-initializes (schema + seed); secrets only via env, never in repo.
- **NFR-X8 Observability:** structured logs; key metrics persisted (`model_metrics`) and visible on the admin dashboard.
- **NFR-X9 Feature-flag UX:** every P2-only feature (queue, forum) is gated in **both API and UI** via one backend-sourced capability check (`GET /api/v1/config` → e.g. `{"queue":true,"forum":false}`). With a flag **off**, the UI shows the unchanged **P1 product** — no dead affordances, no broken calls. The flag-off branch is the existing baseline; the flag-on branch is purely additive.

---

## 6. Local-first principle & dev stack

1. Build and verify **everything** on `docker-compose` with local/mock providers.
2. Use **MockLLM** for the model so the graded concurrency work (queue, moderation) needs **no GPU and no keys** — the staff brief itself suggests a "mock LLM with artificial delay."
3. Only after the full app is green locally do the **Azure** cloud services (Container Apps · Postgres · Cache for Redis · Blob · the T4 vLLM VM) come in (Epic D) — an env-var swap.
4. **Recommendation:** use **Azurite** locally so the storage code path matches the **Azure Blob** target — what you test locally is what you ship. *(The S3/MinIO→R2 path belongs to the separate P1 migration.)*

---

## 7. Build sequence & dependencies

```
A1 (topology: nginx/scale)  ──►  A4 (provider seam, MockLLM)  ──►  B (queue: worker calls provider)
                                          │                              │
                                          └────────────► C (forum + moderation: reuse B's infra)
A3.3 (Redis rate limiter) ───────────────────────────────► C2 (anti-spam)
A–C all green locally  ──►  D (deploy to Azure)  ;  E runs continuously, freeze before 23 Aug
   (agent integration = separate P3 track, slots into the A4 provider seam)
```

Build A → B → C locally; verify; then D. E (grade protection) is continuous.

---

## 8. Open questions for staff (one short message)

1. **Deployment platform** — *resolved:* P2 targets the **Azure** stack the brief offered (Container Apps + Postgres + Cache for Redis + Blob + the T4 vLLM VM). *(The Railway/Modal/R2 lean stack is the separate P1/client migration, out of SE4ML scope — no staff ruling needed.)*
2. **Moderation model** — must every forum message use the **same Qwen-3B**, or is a **lighter/faster classifier** acceptable for the per-message check?
3. *(Courtesy)* notify that P2 builds a **pluggable analysis-provider seam** (default MockLLM/HybridDetector); the **audit-agent integration itself is a separate P3 deliverable**, not part of the SE4ML grade.
4. *(Optional)* confirm the extra 10 toward 100 sits on the base webapp (→ 70).

---

## 9. Conventions

- **Requirement IDs:** `FR-<epic><n>` (functional), `NFR-<epic><n>` (non-functional), `AC-<epic><n>` (acceptance), `T-<epic><n>` (task). Cross-cutting NFRs are `NFR-X<n>` (this file).
- **Task tags:** `[BASELINE]` exists/verify · `[GAP]` promised/planned, not built · `[NEW]` net-new SE4ML · `[AGENT-SEAM]` P2 builds the provider interface/seam · `[AGENT]` the actual agent wiring (**P3 scope**, out of SE4ML grade).
- **Priority:** P0 (blocks the grade) · P1 (core points) · P2 (quality/polish).

## 10. Glossary

- **Agent** — `inclusify-audit-agent`, the LangGraph auditor; an **optional** analysis/moderation provider that **P3** wires into the P2 seam (not required for the SE4ML grade).
- **Provider swap** — changing `LLM_PROVIDER` / `LLM_BASE_URL` env to select the analysis provider (**MockLLM** locally, **vLLM on the Azure T4 VM** in cloud) with no code change. The audit-agent is one optional provider, wired by P3.
- **SJF** — shortest-job-first scheduling (here: by document length). **Aging** — raising a waiting job's priority over time to prevent starvation. **Fair-share / WFQ** — scheduling that prevents one client from monopolizing the queue.
