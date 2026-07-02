# T-B3.2 — Mock LLM with artificial per-call delay

| Field | Value |
|---|---|
| Epic / Story | B · B-S7 (Stress harness) |
| Tags | [NEW] |
| Priority | P0 |
| Point-bearing | no (enables the proof) |
| Wave | 1 |

**Depends on:** T-A4.1 (agent provider-swap interface) · **Blocks:** T-B3.1
**Consumes contracts:** CONTRACT-AGENT · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/analysis/llm_client.py` (a MockLLM artificial-delay mode) / the agent-sidecar mock — behind the `LLM_PROVIDER` swap

### Reads (context to load — and nothing else)
- `SE4ML_PRD_B_Document-Queue.md` §8 (local-first), §10 (staff hint: "mock LLM with artificial delay")
- `SE4ML_PRD_A_Core-Webapp.md` §7 (provider swap)

### Build
Provide a MockLLM mode with a **configurable artificial per-call delay** so the queue's
fairness and scalability can be measured **without any GPU or cloud** (staff's own
hint). Plug it via the frozen CONTRACT-AGENT provider swap (`LLM_PROVIDER=mock`) so no
production code path changes. Delay should be tunable per-call (e.g., proportional to
`doc_length`) to make SJF effects observable.

### Definition of Done (acceptance test)
- With the mock active, `run_audit`/`classify_span` returns deterministic results after the configured delay; the stress test (T-B3.1) consumes it with no GPU/keys.
- Tests: unit (delay honored; deterministic output).

### Out of scope
The agent sidecar itself (T-A4.1), the stress assertions (T-B3.1).

## Status — ✅ done (2026-07-02)
Delivered via PR #4's provider seam (`MOCK_LLM_DELAY_MS`), not a separate PR; exercised
by the stress harness in PRs #14/#17.
