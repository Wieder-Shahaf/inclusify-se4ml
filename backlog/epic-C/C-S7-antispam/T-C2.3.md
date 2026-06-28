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
