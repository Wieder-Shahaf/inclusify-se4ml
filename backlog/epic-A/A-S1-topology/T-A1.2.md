# T-A1.2 — Make backend stateless; verify --scale backend=3 behind the edge

| Field | Value |
|---|---|
| Epic / Story | A · A-S1 (Topology & scaling) |
| Tags | [GAP] |
| Priority | P0 |
| Point-bearing | no |
| Wave | 0 |

**Depends on:** T-A1.1 (edge exists) · **Blocks:** T-B2.4, T-D2.2
**Consumes contracts:** CONTRACT-TOPO · **Freezes contract:** — (shares TOPO with T-A1.1)

### Owns (may edit — exclusive)
- `backend/app/core/config.py`, `backend/app/main.py` (session/state handling)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §5 (FR-A2), §7
- `SE4ML_PRD_0_Overview.md` §5 (NFR-X5 statelessness)

### Build
Ensure the backend holds **no per-request state in memory** (NFR-X5) so N replicas behind the edge are interchangeable; move any in-memory state to Redis/Postgres. Verify `--scale backend=3` load-balances correctly through the nginx edge.

### Definition of Done (acceptance test)
- **AC-A1 (scaling half):** three replicas serve correctly behind the single edge; a request handled by any replica behaves identically.
- Tests: integration hitting the edge across replicas; assert no sticky-session dependence.

### Out of scope
The nginx config (T-A1.1), worker-pool scaling (T-B2.4).

## Status — ✅ done (2026-07-02)
Merged in PR #2. Backend statelessness verified behind `--scale backend=N` under the
nginx edge (CONTRACT-TOPO).
