# T-F1.1 — Stand up telemetry stack in compose (Collector + Tempo + Prometheus + Grafana)

| Field | Value |
|---|---|
| Epic / Story | F · F-S1 (Telemetry stack) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no (evidence, not graded) |
| Wave | 0 |

**Depends on:** — · **Blocks:** T-F3.1
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `docker-compose.observability.yml` — a **separate** compose file (use `include:` / `-f`) so it never collides with the core-topology edits owned by T-A1.1/T-A1.4/T-A4.1
- `observability/` — Collector config, Prometheus scrape config, Tempo config, Grafana datasource provisioning

### Reads (context to load — and nothing else)
- `SE4ML_PRD_0_Overview.md` §5 (NFR-X8), §6 (local-first)

### Build
Add four local services: **OTel Collector** (OTLP in → Tempo + Prometheus out), **Tempo** (traces), **Prometheus** (metrics), **Grafana** (dashboards, with Tempo + Prometheus datasources auto-provisioned). Local-first — no cloud, no keys. Keep it a separate compose file so `docker compose -f docker-compose.yml -f docker-compose.observability.yml up` is the only wiring; the base stack runs unchanged without it.

### Definition of Done (acceptance test)
- **AC-F1:** the stack comes up healthy; Grafana is reachable with both datasources; the Collector forwards to Tempo + Prometheus (smoke test sends one span + one metric and reads it back).

### Out of scope
SDK instrumentation (T-F1.2), dashboards (T-F3.1), cloud export (T-F4.1).

## Status — ✅ done (2026-07-04) — PR #41
Four independent containers (OTel Collector 0.110 / Tempo 2.6 / Prometheus 2.55 /
Grafana 11.3) in a separate compose file joining the core stack's network
(verified via docker network inspect). AC-F1 smoke: span visible in Tempo,
metric in Prometheus; Grafana provisioned with both datasources. Base stack
runs unchanged without the file.
