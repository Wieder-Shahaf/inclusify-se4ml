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
Verify the app is **public on a domain over HTTPS** (Azure Container Apps ingress, managed
TLS) and **scales** (Container Apps replicas observed). Ensure **secrets live only in Azure
Container Apps secrets / GitHub Actions secrets** (incl. the GHCR pull credential), never in
the repo or its history; add a **secret scan** to CI.

### Definition of Done (acceptance test)
- **AC-D2 + AC-D3 + AC-D5:** public HTTPS domain serves the app; scaling replicas increases capacity (observed); a secret scan of repo/history finds no credentials.
- Tests: scaling observation; CI secret-scan step passes clean.

### Out of scope
The deploy itself (T-D2.2), provisioning (T-D2.1).

## Status — 🟡 CI half done (2026-07-04) — PR #39; cloud half pending D2.2
gitleaks secret scan over the full history is a required CI job (tight
allowlist: only Microsoft's public Azurite dev key); green in CI. The
domain/HTTPS/scaling observation runs after the Azure completion script.

### Update 2026-07-04 — R6/R9/R10 mapped
Secret scan (R6 hygiene) done in CI. Key exchange, HTTPS via Caddy at the
staff FQDN (R10), and the external uptime monitor (R9 — needs a human
account) all wait on the VM. Checklist in STAFF-CI-RECONCILIATION.md.
