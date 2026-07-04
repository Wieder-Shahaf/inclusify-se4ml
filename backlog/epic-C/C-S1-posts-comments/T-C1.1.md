# T-C1.1 — Posts (title/body/media)

| Field | Value |
|---|---|
| Epic / Story | C · C-S1 (Posts & comments) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 2 |

**Depends on:** T-A1.4 (Blob media adapter) · **Blocks:** T-C1.2, T-C1.3, T-C1.6
**Consumes contracts:** CONTRACT-BLOB · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/forum/posts` + new `forum_posts` table
- `frontend/.../forum` (post UI — shell shared with comments T-C1.2)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_C_Forum-Moderation.md` §5 (FR-C1), §7 (data model: `forum_posts`), §9 (AC-C1)

### Build
**Posts** with title, body, image/video, visible to all clients. Media stored via the Azure Blob adapter (CONTRACT-BLOB). Persist to a new `forum_posts` table.

### Definition of Done (acceptance test)
- **AC-C1 (posts):** posts function and are visible to all clients; media round-trips through Azure Blob (Azurite locally).
- Tests: integration (create post + media → visible to others).

### Out of scope
Comments (T-C1.2), reactions (T-C1.3), moderation (T-C2.1 gates publish later).

## Status — ✅ done (2026-07-04) — PR #35 (foundation #31)
Posts with title/body/optional image-or-video media (blob round-trip verified
live against Azurite), author display + comment counts, feed + detail UI.
Write path runs the shared antispam + moderation seams before persisting.
