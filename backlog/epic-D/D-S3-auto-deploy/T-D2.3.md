# T-D2.3 — Auto-deploy on green (GH Actions → GHCR build/push → Azure Container Apps)

| Field | Value |
|---|---|
| Epic / Story | D · D-S3 (Auto-deploy on green) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no (the +5 deploy points) |
| Wave | 4 |

**Depends on:** T-D2.2 (deploy works), T-D1.1 (CI gate) · **Blocks:** —
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `.github/workflows/deploy.yml`

### Reads (context to load — and nothing else)
- `SE4ML_PRD_D_Deployment-CICD.md` §5 (FR-D3), §7, §9 (AC-D1)

### Build
On a **passing run on the deploy branch**, automatically **build + push images to GHCR**
and run `az containerapp update` to roll out the new revision on **Azure Container Apps**
(login via `azure/login` + a service principal). Upgrades the existing `deploy.yml` (which
builds images but does not deploy) into a true deploy-on-green pipeline.

### Definition of Done (acceptance test)
- **AC-D1 (deploy half):** a green commit auto-deploys the new version; a red commit does not deploy.
- Tests: pipeline dry-run (green→deploy, red→blocked).

### Out of scope
Provisioning (T-D2.1), deploy mechanics (T-D2.2).

## Status — ✅ code-complete (2026-07-04) — PR #40; activates via the D2.1/D2.2 script
deploy.yml's deploy job is real: azure/login + containerapp update for
backend/frontend/worker to the fresh GHCR tag + health smoke. Gated on the
AZURE_DEPLOY_ENABLED repo variable, which infra/scripts/azure-complete-epic-d.sh
sets after provisioning the service principal + AZURE_CREDENTIALS secret.

### Update 2026-07-04 — deploy job to be retargeted (R5–R7)
The build/tag/push half satisfies R3/R4 (latest + SHA tags as of this PR);
the deploy step will be rewritten from `az containerapp update` to the
assignment's SSH+compose model when the VM FQDN arrives.
