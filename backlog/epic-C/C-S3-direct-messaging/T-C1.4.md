# T-C1.4 — Direct messaging — real-time, persisted history

| Field | Value |
|---|---|
| Epic / Story | C · C-S3 (Direct messaging) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 2 |

**Depends on:** T-B1.3 (per-user WS channels), T-A1.4 (Blob media) · **Blocks:** T-C1.5
**Consumes contracts:** CONTRACT-WS, CONTRACT-BLOB · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/forum/dm` + new `direct_messages` table (sender, receiver, body, media_url, created_at)
- the DM event payloads over the per-user WS channel

### Reads (context to load — and nothing else)
- `SE4ML_PRD_C_Forum-Moderation.md` §5 (FR-C4), §7 (real-time), §9 (AC-C2)

### Build
**Direct messaging** (body, image/video) visible only to sender/receiver; **real-time delivery (no refresh)** over the per-user WS channels (CONTRACT-WS); **persisted + retrievable history**. Do not modify `ws_manager` itself — consume the frozen protocol from T-B1.3.

### Definition of Done (acceptance test)
- **AC-C2 (DM):** a new DM appears for the recipient without a refresh; chat history reloads on return; DMs are private to the two parties (RBAC).
- Tests: integration (real-time delivery; visibility/RBAC; history reload).

### Out of scope
Extending `ws_manager` (T-B1.3 owns it), notifications (T-C1.5).

## Status — ✅ done (2026-07-04) — PR #34
1:1 DMs with optional media, structurally caller-scoped queries (RBAC),
persisted history + conversation list, real-time delivery over the frozen
per-user WS channel (best-effort — a WS failure never fails the durable
send). AC-C2 verified in a two-browser-context headless E2E: recipient saw
the message without refresh; history survived reload.
