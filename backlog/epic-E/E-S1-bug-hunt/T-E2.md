# T-E2 — Pre-submission bug hunt; reconcile all proposal claims

| Field | Value |
|---|---|
| Epic / Story | E · E-S1 (Bug hunt + reconciliation) |
| Tags | [NEW] |
| Priority | P0 (at freeze) |
| Point-bearing | no (defends all 100 — each bug is −5) |
| Wave | continuous → P0 at freeze |

**Depends on:** — (intensifies as A–D land) · **Blocks:** T-E5
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- — cross-cutting verification; fixes are filed as targeted tasks against the owning module, not done ad hoc here

### Reads (context to load — and nothing else)
- `SE4ML_PRD_E_Grade-Protection.md` §4 (FR-E1/E2), §5 (AC-E1/E2)
- the proposal PDF / infographic (source of truth for claims)

### Activity
**Reconcile every proposal claim** to a working, demonstrated feature (kills "missing-feature" bugs — each −5). Run the **full suite** (unit + integration + e2e + stress + security) green. Maintain a **zero-open-known-bugs** list. Continuous, not a final-week scramble.

### Definition of Done
- **AC-E1:** every infographic claim maps to a feature with a passing test or a recorded demo step.
- **AC-E2:** CI is green on the freeze commit; no open known-bug list.

### Out of scope
Building new features beyond A–D.
