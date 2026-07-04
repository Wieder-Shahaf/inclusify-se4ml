# T-A4.4 — Feature flag for HybridDetector fallback (instant)

| Field | Value |
|---|---|
| Epic / Story | A · A-S5 (Agent sidecar + cited analysis) |
| Tags | [BASELINE] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 1 |

**Depends on:** T-A4.1 (sidecar) · **Blocks:** —
**Consumes contracts:** CONTRACT-AGENT · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/analysis/router.py` (+ `llm_client.py`) — the HybridDetector fallback flag

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §5 (FR-A8), §6 (NFR-A3), §9 (AC-A5)

### Build
Keep the existing `HybridDetector` path available **behind a feature flag** for **instant fallback** if the agent sidecar fails. The baseline analyze path must remain reachable without code changes.

### Definition of Done (acceptance test)
- **AC-A5:** with the agent sidecar down, `/analyze` still returns results via `HybridDetector` (graceful fallback), toggleable via the flag.
- Tests: integration toggling the flag and killing the sidecar.

### Out of scope
The sidecar itself (T-A4.1), citation persistence/UI (T-A4.2/T-A4.3).

## Status — ✅ done (2026-07-04) — PR #28
HybridDetector confirmed as default provider (`LLM_PROVIDER=vllm`). New:
when a configured provider raises, `/analyze` falls back to HybridDetector
instantly, gated by `ANALYSIS_FALLBACK_TO_HYBRID` (default on); flag off →
clean 503, never a crash. Integration-tested both ways.
