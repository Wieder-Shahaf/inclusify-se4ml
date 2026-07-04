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
# rediss:// (TLS, port 6380) — redis-py in the app supports the scheme natively.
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
  BACKEND_ENV=$(az containerapp show -g $RG -n inclusify-backend \
    --query "properties.template.containers[0].env[].{n:name,v:value}" -o json |
    python3 -c 'import json,sys; print(" ".join(f"{e[\"n\"]}={e[\"v\"]}" for e in json.load(sys.stdin) if e["v"] is not None))')
  # shellcheck disable=SC2086
  az containerapp create -g $RG -n inclusify-worker --environment $ENV_NAME \
    --image "$PREFIX/inclusify-backend:$TAG" \
    --command "arq" "app.modules.queue.worker.WorkerSettings" \
    --min-replicas 1 --max-replicas 2 --cpu 1.0 --memory 2.0Gi \
    --env-vars $BACKEND_ENV "REDIS_URL=$REDIS_URL" "FEATURE_FORUM=true" -o none
else
  az containerapp update -g $RG -n inclusify-worker \
    --image "$PREFIX/inclusify-backend:$TAG" \
    --set-env-vars "REDIS_URL=$REDIS_URL" -o none
fi

echo "── 5/5 GitHub Actions auto-deploy (T-D2.3): service principal + repo secret"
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
