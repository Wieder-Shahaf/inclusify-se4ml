# T-C1.6 — Cold seeding (fake clients + posts/comments)

| Field | Value |
|---|---|
| Epic / Story | C · C-S5 (Cold seeding) |
| Tags | [NEW] |
| Priority | P2 |
| Point-bearing | no |
| Wave | 2 |

**Depends on:** T-C1.1, T-C1.2 (post/comment schema exists) · **Blocks:** —
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `db/seed.sql` (forum seed rows)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_C_Forum-Moderation.md` §5 (FR-C6), §9 (AC-C6)
- `SE4ML_PRD_0_Overview.md` §5 (NFR-X7 self-initializing seed)

### Build
A few **fake clients + seed posts/comments** exist on first boot, via `seed.sql` run by the self-initializing `docker compose up` (NFR-X7). The forum is never empty on a fresh start.

### Definition of Done (acceptance test)
- **AC-C6:** the forum is non-empty on first boot (cold seed present).
- Tests: fresh-boot integration asserts seeded content exists.

### Out of scope
Post/comment features (T-C1.1/T-C1.2).
