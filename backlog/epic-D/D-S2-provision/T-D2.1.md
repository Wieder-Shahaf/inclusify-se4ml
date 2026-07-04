# T-D2.1 — Provision Azure (Container Apps + PostgreSQL + Cache for Redis + Blob + T4 vLLM VM) + domain

| Field | Value |
|---|---|
| Epic / Story | D · D-S2 (Provision) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 4 |

**Depends on:** — · **Blocks:** T-D2.2 · **Gate:** Epics A–C green locally
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `infra/` (provisioning config / IaC; existing `infra/scripts/azure-setup.sh`, `infra/azure/vllm-vm/`)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_D_Deployment-CICD.md` §5 (FR-D4), §7, §11
- `SE4ML_PRD_0_Overview.md` §4 (Azure target — Q1 resolved)

### Build
Staff **Q1 is resolved**: SE4ML deploys to the **Azure** stack the brief offered (PRD 0 §4, §8).
Provision **Azure Container Apps** (backend + frontend, in a resource group),
**Azure Database for PostgreSQL — Flexible Server**, **Azure Cache for Redis**, an **Azure
Blob Storage** account/container, and the **T4 GPU VM** running vLLM (systemd unit in
`infra/azure/vllm-vm/`). Container images are pulled from **GHCR** (`ghcr.io`), so configure
the Container Apps **registry credentials for GHCR** (no ACR). Map a **domain** to the
Container Apps ingress (managed TLS). Reuse `infra/scripts/azure-setup.sh`. ⚠️ Hard gate: do
not start until A–C are green locally (else fall back to CI-only, banking 5).

### Definition of Done (acceptance test)
- **AC-D2 (provisioning half):** the Azure resources exist and are reachable; Container Apps can pull from GHCR.

### Out of scope
Deploy wiring (T-D2.2), auto-deploy (T-D2.3). Any Railway/Modal/R2 path (separate P1 client track).

## Status — 🟡 mostly pre-existing; delta scripted, awaiting user run (2026-07-04)
Read-only inventory (PR #40 body): Group07 already has the Container Apps env
(vnet-integrated with the T4 vLLM VM), backend/frontend apps, PostgreSQL
(stopped), storage. Missing: Redis + worker app + GHCR images/creds — all in
infra/scripts/azure-complete-epic-d.sh (idempotent, reviewed by Opus pass).
Cloud mutations were denied for autonomous execution by the permission
system; the script is the reviewed one-shot for a human-approved run.

### Update 2026-07-04 — staff assignment supersedes self-provisioning
The course staff provision **one Azure VM per group** (see
`backlog/epic-D/STAFF-CI-RECONCILIATION.md` + `sw4ml docs/staff/`). Waiting
for our VM's FQDN. The Container-Apps script remains for the Achva product
track only; course-D provisioning reduces to the deploy-key exchange.
