# SE4ML PRD — B · Parallelization I: Multi-Document Priority Queue

**Epic B** · **Points: 10** (3 feature + **7 quality**) · **Priority: P0**
**Status:** Draft v1 · 2026-06-22 · **rev. 2026-06-26** (worker calls the Epic-A analysis-provider seam; agent = optional P3; cloud model = Azure T4 VM) · **Shared context:** `SE4ML_PRD_0_Overview.md`

---

## 1. Summary
A client uploads **many documents at once**; the system processes them through a **smart, fair, scalable priority queue** shared across all clients, returns a **separate report per document**, and **notifies** the client the moment each report is ready. Urgent documents jump ahead; no client is starved. The **7 quality points** ride on the queue's fairness and scalability — and on explaining it in the report.

## 2. Goals & Non-Goals
**Goals:** (G-B1) parallelized multi-document processing; (G-B2) a priority queue that is **fair (no starvation), scalable, and urgent-aware**; (G-B3) per-document reports + live notifications; (G-B4) a stress test proving fairness/scalability.
**Non-Goals:** the forum (Epic C, though it reuses this infra); changing analysis logic (calls the Epic-A **analysis provider**); real GPU (local uses MockLLM).

## 3. Grade mapping
3 points = the feature works; **7 points = queue quality** (fairness + scalability + the report justification). This is the single richest quality bucket — invest here.

## 4. Current state (verified)
- **No queue, broker, or worker code exists** (no Celery/Arq/RQ).
- `ws_manager` (WebSocket) **exists** in the admin module — extend it for per-user "report ready" notifications.
- Redis is already in compose (broker-ready).

## 5. Functional requirements
| ID | Requirement | Tag |
|---|---|---|
| FR-B1 | `POST /upload` accepts **N documents in one request**; each becomes an independent queued job. | [NEW] |
| FR-B2 | Each job carries an **`urgent`** flag set by the client at upload. | [NEW] |
| FR-B3 | Each document yields a **separate report** in the client's personal area. | [NEW] |
| FR-B4 | The client receives a **push notification** (WebSocket) the moment each report is ready — no polling/refresh. | [NEW] |
| FR-B5 | A **single priority queue spans all clients**; urgent first; otherwise shortest-job-first by document length; with aging. | [NEW] |
| FR-B6 | **Fair-share across clients:** one client's large batch cannot starve another client's single document. | [NEW] |
| FR-B7 | Each worker processes a job by invoking the **Epic-A analysis provider** (`run_analysis`); default MockLLM/HybridDetector, the agent is an optional provider (wired by P3). | [AGENT-SEAM] |
| FR-B8 | The worker pool **scales** (more workers / replicas) and bounds concurrent model calls via a semaphore. | [NEW] |
| FR-B9 | The multi-document UI is **gated by the `queue` capability** (NFR-X9) — present only when the feature is on; otherwise the unchanged single-doc flow. | [NEW] |

## 6. Non-functional requirements
Inherits **NFR-X1…X9**. Epic-specific:
- **NFR-B1 No starvation:** every job's wait time is bounded regardless of other clients' load (verified under stress).
- **NFR-B2 Scalability:** throughput rises with added workers; the system handles ≥50 concurrent docs across many clients without collapse.
- **NFR-B3 Fairness:** per-client progress is roughly proportional (no monopolization).
- **NFR-B4 Durability:** queued jobs survive a worker restart (Redis-backed; idempotent processing).

## 7. Technical design

### 7.1 Broker & workers
Use a **proven library, not a hand-rolled loop** (staff: "don't reinvent the wheel"). **Recommended: Arq** — async-native (no event-loop friction with FastAPI/asyncpg), Redis-backed (Redis already present), simple worker scaling. *Alternative: Celery* (mature, built-in priority) if a non-async worker is acceptable. **Decision pending; default Arq.**

### 7.2 Job model (new `analysis_jobs` table + Redis index)
`job_id, client_id, document_id, doc_length, urgent (bool), submitted_at, status (queued|processing|done|failed), report_id?`. Redis holds the scheduling index; Postgres is the source of truth for status/results.

### 7.3 Scheduling algorithm (the 7 quality points)
A **two-level scheduler** combining three textbook techniques:
1. **Fair-share client selection (outer):** a dispatcher picks the next *client* to service by **round-robin / weighted-fair-queueing** over clients with pending jobs. This is what guarantees Client A (1 doc) is not stuck behind Client B (100 docs) — **the explicit anti-starvation requirement**.
2. **Intra-client priority (inner):** within the chosen client, pick **urgent first**, then **shortest document first (SJF by length)** — staff's hint that length predicts processing time.
3. **Aging (global safety net):** a job's effective priority increases with wait time, so even long or repeatedly-deferred documents are eventually scheduled — the standard fix for SJF starvation.

> Equivalent single-score formulation (if simpler to implement): `score = urgent_tier · W_u + wait_time · W_age − doc_length · W_len`, with **per-client round-robin applied before score** so fairness dominates raw score. Either form is acceptable; the report must state which and why.

### 7.4 Concurrency bound
A **semaphore** caps concurrent model calls (local: MockLLM concurrency; cloud: **vLLM on the Azure T4 VM**, bounded by `VLLM_MAX_CONCURRENT`). Workers scale with backend replicas (Epic A2).

### 7.5 Notifications
Extend `ws_manager` to **per-user channels**; on job `done`, push `{event:"report_ready", document_id, report_id}`.

## 8. Local-first plan
Entire epic is built and verified locally: Redis broker + Arq workers in compose; the worker on the **default provider (MockLLM)**; the stress test uses a **mock LLM with artificial per-call delay** (staff hint) so fairness/scalability are measured **without any GPU or cloud**.

## 9. Acceptance criteria (Definition of Done — the 7 quality points)
- **AC-B1 Priority:** urgent docs are processed before non-urgent; among non-urgent, shorter docs first.
- **AC-B2 Fairness / no starvation:** in a scenario where Client B submits 100 docs and Client A submits 1, Client A's document completes promptly (bounded wait), not after all of B's.
- **AC-B3 Scalability:** doubling workers measurably increases throughput; the system completes a ≥50-doc multi-client batch without failure.
- **AC-B4 Per-doc reports + notifications:** each document gets its own report and a real-time "ready" notification.
- **AC-B5 Report write-up:** the final report explains the algorithm and **justifies** fairness + scalability, citing the established approach (WFQ/SJF/aging) — required by the brief.

## 10. Test plan
- **Stress (mandatory):** ≥50 documents across many clients submitted at once, mock LLM with artificial delay; assert (a) no starvation (per-client max-wait bound), (b) urgent-first ordering, (c) throughput scales with workers, (d) all jobs complete.
- Unit: priority-score / fair-share selection; aging promotion. Integration: multi-upload → N jobs → N reports → N notifications.

## 11. Dependencies
**Upstream:** Epic A2 (stateless scalable backend), A4 (the **analysis-provider seam**), B uses Redis from A. **Downstream:** Epic C reuses the worker/semaphore/WebSocket infra.

## 12. Risks & mitigations
- Hand-rolled queue bugs → use Arq/Celery. - SJF starves long docs → aging. - Fairness hard to prove → make it a first-class stress-test assertion. - GPU contention (cloud) → semaphore + the **Azure T4 VM's `VLLM_MAX_CONCURRENT` bound** (see Epic C / R5).

## 13. Tasks
- **T-B1.1** `[NEW]` `POST /upload` accepts N docs → N jobs (+`urgent`). *(P0)*
- **T-B1.2** `[NEW]` Per-document report rows + status in personal area. *(P0)*
- **T-B1.3** `[NEW]` Extend `ws_manager` to per-user "report ready" notifications. *(P1)*
- **T-B2.1** `[NEW]` Adopt Arq (or Celery); wire Redis broker + worker entrypoint. *(P0)*
- **T-B2.2** `[NEW]` Implement urgent-tier + SJF-by-length + aging. *(P0)*
- **T-B2.3** `[NEW]` Implement per-client fair-share (round-robin/WFQ). *(P0 — the anti-starvation core)*
- **T-B2.4** `[NEW]` Worker pool scaling + concurrency semaphore. *(P1)*
- **T-B2.5** `[AGENT-SEAM]` Worker invokes the **analysis provider** (`run_analysis`, the Epic-A4 seam); the agent provider is wired by P3. *(P0)*
- **T-B2.6** `[NEW]` Report section: algorithm + fairness/scalability justification. *(P1 — earns quality points)*
- **T-B3.1** `[NEW]` Stress test: ≥50 docs, many clients, fairness + scalability assertions. *(P0)*
- **T-B3.2** `[NEW]` Mock LLM with artificial delay for the queue test. *(P0)*
- **T-B4.1** `[NEW]` **Frontend (flag-gated, NFR-X9):** multi-file upload variant behind the `queue` capability — `<input multiple>` + per-file **urgent** toggle; the single-doc `PaperUpload` flow stays as the flag-off default. *(P0)*
- **T-B4.2** `[NEW]` **Frontend:** queue/jobs status view (queued → processing → done per doc); per-doc reports surface in the existing history / personal area. *(P1)*
- **T-B4.3** `[NEW]` **Frontend:** WebSocket client to receive `report_ready` and live-update the UI (no polling; pairs with T-B1.3). *(P1)*

## 14. Open questions
Queue-quality bar — **resolved**: criteria specified in §9 (per brief). Arq vs Celery — internal decision (default Arq).
