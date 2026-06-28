# SE4ML PRD — A · Faithful Proposal Delivery (Core Webapp)

**Epic A** · **Points: ≈60–70** (largest single bucket) · **Priority: P0**
**Status:** Draft v1 · 2026-06-22 · **rev. 2026-06-26** (storage → Azure Blob; Story A4 → provider seam, agent wiring is P3) · **Shared context:** `SE4ML_PRD_0_Overview.md`

---

## 1. Summary
Deliver, on the deployed app, **every claim made in the proposal** — the 6-service topology, per-client personal area, security/CORS depth, and (upgrade) grounded, citable analysis. The instructor will check "all that was mentioned in the proposal, and you will be checked accordingly," so absence = lost points and likely bugs (−5 each).

## 2. Goals & Non-Goals
**Goals:** (G-A1) the proposal's architecture is real and demonstrable; (G-A2) each client has a private area with their documents/reports; (G-A3) security & CORS are explicit and correct; (G-A4) analysis explanations become *citable* by building the **provider seam + citation-display plumbing** (the agent that fills them is P3).
**Non-Goals:** retraining/improving the model (baseline); the queue/forum (Epics B/C); cloud deploy (Epic D); **the actual agent integration (P3)**.

## 3. Grade mapping
This is the 60 (likely 70) "proposal" bucket. It is graded against the proposal infographic. The citation **seam** (Story A4) is *functionality* that strengthens "implements your proposed idea"; the agent that fills it is **P3**.

## 4. Current state (verified)
- Auth (Argon2/JWT/OAuth/RBAC), analysis (`HybridDetector` → vLLM), circuit breaker, blob upload (Azurite), private mode — **present**.
- **Gaps:** no `nginx`, no backend scaling, no Redis rate-limiter in code; CORS must be verified non-permissive; citation tables empty.

## 5. Functional requirements
| ID | Requirement | Tag |
|---|---|---|
| FR-A1 | A reverse-proxy/edge is the only public entry; internal services (db/redis/storage) are not publicly reachable. | [GAP] |
| FR-A2 | Backend runs as **N stateless replicas** behind load balancing; proven via `--scale backend=N` locally. | [GAP] |
| FR-A3 | Authenticated users have a **personal area** listing their uploaded documents and each report, with per-document status. | [NEW] |
| FR-A4 | History, report export (PDF), and private-mode (no text stored) work per proposal. | [BASELINE] |
| FR-A5 | Object storage uses **Azure Blob** behind a storage interface (Azurite local → Azure Blob cloud). | [GAP] |
| FR-A6 | Analysis findings are **persisted** to `findings` / `suggestions`; the citation tables (`guideline_sources` / `glossary_terms` / `suggestions.source_id`) are **wired to be populated by whatever provider supplies citations** (none from MockLLM/HybridDetector; the agent provider — P3 — fills them). | [AGENT-SEAM] |
| FR-A7 | The "Why?" explanation **surfaces a citation when the provider supplies one**, or is marked unverified. (Display plumbing is P2; the agent that supplies real citations is P3.) | [AGENT-SEAM] |
| FR-A8 | The existing `HybridDetector` is the **default analysis provider** behind the interface (instant fallback; the agent is an optional provider). | [BASELINE] |

## 6. Non-functional requirements
Inherits **NFR-X1…X9**. Epic-specific: **NFR-A1** rate limiting strict on `/analyze`, `/upload`, `/auth`; **NFR-A2** CORS allowlist verified against each environment; **NFR-A3** a failed/absent analysis provider (e.g., agent sidecar down or not wired) must not break the analyze path — fall back to `HybridDetector`.

## 7. Technical design
- **Topology:** add an `nginx` service to compose for local parity + `limit_req`; backend stateless so `--scale backend=N` works. In cloud (Epic D) **Azure Container Apps ingress** provides the public entry + replica load-balancing — keep nginx as an optional internal `limit_req` layer. *(Decision A1.1: nginx as internal limit_req layer vs rely on Container Apps ingress — record in the report.)*
- **Storage:** keep the **Azure Blob** path behind a storage interface; run **Azurite** locally → Azure Blob in cloud. *(The S3/`boto3`→R2 adapter is the separate P1 migration — out of P2 scope.)*
- **Provider seam (Story A4):** P2 builds a **pluggable analysis provider** behind a stable interface, with **MockLLM** (local/tests) and **HybridDetector** (product fallback) implementations, a documented **sidecar slot**, and `LLM_PROVIDER` config (mock locally → vLLM on the Azure T4 VM in cloud). **P3 owns the actual agent wiring** — running the `inclusify-audit-agent` sidecar, mapping its output into the citation tables, and surfacing real citations in the "Why?" UI.
- **Data model:** no schema change needed for citations (tables exist) — P2 wires the **read/display** path; the citation **write** path (from the agent) is **P3**.

## 8. Local-first plan
Everything verifiable on `docker-compose`: scaled backend behind nginx; **Azurite** for storage; the **default provider on MockLLM** (deterministic; no citations) / HybridDetector. No GPU/keys required. *(The agent sidecar provider is wired in P3.)*

## 9. Acceptance criteria (Definition of Done)
- AC-A1: `docker compose up --scale backend=3` serves through one public entry; internal ports not exposed.
- AC-A2: a logged-in user sees only their own documents/reports; another user cannot access them (RBAC enforced).
- AC-A3: **with a citation-supplying provider configured**, an analyzed finding shows a citation sourced from `guideline_sources`, persisted and re-loadable; **with the default provider, the finding is correctly marked unverified.** *(Real agent-sourced citations are validated in P3.)*
- AC-A4: CORS rejects a disallowed origin and never returns `*` with credentials (test asserts this).
- AC-A5: with **no agent provider wired (or the sidecar down)**, `/analyze` still returns results via the **default provider (`HybridDetector`)** — graceful fallback.
- AC-A6: uploads round-trip through the storage interface against **Azurite** (Azure Blob locally).

## 10. Test plan
Unit: storage adapter, citation display mapping, CORS config. Integration: `/upload`→`/analyze`→persisted finding (cited only when a provider supplies it); RBAC on personal area. E2E: full upload→analysis→report. Resilience: provider/agent-sidecar-down fallback; LLM circuit-breaker open → clean 503.

## 11. Dependencies
None upstream (foundation). Downstream: **A1/A2 topology blocks Epic B**; **A4 the provider seam (not the agent) blocks B's worker**; **A3.3 limiter feeds Epic C**.

## 12. Risks & mitigations
- Proposal-vs-impl gap (planned degree work) → build A1/A2 first. - Provider/agent deps bloat backend image → sidecar isolation (the agent sidecar is **P3**). - Storage: **stay on Azure Blob (Azurite local) → no deploy-time SDK rewrite for P2**; the S3/R2 swap is the P1 migration.

## 13. Tasks
- **T-A1.1** `[GAP]` Decide nginx role under **Container Apps ingress**; add nginx to compose (local + degree project); point domain at backend/nginx. *(P0)*
- **T-A1.2** `[GAP]` Make backend stateless; verify `--scale backend=3` behind the edge. *(P0)*
- **T-A1.3** `[GAP]` Keep internal services private (no published ports in prod profile). *(P1)*
- **T-A1.4** `[GAP]` **Storage interface + Azure Blob path; Azurite in compose**; verify schema+seed+Redis under scale. *(P1 — the P1 migration later adds the S3/R2 backend.)*
- **T-A1.5** `[NEW]` Document the service map in the report. *(P2)*
- **T-A1.6** `[NEW]` **Capabilities endpoint** `GET /api/v1/config` exposing which P2-only features are enabled (`FEATURE_QUEUE` / `FEATURE_FORUM` from `config.py`); the frontend reads it to gate UI (NFR-X9). Shared infra consumed by Epics B + C. *(P0 — unblocks all P2-only UI)*
- **T-A2.1** `[BASELINE]` Verify Argon2/JWT/OAuth/RBAC live. *(P1)*
- **T-A2.2** `[NEW]` Personal dashboard: per-document list + status. *(P0 — feeds Epic B)*
- **T-A2.3** `[BASELINE]` Verify history / export / private-mode vs proposal. *(P1)*
- **T-A3.1** `[BASELINE]` Verify parameterized SQL, Pydantic, security headers. *(P1)*
- **T-A3.2** `[GAP]` CORS allowlist (no `*`+credentials), per-env origins, preflight cache. *(P1)*
- **T-A3.3** `[GAP]` Redis-backed rate limiter (cross-replica) + 429/`Retry-After`. *(P0 — shared w/ Epic C)*
- **T-A3.4** `[BASELINE]` Circuit breaker → clean 503 + banner. *(P1)*
- **T-A4.1** `[AGENT-SEAM]` **Provider interface + MockLLM/HybridDetector implementations + `LLM_PROVIDER` config + documented sidecar slot.** *(P0)*
- **T-A4.2** `[AGENT-SEAM]` Persist findings/suggestions; **wire the citation read/display path** (tables filled only when a provider supplies citations). **Agent-sourced citation writes → P3.** *(P0)*
- **T-A4.3** `[AGENT-SEAM]` "Why?" UI **renders citations when present** (unverified otherwise). *(P1)*
- **T-A4.4** `[BASELINE]` **HybridDetector as the default provider** behind the interface (feature-flagged fallback). *(P1)*
- **T-A4.5** `[AGENT]` **(P3 scope — tracked in the agent project, out of SE4ML grade)** Wire `inclusify-audit-agent` as a provider; map output → citation tables; surface real citations.

## 14. Open questions
Inherits Overview Q4 (is the proposal 70?). No epic-specific blocker.
