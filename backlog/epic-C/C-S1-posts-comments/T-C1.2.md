# T-C1.2 — Comments (body/media)

| Field | Value |
|---|---|
| Epic / Story | C · C-S1 (Posts & comments) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 2 |

**Depends on:** T-C1.1 (posts exist) · **Blocks:** T-C1.3, T-C1.6
**Consumes contracts:** CONTRACT-BLOB · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/forum/comments` + new `forum_comments` table

### Reads (context to load — and nothing else)
- `SE4ML_PRD_C_Forum-Moderation.md` §5 (FR-C2), §7 (`forum_comments`), §9 (AC-C1)

### Build
**Comments** (body, image/video) on posts, visible to all. Persist to a new `forum_comments` table linked to `forum_posts`.

### Definition of Done (acceptance test)
- **AC-C1 (comments):** comments function on posts and are visible to all.
- Tests: integration (comment on post → visible).

### Out of scope
Posts (T-C1.1), reactions (T-C1.3).

## Status — ✅ done (2026-07-04) — PR #35
Comments (body/optional media) on posts; 404 on missing post; same seam
order as posts; rendered in the post-detail UI. Verified via headless-browser
E2E on the docker stack.
