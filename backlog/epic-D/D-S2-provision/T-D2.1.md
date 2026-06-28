# T-D2.1 — Confirm Q1; provision Railway (app+PG+Redis) + Modal + R2 + domain

| Field | Value |
|---|---|
| Epic / Story | D · D-S2 (Provision) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 4 |

**Depends on:** — · **Blocks:** T-D2.2 · **Gate:** staff Q1 answered **and** Epics A–C green locally
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `infra/` (provisioning config / IaC)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_D_Deployment-CICD.md` §5 (FR-D4), §7, §11 (dep: Q1)
- `SE4ML_PRD_0_Overview.md` §8 (Q1)

### Build
**Confirm staff Q1** (Railway+Modal+R2 earns the full 10). Provision **Railway** (app + managed Postgres + Redis), the **Modal** GPU endpoint target, the **R2** bucket + S3 credentials, and a **domain**. ⚠️ Hard gate: do not start until A–C are green locally and Q1 is answered (else fall back to CI-only, banking 5).

### Definition of Done (acceptance test)
- **AC-D2 (provisioning half):** the platform resources exist and are reachable.

### Out of scope
Deploy wiring (T-D2.2), auto-deploy (T-D2.3).
