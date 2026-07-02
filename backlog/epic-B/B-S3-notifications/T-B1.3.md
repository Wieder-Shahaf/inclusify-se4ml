# T-B1.3 — Extend ws_manager to per-user "report ready" channels

| Field | Value |
|---|---|
| Epic / Story | B · B-S3 (Per-user WS notifications) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 0 |

**Depends on:** — · **Blocks:** T-C1.4, T-C1.5
**Consumes contracts:** — · **Freezes contract:** CONTRACT-WS (per-user channel protocol)

### Owns (may edit — exclusive)
- `backend/app/modules/admin/router.py` → the existing `class AdminWSManager` (`/ws`) — today a **flat broadcast list** (`connect`/`disconnect`/`broadcast`), no per-user routing

### Reads (context to load — and nothing else)
- `SE4ML_PRD_0_Overview.md` §2 (ws_manager already exists)
- `SE4ML_PRD_B_Document-Queue.md` §5 (FR-B4), §7.5 (notifications)

### Build
Extend the **existing** `ws_manager` from a broadcast channel to **per-user channels**.
On job `done`, push `{event:"report_ready", document_id, report_id}`. **This task owns
the WS contract** — Epic C (DMs, like/dislike notifications) builds on the exact same
per-user channel protocol, so define the envelope (`{event, ...}`) and the
per-user routing precisely and write it down. For multi-replica correctness, back the
manager with **Redis pub/sub** (NFR-X5 statelessness; see Epic C R5).

### Definition of Done (acceptance test)
- **AC-B4 (notify half):** a client receives a real-time `report_ready` for *their* document with no polling/refresh; other users do not receive it.
- Tests: unit (envelope + routing); integration (job done → push to owner only).

### Out of scope
The worker that emits `done` (T-B2.5), forum DM/notification payloads (Epic C — they reuse this contract).

## Status — ✅ done (2026-07-02)
Merged in PR #6. `ws_manager` extended to per-user channels; CONTRACT-WS frozen.
