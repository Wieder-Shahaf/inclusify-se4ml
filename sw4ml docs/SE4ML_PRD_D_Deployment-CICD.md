# SE4ML PRD — D · Deployment & CI/CD

**Epic D** · **Points: 10** (5 partial if CI-only) · **Priority: P1** · **FINAL PHASE**
**Status:** Draft v1 · 2026-06-22 · **rev. 2026-06-26** (deploy target → **Azure**; Railway/Modal/R2 moved to the P1 migration) · **Shared context:** `SE4ML_PRD_0_Overview.md`

---

## 1. Summary
A **public, scalable deployment on Azure** — **Azure Container Apps** (backend ×N + frontend), **Azure Database for PostgreSQL**, **Azure Cache for Redis** (queue broker), **Azure Blob Storage**, and the **T4 GPU VM running vLLM** — fronted by a **CI/CD pipeline** (GitHub Actions → **GHCR** → Azure Container Apps) that runs the test suite on every commit and **auto-deploys on green**. Per the local-first principle, **this epic begins only after Epics A–C are green on `docker-compose`** — but the **CI half (tests on commit) can and should run in GitHub Actions from day one** to bank the partial 5 points early.

> **Scope note:** the cost-driven migration to **Railway · Modal · Cloudflare R2** is a separate **P1/client** track. It shares this repo but is **out of SE4ML's deployment scope and grade**. P2 targets the Azure stack the brief offered ("azure cloud server"), which already exists — so this epic is *lower risk* than standing up a fresh stack.

## 2. Goals & Non-Goals
**Goals:** (G-D1) CI tests every commit; (G-D2) auto-deploy on green; (G-D3) public + scalable app on a domain.
**Non-Goals:** building features (A–C); the **Railway/Modal/R2 migration** (separate P1/client track).

## 3. Grade mapping
**5 points** = CI pipeline runs tests on each commit (no deploy). **+5 points** = automatic deployment of the new version on green. Bank the 5 early via GitHub Actions; the deploy 5 comes at the end.

## 4. Current state (verified)
- GitHub Actions **CI exists** (lint + tests on PR).
- `deploy.yml` **builds images but does not deploy** (was awaiting the deploy step / creds) — **finish it** to push to **GHCR** and auto-deploy on green.

## 5. Functional requirements
| ID | Requirement | Tag |
|---|---|---|
| FR-D1 | CI runs the **full test suite on every commit** to the deploy branch; failing tests block. | [BASELINE]→[NEW] |
| FR-D2 | The queue/forum/moderation tests (Epics B/C) are part of the required gate. | [NEW] |
| FR-D3 | On green, the pipeline **auto-deploys**: **build + push images to GHCR** (public) **via `GITHUB_TOKEN`**, then **`az containerapp update`** (backend ×N + frontend); **Azure Postgres** (schema/seed applied); **Azure Cache for Redis**; **Azure Blob** for storage; the **T4 VM vLLM** endpoint serves the model. | [NEW] |
| FR-D4 | The deployed app is **public on a domain** and **scalable** (Container Apps replicas). | [NEW] |
| FR-D5 | Secrets live in **Azure (Container Apps secrets / Key Vault)**, **never in the repo**. | [NEW] |
| FR-D6 | Images are published to **GHCR as public packages** (built artifact only — no source, no secrets), so Azure Container Apps pulls them **without registry credentials**. | [NEW] |

## 6. Non-functional requirements
Inherits **NFR-X1…X9**. Epic-specific: **NFR-D1** reproducible image builds; **NFR-D2** zero secrets in VCS/history; **NFR-D3** rollback path (**Container Apps revision history**).

## 7. Technical design
- **CI:** GitHub Actions — lint + unit/integration/e2e + the **≥50-doc queue stress test** (mock LLM, no GPU) on every commit.
- **Deploy on green:** on a passing run on the deploy branch, **build + push images to GHCR** (`ghcr.io/wieder-shahaf/inclusify-*`, **public packages**, authenticated with the built-in **`GITHUB_TOKEN`** — no registry secrets to manage), then **`az containerapp update`** for backend (×N replicas) + frontend pulling those images (**public ⇒ no pull credentials in Azure**); use **managed Azure Postgres** + **Azure Cache for Redis**; uploads to **Azure Blob**; the **T4 GPU VM** keeps serving vLLM (systemd unit). This **completes the existing `deploy.yml`** (previously build-only).
- **Registry — GHCR over ACR:** the image is the built artifact only (no source, no secrets — secrets arrive via env at runtime), so a **public** package leaks nothing and gives free, unlimited storage; chosen over ACR to stay GitHub-native (token auth, nothing to provision) and platform-neutral. *(If it ever needs to be proprietary: switch to a private GHCR package — Pro = 2 GB — plus a digest-cleanup action.)*
- **Provider/env at deploy:** env flips `LLM_PROVIDER`→**vLLM on the Azure T4 VM**, storage→**Azure Blob**, DB/Redis→**Azure** — no code change (the local-first payoff).
- **Domain + scaling:** **Azure Container Apps ingress** provides TLS, the public domain, and replica load-balancing.

## 8. Local-first relationship
This epic is the **boundary** between local and cloud. Everything it deploys must already be green locally. The CI portion is environment-agnostic (runs in GitHub Actions with the mock providers — no keys).

## 9. Acceptance criteria (Definition of Done)
- AC-D1: a commit with a failing test does **not** deploy; a green commit **does**.
- AC-D2: the deployed URL serves the app publicly over HTTPS on a domain (Container Apps ingress).
- AC-D3: scaling backend replicas on Container Apps increases capacity (observed).
- AC-D4: the **vLLM endpoint on the Azure T4 VM** answers analysis calls in the deployed app; uploads persist to **Azure Blob**.
- AC-D5: a secret scan of the repo/history finds no credentials.
- AC-D6: Azure Container Apps pulls the **public GHCR image** with **no registry credential** configured; the pushed package is visible as public.

## 10. Test plan
Pipeline dry-run on a branch (green → deploy, red → blocked). Post-deploy smoke: login, upload, analyze (cited only if a citation provider is wired — see Epic A), queue a batch, post to forum (moderated). Secret-scan in CI.

## 11. Dependencies
**Upstream:** Epics A–C green locally. *(No staff platform ruling needed — Azure is the brief's sanctioned target.)* **Downstream:** none.

## 12. Risks & mitigations
- **T4 VM always-on cost** → the GPU VM bills even when idle; acceptable for the SE4ML grade window (the cost-optimized scale-to-zero is the **P1 migration's** concern, not P2's). Stop the VM between work sessions to conserve credit. - Secret leakage → env-only + CI secret scan + the repo's commit hooks. - Manual-deploy drift → automate fully in `deploy.yml` so prod == last green commit. - Public-image exposure → the image is the built artifact only (no source/secrets); acceptable. If it ever needs to be private, use a private GHCR package (Pro = 2 GB) + a digest-cleanup action.

## 13. Tasks
- **T-D1.1** `[BASELINE]→[NEW]` Extend GH Actions to run tests on **every commit** on the deploy branch. *(P0 — banks 5)*
- **T-D1.2** `[NEW]` Add B/C tests (incl. the stress test) to the required gate. *(P1)*
- **T-D2.1** `[NEW]` Provision/verify Azure: Container Apps (backend+frontend) + Azure Postgres + Azure Cache for Redis + Blob + the T4 vLLM VM + domain. *(P1)*
- **T-D2.2** `[NEW]` Finish `deploy.yml`: **build + push to GHCR** (public package; `permissions: packages: write` + built-in `GITHUB_TOKEN`) then **`az containerapp update`** pointing at the `ghcr.io` image. *(P1)*
- **T-D2.3** `[NEW]` Auto-deploy on green (GH Actions → Azure). *(P1)*
- **T-D2.4** `[NEW]` Public domain + scaling verified; secrets in Azure env / Key Vault only. *(P1)*
- **T-D2.5** `[NEW]` One-time: set the GHCR package visibility to **public** so Azure pulls without credentials. *(P1)*

## 14. Open questions
**None.** *(Former Q1 — "does Railway/Modal/R2 earn the 10?" — is moot: P2 targets Azure. The moderation-model question Q2 lives in Epic C.)*
