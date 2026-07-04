# T-F4.1 — Cloud telemetry on deploy (env-swap only)

| Field | Value |
|---|---|
| Epic / Story | F · F-S6 (Cloud telemetry) |
| Tags | [NEW] |
| Priority | P2 |
| Point-bearing | no |
| Wave | 4 |

**Depends on:** T-F1.1, T-F1.2 (local stack + SDK), T-D2.2 (deployed app) · **Blocks:** —
**Consumes contracts:** CONTRACT-OTEL · **Freezes contract:** —

### Owns (may edit — exclusive)
- `observability/` cloud export config
- the `OTEL_EXPORTER_OTLP_ENDPOINT` env wiring (Azure Container Apps)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_D_Deployment-CICD.md` §7 (provider swap at deploy)
- `SE4ML_PRD_0_Overview.md` §4 (env-swap, no code change)

### Build
Point the deployed app's telemetry at a cloud backend — either a Collector/Grafana on Azure (Container Apps) or **Grafana Cloud** via OTLP — by flipping **`OTEL_EXPORTER_OTLP_ENDPOINT`** only. Exactly mirrors the `LLM_PROVIDER`/storage swaps: same instrumentation, **no code change** (the local-first payoff applied to observability).

### Definition of Done (acceptance test)
- **AC-F5:** the deployed app exports traces + metrics to the cloud backend via env-swap only; they are visible in the cloud Grafana. No instrumentation code differs from local.

### Out of scope
Local stack (T-F1.1), instrumentation (T-F1.2/T-F2.x), the deploy itself (T-D2.2).

## Status — ⬜ blocked on T-D2.2 (2026-07-04)
The env-swap design is already honored locally (OTEL_EXPORTER_OTLP_ENDPOINT
is the only knob; unset = disabled). Cloud target selection (Collector on the
vLLM VM vs Grafana Cloud) decided when the deploy lands.

### Update 2026-07-04 — simpler under the staff-VM model
The observability compose file can run on the group VM itself (it already
joins the app network), so the OTLP endpoint env needs no change at all;
Grafana stays private behind the 22/80/443 firewall (SSH tunnel or a Caddy
path). Still blocked on the VM.
