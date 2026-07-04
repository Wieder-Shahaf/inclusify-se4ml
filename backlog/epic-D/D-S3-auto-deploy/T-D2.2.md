# T-D2.2 — Azure Container Apps deploy (replicas) + GHCR images + T4 vLLM endpoint + Blob

| Field | Value |
|---|---|
| Epic / Story | D · D-S3 (Auto-deploy on green) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 4 |

**Depends on:** T-D2.1 (provisioned), T-A1.2 (stateless backend) · **Blocks:** T-D2.3, T-D2.4
**Consumes contracts:** CONTRACT-TOPO, CONTRACT-BLOB, CONTRACT-AGENT · **Freezes contract:** —

### Owns (may edit — exclusive)
- `infra/` (deploy config; existing `infra/scripts/azure-deploy.sh`, `azure-push.sh`)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_D_Deployment-CICD.md` §5 (FR-D3), §7 (deploy on green)
- `SE4ML_PRD_0_Overview.md` §4 (provider swap)

### Build
Build and **push images to GHCR** (`ghcr.io`), then deploy backend (**×N replicas**) +
frontend to **Azure Container Apps** via `az containerapp update --image ghcr.io/...`.
Point `VLLM_URL`/`LLM_PROVIDER` at the **T4 GPU VM** vLLM endpoint; point storage at the
**Azure Blob** account; point DB/Redis at **Azure Database for PostgreSQL** / **Azure Cache
for Redis**. **Provider swap at deploy via env only** — no code change (the local-first
payoff). Reuse `infra/scripts/azure-push.sh` + `azure-deploy.sh`.

### Definition of Done (acceptance test)
- **AC-D4:** the T4 vLLM endpoint answers analysis calls in the deployed app; uploads persist to Azure Blob.
- Tests: post-deploy smoke (login, upload→Azure Blob, analyze via the vLLM VM).

### Out of scope
The auto-deploy trigger (T-D2.3), domain/secrets (T-D2.4), provisioning (T-D2.1).

## Status — 🟡 scripted, awaiting user run (2026-07-04)
The same one-shot script switches both apps to current GHCR images, wires
REDIS_URL + feature flags, and creates the inclusify-worker Container App
with the backend's (secretRef-free — verified) env. Blocked only on the
human-approved execution of infra/scripts/azure-complete-epic-d.sh.

### Update 2026-07-04 — target changed by the staff assignment
Deploy target is now the staff VM over SSH (`docker compose pull && up -d`,
R5), not Container Apps. Blocked on the staff publishing the VM. Plan in
STAFF-CI-RECONCILIATION.md.
