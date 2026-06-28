# T-C1.3 — Like/dislike + counts + personal-area stats

| Field | Value |
|---|---|
| Epic / Story | C · C-S2 (Reactions) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 2 |

**Depends on:** T-C1.1, T-C1.2 · **Blocks:** T-C1.5
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/forum/reactions` + new `reactions` table (post/comment, like/dislike, user)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_C_Forum-Moderation.md` §5 (FR-C3), §7 (`reactions`), §9 (AC-C1)

### Build
**Like/dislike** on posts & comments with counts; a client sees their **own content's** like/dislike totals in their personal area. One reaction per (user, target); toggling updates counts.

### Definition of Done (acceptance test)
- **AC-C1 (reactions):** counts are correct; personal-area stats reflect totals for the user's own posts/comments.
- Tests: unit (reaction counting, one-per-user); integration (personal-area stats).

### Out of scope
Notifications on reactions (T-C1.5 — depends on this).
