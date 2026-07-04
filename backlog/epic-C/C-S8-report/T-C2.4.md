# T-C2.4 — Report section: moderation + anti-spam design

| Field | Value |
|---|---|
| Epic / Story | C · C-S8 (Report) |
| Tags | [NEW] |
| Priority | P2 |
| Point-bearing | **yes** (quality writeup) |
| Wave | 3 |

**Depends on:** T-C2.1 (moderation), T-C2.3 (anti-spam) · **Blocks:** T-E3 (final report)
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `report/` → the moderation + anti-spam section

### Reads (context to load — and nothing else)
- `SE4ML_PRD_C_Forum-Moderation.md` §13 (T-C2.4), §7 (design), §9

### Build
Report section describing the **moderation design** (fast pre-publish check, shared concurrency infra with the document queue) and the **anti-spam** approach (rate limits, burst rejection, media caps). Tie moderation explicitly to the shared parallel-programming infrastructure (staff's framing). Part of the 5 quality points.

### Definition of Done (acceptance test)
- The section documents both moderation and anti-spam design; feeds the final report (T-E3).

### Out of scope
Implementation (T-C2.1/T-C2.2/T-C2.3).

## Status — ✅ done (2026-07-04) — this PR
`report/epic-C-moderation-antispam.md`: the moderation ladder + explicit
shared-concurrency tie to Epic B (staff framing), the three anti-spam
layers with fail-open/hard-fail rationale, defense-in-depth write-path
diagram, and AC-C3/C4/C5 evidence. Feeds T-E3.
