# T-D2.2 — Railway deploy (replicas) + modal deploy endpoint + R2 bucket

| Field | Value |
|---|---|
| Epic / Story | D · D-S3 (Auto-deploy on green) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 4 |

**Depends on:** T-D2.1 (provisioned), T-A1.2 (stateless backend) · **Blocks:** T-D2.3, T-D2.4
**Consumes contracts:** CONTRACT-TOPO, CONTRACT-S3, CONTRACT-AGENT · **Freezes contract:** —

### Owns (may edit — exclusive)
- `infra/`, `modal/` (deploy config)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_D_Deployment-CICD.md` §5 (FR-D3), §7 (deploy on green)
- `SE4ML_PRD_0_Overview.md` §4 (provider swap)

### Build
Deploy backend (**×N replicas**) + frontend to **Railway**; `modal deploy` the Qwen LoRA GPU endpoint; configure the **R2** bucket. **Provider swap at deploy via env** — `LLM_PROVIDER`→Modal, storage→R2, DB/Redis→Railway — **no code change** (the local-first payoff). Replaces the dead `az containerapp update` path.

### Definition of Done (acceptance test)
- **AC-D4:** the Modal Qwen endpoint answers analysis calls in the deployed app; uploads persist to R2.
- Tests: post-deploy smoke (login, upload→R2, analyze via Modal).

### Out of scope
The auto-deploy trigger (T-D2.3), domain/secrets (T-D2.4), provisioning (T-D2.1).
