# SE4ML PRD — C · Parallelization II: Online Forum + LLM Moderation

**Epic C** · **Points: 10** (5 feature + **5 quality**) · **Priority: P1**
**Status:** Draft v1 · 2026-06-22 · **rev. 2026-06-26** (moderation via the provider seam; agent = optional P3; cloud model = Azure T4 VM; media → Azure Blob) · **Shared context:** `SE4ML_PRD_0_Overview.md`

---

## 1. Summary
A real-time social forum (posts, comments, likes, direct messages, live notifications) where **every message is scanned by the moderation provider before it is posted** and harmful content is blocked, hardened against spam and overload — built with **parallel programming**, reusing Epic B's concurrency infrastructure. The **5 quality points** ride on the harmful-content detection and anti-spam.

## 2. Goals & Non-Goals
**Goals:** (G-C1) full forum feature set; (G-C2) pre-publish moderation; (G-C3) anti-spam/overload protection; (G-C4) real-time UX (no refresh).
**Non-Goals:** the document queue (Epic B); generating content; a separate moderation model unless Q2 requires it.

## 3. Grade mapping
5 points = forum features work; **5 points = quality of harmful-content detection + anti-spamming**. Staff explicitly tie moderation to **parallel programming** shared with the document queue.

## 4. Current state (verified)
- **No forum code exists** (no posts/comments/messages/moderation).
- `ws_manager` (WebSocket) **exists** — reuse for real-time messaging + notifications.
- Redis rate-limiter is built in Epic A (T-A3.3) — reuse for anti-spam.

## 5. Functional requirements
| ID | Requirement | Tag |
|---|---|---|
| FR-C1 | **Posts** (title, body, image/video) visible to all clients. | [NEW] |
| FR-C2 | **Comments** (body, image/video) on posts, visible to all. | [NEW] |
| FR-C3 | **Like/dislike** posts & comments with counts; a client sees their own content's like/dislike totals in their personal area. | [NEW] |
| FR-C4 | **Direct messaging** (body, image/video) visible only to sender/receiver; **real-time (no refresh)**; persisted + retrievable history. | [NEW] |
| FR-C5 | **Live notifications** in the webapp for new DMs and for likes/dislikes on one's posts/comments. | [NEW] |
| FR-C6 | **Cold seeding:** a few fake clients + seed posts/comments exist on first boot. | [NEW] |
| FR-C7 | **Pre-publish moderation:** every post/comment/message is scanned by the **moderation provider** (default lexicon + MockLLM; the agent is an optional provider wired by P3) before publish; harmful content is **blocked**. | [AGENT-SEAM] |
| FR-C8 | **Anti-spam:** per-user message rate limits; burst-flood rejection (e.g., 1000 msgs); **media size cap** (≤50 MB) to prevent DB/storage overload. | [NEW] |
| FR-C9 | The forum UI (nav + pages) is **gated by the `forum` capability** (NFR-X9) — absent in the P1/client product, present when enabled. | [NEW] |

## 6. Non-functional requirements
Inherits **NFR-X1…X9**. Epic-specific:
- **NFR-C1 Real-time:** message delivery + notifications without page refresh (WebSocket).
- **NFR-C2 Moderation throughput:** moderation runs **concurrently** (async + worker/semaphore shared with Epic B) so the forum stays responsive under load.
- **NFR-C3 Abuse resistance:** the server cannot be crashed by message floods or huge uploads.

## 7. Technical design
- **Data model (new):** `forum_posts`, `forum_comments`, `reactions` (post/comment, like/dislike, user), `direct_messages` (sender, receiver, body, media_url, created_at), `notifications`.
- **Real-time:** extend `ws_manager` to per-user channels for DMs + notifications; messages persist to Postgres and stream over WebSocket.
- **Moderation path (fast, single-shot — not the full agent loop):** a **single moderation-provider call** on the message text before persist/publish — default **lexicon + MockLLM `classify`**; in cloud, **vLLM on the Azure T4 VM**. On "harmful," reject with a clear reason. Runs on the **shared concurrency infra** (async + semaphore) so it doesn't block the document queue. **The audit agent as moderation provider is wired by P3.** Local: MockLLM verdicts (deterministic).
- **Anti-spam:** reuse the **Redis rate-limiter** (T-A3.3) for per-user message caps + burst detection; enforce media size caps at upload; store media in **Azure Blob**.

> **Pending Q2:** whether moderation must use the full Qwen-3B or may use a lighter/faster classifier. Default design uses a fast single-shot check to protect latency and GPU cost; swap to full Qwen if staff require it.

## 8. Local-first plan
Built and verified on `docker-compose`: forum CRUD + WebSocket against local Postgres/Redis; moderation on **MockLLM** (a fixture "harmful" string is blocked deterministically); anti-spam tested against the local Redis limiter; media to **Azurite**. No GPU/cloud.

## 9. Acceptance criteria (Definition of Done)
- AC-C1: posts/comments/likes/DM all function; DMs are private to the two parties.
- AC-C2: a new DM appears for the recipient **without a refresh**; chat history reloads on return.
- AC-C3: a message containing flagged content is **blocked before publish** with a clear reason; a benign message passes.
- AC-C4: a burst flood is rate-limited (429) and an oversized upload is rejected — server stays healthy.
- AC-C5: moderation runs concurrently and does not stall the document queue under combined load.
- AC-C6: the forum is non-empty on first boot (cold seed).

## 10. Test plan
Unit: reaction counting, DM visibility/RBAC, rate-limit logic, size caps. Integration: post→moderate→publish (and blocked path); DM real-time delivery. Concurrency: simultaneous document-queue load + forum moderation share the semaphore without deadlock/starvation. Abuse: flood + oversized-upload rejection.

## 11. Dependencies
**Upstream:** Epic A3.3 (rate limiter), Epic A4 (the **moderation-provider seam**), Epic B (shared worker/semaphore/WebSocket infra). **Downstream:** none.

## 12. Risks & mitigations
- **R5 moderation latency / GPU contention** → fast single-shot check on shared semaphore; the **Azure T4 VM's concurrency bound** in cloud; resolve Q2. - Media overload → size caps + Azure Blob offload. - WebSocket scale across replicas → Redis pub/sub backing for `ws_manager`.

## 13. Tasks
- **T-C1.1** `[NEW]` Posts (title/body/media). *(P1)*
- **T-C1.2** `[NEW]` Comments (body/media). *(P1)*
- **T-C1.3** `[NEW]` Like/dislike + counts + personal-area stats. *(P1)*
- **T-C1.4** `[NEW]` Direct messaging, real-time, persisted history. *(P1)*
- **T-C1.5** `[NEW]` Live notifications (DMs + reactions) via `ws_manager`. *(P1)*
- **T-C1.6** `[NEW]` Cold seeding (fake clients + posts/comments) in `seed.sql`. *(P2)*
- **T-C2.1** `[AGENT-SEAM]` Pre-publish moderation via the **moderation provider** (fast classify; lexicon + MockLLM default). *(P0 — quality)*
- **T-C2.2** `[NEW]` Concurrent moderation on shared async/semaphore infra. *(P1 — quality)*
- **T-C2.3** `[NEW]` Anti-spam: per-user limits, burst rejection, media size cap. *(P0 — quality)*
- **T-C2.4** `[NEW]` Report section: moderation + anti-spam design. *(P2 — quality)*
- **T-C3.1** `[NEW]` **Frontend (flag-gated, NFR-X9):** the entire forum section (nav entry + pages) is gated by the `forum` capability — present only when enabled; absent in the P1/client product. *(P1)*

## 14. Open questions
**Q2 (staff):** same Qwen-3B vs lighter classifier for per-message moderation — affects the design in §7.
