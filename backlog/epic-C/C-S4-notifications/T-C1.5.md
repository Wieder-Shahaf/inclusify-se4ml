# T-C1.5 — Live notifications (DMs + reactions) via ws_manager

| Field | Value |
|---|---|
| Epic / Story | C · C-S4 (Live notifications) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 2 |

**Depends on:** T-B1.3 (WS), T-C1.3 (reactions), T-C1.4 (DM) · **Blocks:** —
**Consumes contracts:** CONTRACT-WS · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/forum/notifications` + new `notifications` table

### Reads (context to load — and nothing else)
- `SE4ML_PRD_C_Forum-Moderation.md` §5 (FR-C5), §7 (`notifications`), §9 (AC-C2)

### Build
**Live in-webapp notifications** for new DMs and for likes/dislikes on one's own posts/comments, pushed over the per-user WS channels (CONTRACT-WS). Persist to a `notifications` table for retrieval.

### Definition of Done (acceptance test)
- **AC-C2 (notifications):** the recipient sees new-DM and reaction notifications in real time (no refresh).
- Tests: integration (reaction/DM event → notification pushed to the right user only).

### Out of scope
The WS protocol (T-B1.3), DM transport (T-C1.4), reaction logic (T-C1.3).
