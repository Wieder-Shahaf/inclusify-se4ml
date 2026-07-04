# T-D1.2 — Add B/C tests (incl. stress test) to the required gate

| Field | Value |
|---|---|
| Epic / Story | D · D-S1 (CI on every commit) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 4 |

**Depends on:** T-B3.1 (stress test exists) · **Blocks:** —
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `.github/workflows/ci.yml` (gate config — coordinate with T-D1.1's base CI)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_D_Deployment-CICD.md` §5 (FR-D2), §7

### Build
Add the queue/forum/moderation tests — **including the ≥50-doc stress test** (mock LLM, no GPU) — to the **required CI gate** so they block on failure like the rest of the suite.

### Definition of Done (acceptance test)
- **AC-D1:** the B/C tests + stress test run in CI and block the pipeline on failure.
- Tests: CI dry-run with an intentionally failing stress assertion blocks.

### Out of scope
Authoring the stress test (T-B3.1), base CI (T-D1.1).

## Status — ✅ done (2026-07-04) — PR #39
queue-stress is a required CI job: real compose stack (backend/worker/
postgres/redis/azurite/nginx, mock LLM + 200ms delay), health-gated, the
T-B3.1 harness's own fairness+scalability assertions decide pass/fail.
Proven green in CI (~4m40s). Review fixed two would-be-DOA bugs (wrong deps,
python vs python3) before first run.
