# T-A1.5 — Document the service map in the report

| Field | Value |
|---|---|
| Epic / Story | A · A-S7 (Service-map report) |
| Tags | [GAP] |
| Priority | P2 |
| Point-bearing | no |
| Wave | 3 |

**Depends on:** T-A1.1, T-A1.2, T-A1.3, T-A1.4 (topology realized) · **Blocks:** T-E3 (final report)
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `report/` → the service-map section

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §13 (T-A1.5), §7
- `SE4ML_PRD_0_Overview.md` §4 (local vs cloud table)

### Build
Document the **realized service topology** — edge, stateless backend ×N, db/redis/storage private, Azure Blob (Azurite local), agent sidecar — and record **Decision A1.1** (nginx's role under Azure Container Apps ingress). Must match the running compose topology.

### Definition of Done (acceptance test)
- The report contains an accurate service map consistent with the running stack; feeds the final report (T-E3).

### Out of scope
Building the topology (T-A1.1–T-A1.4).

## Status — ✅ done (2026-07-04)
`report/epic-A-service-map.md`: realized topology (edge, stateless backend ×N,
worker, dev-only data services vs. managed Azure in prod, storage + provider
seams), how each AC-A1 property is achieved, and Decision A1.1 recorded
(nginx kept as explicit internal edge under Container Apps ingress, with
rationale + accepted cost). Feeds T-E3.
