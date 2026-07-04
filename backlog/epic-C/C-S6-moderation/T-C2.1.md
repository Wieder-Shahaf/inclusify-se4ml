# T-C2.1 — Pre-publish moderation (fast classify; MockLLM local)

| Field | Value |
|---|---|
| Epic / Story | C · C-S6 (Pre-publish moderation) |
| Tags | [AGENT] |
| Priority | P0 |
| Point-bearing | **yes** (quality — 5-pt moderation bucket) |
| Wave | 3 |

**Depends on:** T-A4.1 (agent), T-B2.4 (semaphore) · **Blocks:** T-C2.2, T-C2.4
**Consumes contracts:** CONTRACT-AGENT, CONTRACT-SEM · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/forum/moderation`

### Reads (context to load — and nothing else)
- `SE4ML_PRD_C_Forum-Moderation.md` §5 (FR-C7), §7 (moderation path — fast, **not** the full agent loop), §9 (AC-C3), §14 (Q2)

### Build
**Every post/comment/message is scanned by the local LLM before publish**; harmful content is **blocked** (not published) with a clear reason. Use a **fast single-shot check** (`lexicon_lookup` + a single `classify_span`) via CONTRACT-AGENT, acquired on the shared semaphore (CONTRACT-SEM). Local: **MockLLM** deterministic verdicts (a fixture "harmful" string is blocked). ⚠️ **Q2 pending:** full Qwen-3B vs lighter classifier — default to the fast check; swap if staff require.

### Definition of Done (acceptance test)
- **AC-C3:** a message containing flagged content is **blocked before publish** with a clear reason; a benign message passes.
- Tests: integration (harmful fixture blocked; benign passes) — deterministic on MockLLM.

### Out of scope
Concurrency tuning (T-C2.2), anti-spam (T-C2.3), the agent interface (T-A4.1).

## Status — ✅ done (2026-07-04) — PR #33 (quality)
Two-rung fast ladder before every publish: HE/EN lexicon (zero model cost,
includes the deterministic [HARMFUL-FIXTURE] marker) → one provider
`classify` call. Blocked ⇒ 422 with a clear reason that never echoes the
slur. Under LLM_PROVIDER=vllm moderation is lexicon-only (Q2 pending; the
P3 agent slots behind the same classify seam). AC-C3 verified in UI E2E:
harmful post blocked with visible reason toast; benign posts pass.
