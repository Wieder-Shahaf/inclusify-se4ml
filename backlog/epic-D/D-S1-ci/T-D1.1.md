# T-D1.1 — Extend GH Actions to run tests on EVERY commit (banks 5)

| Field | Value |
|---|---|
| Epic / Story | D · D-S1 (CI on every commit) |
| Tags | [NEW] |
| Priority | P0 |
| Point-bearing | no (banks the partial 5 pts) |
| Wave | 0 (run from day 1) |

**Depends on:** — · **Blocks:** T-D2.3
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `.github/workflows/ci.yml`

### Reads (context to load — and nothing else)
- `SE4ML_PRD_D_Deployment-CICD.md` §5 (FR-D1), §7 (CI), §3 (banks 5)

### Build
Extend GitHub Actions to run the **full test suite (lint + unit/integration/e2e) on every commit** to the deploy branch; failing tests block. Environment-agnostic — uses `hash`/mock providers, **no keys/GPU**. Runs from **day 1** to bank the partial **5 points** early, independent of the deploy half.

### Definition of Done (acceptance test)
- **AC-D1 (CI half):** a commit with a failing test is blocked; a green commit passes.
- Tests: a pipeline dry-run on a branch (red blocks, green passes).

### Out of scope
Adding B/C stress tests to the gate (T-D1.2), deploy (T-D2.x).

## Status — ✅ done (2026-07-04) — PR #39 (verify-only)
ci.yml already runs the full suite (backend ruff+pytest, frontend
eslint+tsc+jest, repo sanity) on every PR and every push to main. No gap.
