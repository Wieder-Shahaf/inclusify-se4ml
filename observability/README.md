# Observability stack (T-F1.1 / T-F3.1)

Local-first telemetry: OTel Collector + Tempo (traces) + Prometheus (metrics) +
**Loki + Promtail (logs)** + Grafana (dashboards).

## Auto-start

The base `docker-compose.yml` pulls this file in via `include:`, so the whole
stack comes up automatically with the app:

```
docker compose --profile dev up
```

Everything shares the default network; `backend`/`worker` reach the collector at
`http://otel-collector:4318`, promtail ships every container's logs to Loki, and
Grafana is served behind the edge at **http://localhost/grafana** (nginx
`location /grafana/`). No direct :3001 anymore — the subpath route is the same
URL locally and on Azure.

## Dashboards (auto-provisioned)

| Folder  | Dashboard                | What it shows |
|---------|--------------------------|---------------|
| General | **Main — Traffic & Activity** | live req/s, latency, connected users, queue + forum activity |
| General | **Logs**                 | all services' logs; filter by service / level / **user_id** / **run_id** / regex; colour-coded, tracebacks |
| SE4ML   | Queue Fairness, Scalability, Moderation, HTTP by Replica | graded T-F3.1 dashboards feeding the reports |

## Logs — how filtering works

Backend/worker emit **JSON** logs (`LOG_FORMAT=json`) carrying `user_id` /
`run_id` / `job_id` / `document_id` via a `ContextVar` (see
`backend/app/core/logging_config.py`). Promtail ships them with low-cardinality
labels only (`service`, `level`); the high-cardinality ids stay in the line and
are filtered at query time in Grafana (`| json | user_id="…"`) — never as Loki
labels. The Logs dashboard's `$user_id` / `$run_id` textboxes drive that filter.

## Ports (dev convenience; VM = NSG-blocked)

| Service        | Host port | Notes |
|----------------|-----------|-------|
| grafana        | —         | via the edge only: http://localhost/grafana |
| loki           | 3100      | push + query (smoke test) |
| prometheus     | 9090      | direct query |
| tempo          | 3200      | query API |
| otel-collector | 4318      | OTLP HTTP |

## Smoke test (AC-F1)

With the stack up:

```
./observability/smoke.sh
```

Sends a span + metric + log line through the pipeline and confirms they land in
Tempo, Prometheus and Loki.

## Azure

`deploy.yml` layers `-f docker-compose.observability.yml --profile prod`, so the
same stack runs on the VM. Grafana is reached at `https://$FQDN/grafana`
(caddy→nginx). Lock it down in the VM `.env`: `GRAFANA_ANONYMOUS=false`,
`GRAFANA_ADMIN_PASSWORD=…`, `GRAFANA_ROOT_URL=https://$FQDN/grafana/`.
