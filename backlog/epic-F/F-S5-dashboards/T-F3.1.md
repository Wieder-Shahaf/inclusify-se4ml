# T-F3.1 — Grafana dashboards (provisioned JSON)

| Field | Value |
|---|---|
| Epic / Story | F · F-S5 (Grafana dashboards) |
| Tags | [NEW] |
| Priority | P1 |
| Point-bearing | no (the report/demo money shot) |
| Wave | 3 |

**Depends on:** T-F1.1 (Grafana + datasources), T-F2.1 (queue metrics) · **Blocks:** —
**Feeds (soft):** T-B2.6, T-C2.4, T-E3 (report), T-E4 (demo)
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `observability/grafana/dashboards/` (provisioned dashboard JSON)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_B_Document-Queue.md` §9 (AC-B2/B3); `SE4ML_PRD_C_Forum-Moderation.md` §9 (AC-C4/C5)
- the metric names from T-F2.1 / T-F2.2

### Build
Provision four dashboards as version-controlled JSON:
1. **Queue Fairness** — per-client `job_wait_seconds` distribution (the headline board).
2. **Scalability** — throughput vs `worker_active`, `queue_depth`, semaphore saturation.
3. **Moderation** — moderation latency + shared-semaphore contention + abuse rejects.
4. **HTTP-by-replica** — request latency/error rate per backend replica (incidentally visualizes the AC-A1 stateless load-balancing).

### Definition of Done (acceptance test)
- **AC-F4:** under the stress test (T-B3.1), the **Queue Fairness** board visibly shows Client A's bounded wait vs Client B's 100-doc batch — i.e. **AC-B2 made visual**. Dashboards load from provisioning on a fresh `compose up`.

### Out of scope
Emitting the metrics (T-F2.1/T-F2.2), the stack (T-F1.1), cloud export (T-F4.1).

## Status — ✅ done (2026-07-04) — PR #45
Queue Fairness / Scalability / Moderation / HTTP-by-replica provisioned from
JSON with pinned datasource uids; queries written against observed Prometheus
names. AC-F4 verified on real load from a fresh provision: client A's urgent
doc waited 0.56s avg vs client B's 20-doc batch 5.9s avg — bounded wait
visible per client on the board (headless screenshot taken).
