# T-B2.5 — Worker invokes run_audit (Epic A4 agent)

| Field | Value |
|---|---|
| Epic / Story | B · B-S4 (Broker + worker pool) |
| Tags | [AGENT] |
| Priority | P0 |
| Point-bearing | no |
| Wave | 2 |

**Depends on:** T-B2.1 (worker), T-A4.1 (agent sidecar) · **Blocks:** T-B3.1
**Consumes contracts:** CONTRACT-AGENT (`run_audit`/`classify_span` provider swap), CONTRACT-JOBS · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/modules/queue/tasks.py` (the job body)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_B_Document-Queue.md` §5 (FR-B7)
- `SE4ML_PRD_A_Core-Webapp.md` §7 (agent integration, provider swap)

### Build
Each worker processes a job by invoking the **audit agent** via `run_audit` over the
frozen CONTRACT-AGENT interface (provider swap: MockLLM local → vLLM on the Azure T4 GPU
VM cloud, no code change). Map agent output to the job's report and persist; flip status to `done` and
emit the `report_ready` event (via the WS contract / T-B1.3). Acquire the semaphore
(CONTRACT-SEM) around the model call.

### Definition of Done (acceptance test)
- A processed job produces a persisted report from the agent and triggers exactly one `report_ready`.
- Tests: integration with MockLLM (deterministic) — job → run_audit → report → notify.

### Out of scope
Defining the agent interface (T-A4.1), the semaphore (T-B2.4), the WS protocol (T-B1.3).

## Status — ✅ done (2026-07-02)
Merged in PR #11. Worker runs analysis via the provider seam, persists the report, and
notifies over WS.
