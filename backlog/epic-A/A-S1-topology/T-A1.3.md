# T-A1.3 — Keep internal services private (no published ports in prod profile)

| Field | Value |
|---|---|
| Epic / Story | A · A-S1 (Topology & scaling) |
| Tags | [GAP] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 0 |

**Depends on:** T-A1.1 (edge exists) · **Blocks:** —
**Consumes contracts:** CONTRACT-TOPO · **Freezes contract:** —

### Owns (may edit — exclusive)
- `docker-compose.yml` (the **`prod` profile** — single file with dev/prod profiles; prod already omits postgres/redis/azurite)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §5 (FR-A1), §7

### Build
A production compose profile where **db / redis / storage have no published host ports** — reachable only on the internal Docker network, with nginx the sole public entry. Keeps the deployed surface area minimal.

### Definition of Done (acceptance test)
- **AC-A1 (privacy half):** in the prod profile, internal ports are not exposed; only the edge is reachable from the host.
- Tests: assert internal services are unreachable from outside the network in the prod profile.

### Out of scope
nginx config (T-A1.1), statelessness (T-A1.2).

## Status — ✅ done (2026-07-02)
Merged in PR #2. Prod profile publishes no internal service ports; nginx is the only
reachable entry (CONTRACT-TOPO).
