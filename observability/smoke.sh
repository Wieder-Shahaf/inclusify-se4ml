#!/usr/bin/env bash
# Smoke test for T-F1.1 / AC-F1. Assumes the combined stack is already running:
#   docker compose -f docker-compose.yml -f docker-compose.observability.yml --profile dev up -d
# Sends one span + one metric through the collector, then confirms they landed
# in Tempo and Prometheus. Exits nonzero with a clear message on any failure.
set -euo pipefail

fail() { echo "SMOKE FAIL: $1" >&2; exit 1; }

# #51 QA sweep: inclusify_queue_depth sums independent per-process counters
# (backend enqueues, worker dispatches) that reset to 0 on restart, so it can
# legitimately go negative — see the KNOWN ISSUE comment in
# backend/app/core/telemetry/queue_metrics.py. Mitigated on the dashboard
# panel rather than in code; guard against that clamp regressing. This check
# needs no running stack, so it runs first and fails fast.
SCALABILITY_DASHBOARD="$(dirname "$0")/grafana/dashboards/SE4ML/scalability.json"
grep -q '"expr": "clamp_min(sum(inclusify_queue_depth), 0)"' "$SCALABILITY_DASHBOARD" \
  || fail "Scalability dashboard's Queue depth panel must clamp inclusify_queue_depth at 0 ($SCALABILITY_DASHBOARD)"

TRACE_ID=$(openssl rand -hex 16)
SPAN_ID=$(openssl rand -hex 8)
NOW_NS=$(( $(date +%s) * 1000000000 ))
SVC="smoke-test-$$"

curl -sf -o /dev/null -X POST http://localhost:4318/v1/traces \
  -H 'Content-Type: application/json' -d "{
  \"resourceSpans\": [{
    \"resource\": {\"attributes\": [{\"key\": \"service.name\", \"value\": {\"stringValue\": \"$SVC\"}}]},
    \"scopeSpans\": [{\"scope\": {\"name\": \"smoke\"}, \"spans\": [{
      \"traceId\": \"$TRACE_ID\", \"spanId\": \"$SPAN_ID\", \"name\": \"smoke-span\", \"kind\": 1,
      \"startTimeUnixNano\": \"$NOW_NS\", \"endTimeUnixNano\": \"$NOW_NS\"
    }]}]
  }]
}" || fail "could not POST test span to collector (http://localhost:4318/v1/traces)"

curl -sf -o /dev/null -X POST http://localhost:4318/v1/metrics \
  -H 'Content-Type: application/json' -d "{
  \"resourceMetrics\": [{
    \"resource\": {\"attributes\": [{\"key\": \"service.name\", \"value\": {\"stringValue\": \"$SVC\"}}]},
    \"scopeMetrics\": [{\"scope\": {\"name\": \"smoke\"}, \"metrics\": [{
      \"name\": \"smoke_test_metric\",
      \"gauge\": {\"dataPoints\": [{\"asDouble\": 1, \"timeUnixNano\": \"$NOW_NS\"}]}
    }]}]
  }]
}" || fail "could not POST test metric to collector (http://localhost:4318/v1/metrics)"

echo "sent test span (trace $TRACE_ID) and metric, waiting for pipeline..."
sleep 3

TEMPO_CODE=$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:3200/api/traces/$TRACE_ID")
[ "$TEMPO_CODE" = "200" ] || fail "trace $TRACE_ID not found in Tempo (http $TEMPO_CODE) — check otel-collector -> tempo export"

# Prometheus scrapes the collector every 5s (observability/prometheus.yml) — poll
# a few times rather than guessing a fixed sleep.
for i in 1 2 3 4 5; do
  PROM_BODY=$(curl -sf "http://localhost:9090/api/v1/query?query=smoke_test_metric") \
    || fail "could not query Prometheus (http://localhost:9090/api/v1/query)"
  echo "$PROM_BODY" | grep -q 'smoke_test_metric' && break
  sleep 2
done
echo "$PROM_BODY" | grep -q 'smoke_test_metric' \
  || fail "smoke_test_metric not found in Prometheus after polling — check otel-collector -> prometheus scrape"

# Logs pipeline (Loki): push one line straight to Loki and read it back. This
# checks Loki ingest + query; the promtail->Loki container-log path is verified
# live on the Logs dashboard.
LOKI_TOKEN="smoke-$$-$(openssl rand -hex 4)"
LOKI_NS=$(( $(date +%s) * 1000000000 ))
curl -sf -o /dev/null -X POST http://localhost:3100/loki/api/v1/push \
  -H 'Content-Type: application/json' -d "{
  \"streams\": [{
    \"stream\": {\"service\": \"smoke-test\", \"level\": \"ERROR\"},
    \"values\": [[\"$LOKI_NS\", \"$LOKI_TOKEN\"]]
  }]
}" || fail "could not POST test line to Loki (http://localhost:3100/loki/api/v1/push)"

for i in 1 2 3 4 5; do
  LOKI_BODY=$(curl -sf -G "http://localhost:3100/loki/api/v1/query_range" \
    --data-urlencode 'query={service="smoke-test"}' \
    --data-urlencode "start=$(( LOKI_NS - 60000000000 ))" \
    --data-urlencode "end=$(( LOKI_NS + 60000000000 ))") \
    || fail "could not query Loki (http://localhost:3100/loki/api/v1/query_range)"
  echo "$LOKI_BODY" | grep -q "$LOKI_TOKEN" && break
  sleep 2
done
echo "$LOKI_BODY" | grep -q "$LOKI_TOKEN" \
  || fail "test line not found in Loki after polling — check Loki ingest"

echo "SMOKE OK: span in Tempo, metric in Prometheus, log line in Loki"
