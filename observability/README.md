# Observability stack (T-F1.1)

Local-first telemetry: OTel Collector + Tempo (traces) + Prometheus (metrics) +
Grafana (dashboards). Separate compose file — the base stack runs unchanged
without it.

## Run (combined with the core stack)

```
docker compose -f docker-compose.yml -f docker-compose.observability.yml --profile dev up
```

Combined `-f` runs share the project's default network automatically, so
`backend`/`worker` reach the collector at `http://otel-collector:4318` with no
extra config.

## Ports

| Service       | Host port | Notes                                   |
|---------------|-----------|------------------------------------------|
| grafana       | 3001      | 3000 is taken by the frontend            |
| prometheus    | 9090      | dev convenience / direct query           |
| tempo         | 3200      | query API, used by Grafana + smoke test  |
| otel-collector| 4318      | OTLP HTTP, published for host-side debug/smoke |

## Data flow

`backend`/`worker` → `otel-collector:4318` (OTLP HTTP) → traces exported to
`tempo:4317` (OTLP), metrics exposed on `otel-collector:8889` and scraped by
`prometheus` every 5s → `grafana` (datasources auto-provisioned, anonymous
admin for local dev).

## Smoke test (AC-F1)

With the combined stack up:

```
./observability/smoke.sh
```

Sends one test span + metric through the collector and checks they arrive in
Tempo and Prometheus.
