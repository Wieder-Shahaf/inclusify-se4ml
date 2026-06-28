# T-D2.4 — Public domain + scaling verified; secrets in env only + secret scan

| Field | Value |
|---|---|
| Epic / Story | D · D-S4 (Secrets hygiene) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 4 |

**Depends on:** T-D2.2 (deployed) · **Blocks:** —
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `infra/` (domain + scaling config)
- the CI secret-scan step

### Reads (context to load — and nothing else)
- `SE4ML_PRD_D_Deployment-CICD.md` §5 (FR-D4/D5), §6 (NFR-D2), §9 (AC-D2/D3/D5)

### Build
Verify the app is **public on a domain over HTTPS** and **scales** (Railway replicas observed). Ensure **secrets live only in Railway/Modal env**, never in the repo or its history; add a **secret scan** to CI.

### Definition of Done (acceptance test)
- **AC-D2 + AC-D3 + AC-D5:** public HTTPS domain serves the app; scaling replicas increases capacity (observed); a secret scan of repo/history finds no credentials.
- Tests: scaling observation; CI secret-scan step passes clean.

### Out of scope
The deploy itself (T-D2.2), provisioning (T-D2.1).
