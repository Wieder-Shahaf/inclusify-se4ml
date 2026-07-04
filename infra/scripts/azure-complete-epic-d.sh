#!/usr/bin/env bash
# Epic D completion (T-D2.1 gaps + T-D2.2 + T-D2.3 secret) — one reviewed run.
#
# The resource group already has (from the baseline project): the Container Apps
# env `inclusify-env` (vnet-integrated with the vLLM VM's vnet), the
# `inclusify-backend`/`inclusify-frontend` apps (old ACR images), a stopped
# PostgreSQL flexible server, the storage account, and the T4 vLLM VM.
# This script adds ONLY the missing pieces, idempotently:
#   1. start PostgreSQL
#   2. Azure Cache for Redis (Basic C0) — the queue/limiter/auth/WS backbone
#   3. point backend+frontend at current GHCR images + wire REDIS_URL/FEATURE_FORUM
#   4. create the `inclusify-worker` Container App (Arq queue worker)
#   5. service principal for GitHub Actions + repo secret/variable so
#      .github/workflows/deploy.yml auto-deploys on green (T-D2.3)
#
# Prereqs: az logged in (subscription with Group07), gh logged in on this repo,
# and the GHCR images public (or add --registry-* pull creds to the apps):
#   gh api -X PATCH /user/packages/container/inclusify-backend --field visibility=public
#   gh api -X PATCH /user/packages/container/inclusify-frontend --field visibility=public
set -euo pipefail

RG=Group07
LOC=eastus
REDIS=inclusify-redis
ENV_NAME=inclusify-env
PREFIX=ghcr.io/wieder-shahaf
TAG="${1:?usage: $0 <image-tag (8-char git sha from the GHCR build)>}"

echo "── 1/5 PostgreSQL: start if stopped"
STATE=$(az postgres flexible-server show -g $RG -n inclusify-postgres --query state -o tsv)
[ "$STATE" = "Ready" ] || az postgres flexible-server start -g $RG -n inclusify-postgres

echo "── 2/5 Redis: create Basic C0 if missing (takes ~15 min on first run)"
az redis show -g $RG -n $REDIS -o none 2>/dev/null || \
  az redis create -g $RG -n $REDIS --location $LOC --sku Basic --vm-size c0 -o none
REDIS_HOST=$(az redis show -g $RG -n $REDIS --query hostName -o tsv)
REDIS_KEY=$(az redis list-keys -g $RG -n $REDIS --query primaryKey -o tsv)
# The key lands in REDIS_URL's userinfo. arq 0.28's RedisSettings.from_dsn (the
# worker) does NOT url-decode the password, so percent-encoding it would be wrong
# there — it must be embedded raw. But a raw '/' also breaks urlparse for BOTH
# arq and redis-py (host/port misparse). '/' is the only base64 char that hurts
# (+ and = are safe raw), so regenerate the key until it is URL-safe.
# ponytail: regen loop — ~50% of keys contain a '/', so ~2 tries avg; idempotent
# on re-run since a clean key stays clean and az keeps returning it.
while [ "${REDIS_KEY#*/}" != "$REDIS_KEY" ]; do
  REDIS_KEY=$(az redis regenerate-keys -g $RG -n $REDIS --key-type Primary --query primaryKey -o tsv)
done
# rediss:// (TLS, port 6380) — redis-py and arq both support the scheme natively.
REDIS_URL="rediss://:${REDIS_KEY}@${REDIS_HOST}:6380/0"

echo "── 3/5 Backend + frontend: GHCR images ($TAG) + queue/forum env"
az containerapp update -g $RG -n inclusify-backend \
  --image "$PREFIX/inclusify-backend:$TAG" \
  --set-env-vars "REDIS_URL=$REDIS_URL" "FEATURE_FORUM=true" "FEATURE_QUEUE=true" -o none
az containerapp update -g $RG -n inclusify-frontend \
  --image "$PREFIX/inclusify-frontend:$TAG" -o none

echo "── 4/5 Worker Container App (Arq) — same image, no ingress, 1..2 replicas"
if ! az containerapp show -g $RG -n inclusify-worker -o none 2>/dev/null; then
  # Copy the backend's env (PG*/JWT/VLLM/storage) so worker analysis runs identically.
  # One KEY=VALUE per line → a bash array, so a value with spaces (e.g.
  # EMAIL_FROM="Inclusify <onboarding@resend.dev>") stays a single --env-vars arg.
  # ponytail: secret-backed env (value=null → a secretRef) is skipped here; if the
  # baseline stores PG/JWT/VLLM as Container App secrets, mirror them onto the
  # worker with `az containerapp secret set` + a KEY=secretref:NAME entry below.
  BACKEND_ENV_KV=$(az containerapp show -g $RG -n inclusify-backend \
    --query "properties.template.containers[0].env[].{n:name,v:value}" -o json |
    python3 -c 'import json,sys
for e in json.load(sys.stdin):
    if e["v"] is not None:
        print("%s=%s" % (e["n"], e["v"]))')
  # Seed with the args we always want set; keeps the array non-empty so
  # "${ENV_ARGS[@]}" is safe under `set -u` on bash < 4.4 (macOS ships 3.2).
  ENV_ARGS=("REDIS_URL=$REDIS_URL" "FEATURE_FORUM=true")
  while IFS= read -r kv; do [ -n "$kv" ] && ENV_ARGS+=("$kv"); done <<< "$BACKEND_ENV_KV"
  az containerapp create -g $RG -n inclusify-worker --environment $ENV_NAME \
    --image "$PREFIX/inclusify-backend:$TAG" \
    --command "arq" "app.modules.queue.worker.WorkerSettings" \
    --min-replicas 1 --max-replicas 2 --cpu 1.0 --memory 2.0Gi \
    --env-vars "${ENV_ARGS[@]}" -o none
else
  az containerapp update -g $RG -n inclusify-worker \
    --image "$PREFIX/inclusify-backend:$TAG" \
    --set-env-vars "REDIS_URL=$REDIS_URL" -o none
fi

echo "── 5/5 GitHub Actions auto-deploy (T-D2.3): service principal + repo secret"
# MUST stay after step 4: setting AZURE_DEPLOY_ENABLED=true turns on deploy.yml's
# deploy job, which runs `az containerapp update` on inclusify-worker — so the
# worker has to already exist. This ordering is why deploy.yml needs no || true
# guard on the worker update.
if ! gh secret list | grep -q AZURE_CREDENTIALS; then
  SUB=$(az account show --query id -o tsv)
  az ad sp create-for-rbac --name inclusify-deploy --role Contributor \
    --scopes "/subscriptions/$SUB/resourceGroups/$RG" --sdk-auth |
    gh secret set AZURE_CREDENTIALS
  gh variable set AZURE_DEPLOY_ENABLED --body true
fi

echo "✓ Done. Verify:"
echo "  curl https://$(az containerapp show -g $RG -n inclusify-backend --query properties.configuration.ingress.fqdn -o tsv)/health"
echo "  az containerapp replica list -g $RG -n inclusify-backend -o table   # scaling (AC-D3)"
