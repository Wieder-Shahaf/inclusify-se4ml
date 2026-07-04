# T-C2.3 — Anti-spam: per-user limits, burst rejection, media size cap

| Field | Value |
|---|---|
| Epic / Story | C · C-S7 (Anti-spam) |
| Tags | [NEW] |
| Priority | P0 |
| Point-bearing | **yes** (quality — anti-spam) |
| Wave | 3 |

**Depends on:** T-A3.3 (Redis rate limiter) · **Blocks:** T-C2.4
**Consumes contracts:** CONTRACT-RL · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/forum/antispam`

### Reads (context to load — and nothing else)
- `SE4ML_PRD_C_Forum-Moderation.md` §5 (FR-C8), §7 (anti-spam), §9 (AC-C4)
- `SE4ML_PRD_0_Overview.md` §5 (NFR-X3)

### Build
**Per-user message rate limits** + **burst-flood rejection** (e.g., 1000 msgs) reusing the Redis rate limiter (CONTRACT-RL); **media size cap (≤50 MB)** enforced at upload to prevent DB/storage overload. The server must stay healthy under flood/oversized input (NFR-C3).

### Definition of Done (acceptance test)
- **AC-C4:** a burst flood is rate-limited (429) and an oversized upload is rejected — the server stays healthy.
- Tests: abuse tests (flood → 429; oversized upload → rejected; server alive).

### Out of scope
The limiter primitive (T-A3.3), moderation (T-C2.1).

## Status — ✅ done (2026-07-04) — PRs #32 + #36 (quality)
Three layers on CONTRACT-RL, cheapest first: 50MB media cap (413, local,
deliberately NOT fail-open), per-scope per-user cap (10/min), cross-scope
burst guard (20/10s). #36 fixed a live-stack bug the mocked tests masked:
the limiter was handed the TokenDenylist wrapper instead of its .client and
silently failed open — caught by a docker smoke (13×201), proven fixed
live (10×201 then 429 + Retry-After: 60; oversize → 413).
