# T-A1.1 — Decide nginx role; add nginx edge to compose (single public entry)

| Field | Value |
|---|---|
| Epic / Story | A · A-S1 (Topology & scaling) |
| Tags | [GAP] |
| Priority | P0 |
| Point-bearing | no |
| Wave | 0 |

**Depends on:** — · **Blocks:** T-A1.2, T-A1.3, T-A1.4
**Consumes contracts:** — · **Freezes contract:** CONTRACT-TOPO (nginx edge + stateless backend, `--scale backend=N`)

### Owns (may edit — exclusive)
- `docker-compose.yml` → add the `nginx` service (coordinate: T-A1.4 also touches compose)
- `nginx/` → reverse-proxy config (incl. `limit_req`)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §5 (FR-A1), §7 (topology, Decision A1.1)
- `SE4ML_PRD_0_Overview.md` §4 (architecture table)

### Build
Add an nginx reverse-proxy as the **only public entry**; internal services (db/redis/storage) are not publicly reachable. **Record Decision A1.1** in the report: nginx as an internal `limit_req` layer vs. relying on Azure Container Apps ingress in cloud. This task **freezes CONTRACT-TOPO** — Epic B worker scaling (T-B2.4) and Epic D deploy (T-D2.2) build on the "single edge + stateless backend" shape, so define it here.

### Definition of Done (acceptance test)
- **AC-A1 (entry half):** `docker compose up --scale backend=3` serves through one public entry; internal ports not exposed.
- Tests: compose smoke test asserting only the edge port is reachable.

### Out of scope
Statelessness (T-A1.2), prod-profile port hiding (T-A1.3), the Blob adapter (T-A1.4).

## Status — ✅ done (2026-07-02)
Merged in PR #2. nginx edge added as the sole public entry over a stateless, scaled
backend; CONTRACT-TOPO frozen.
