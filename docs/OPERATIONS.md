# Inclusify — Operations Runbook

Ops for the **SE4ML course deployment**: a single **Azure VM** running the whole
stack via Docker Compose, fronted by Caddy (Let's Encrypt TLS), with the model on
a **serverless Modal vLLM**. CI/CD deploys `main` only after its CI run reports success.

> **Legacy note:** an earlier self-managed **Azure Container Apps** deployment
> (resource group `Group07`, ACR, managed Postgres, a T4 GPU VM) existed for the
> Achva product track. It is **no longer the deploy target** — the Container Apps
> job and `azure-complete-epic-d.sh` were removed (#64). Those `az containerapp …`
> commands do not apply here.

---

## Quick Reference

| Thing | Value |
|-------|-------|
| Live app | https://sweng-group-07.eastus.cloudapp.azure.com |
| Health | https://sweng-group-07.eastus.cloudapp.azure.com/health |
| Model health | https://sweng-group-07.eastus.cloudapp.azure.com/api/v1/health/model |
| VM (CI deploy user) | `ssh -i ~/.ssh/group07_key deploy@sweng-group-07.eastus.cloudapp.azure.com` |
| VM (admin) | `ssh -i ~/.ssh/group07_key vmadmin@sweng-group-07.eastus.cloudapp.azure.com` |
| Azure VM | sub `DDS - 095219 (EA)`, RG `sweng-group_07`, VM `sweng-group_07` |
| Modal vLLM | https://wieder-shahaf--inclusify-vllm-serve.modal.run (OpenAI-compatible; model `inclusify`) |
| App dir on VM | `~deploy/app` (compose: `docker-compose.vm.yml`, env: `.env` 600) |

Everything below runs **on the VM** unless noted. SSH in, then `cd ~/app`. Compose
commands take `-f docker-compose.vm.yml`.

---

## 1. Check status

```bash
ssh -i ~/.ssh/group07_key deploy@sweng-group-07.eastus.cloudapp.azure.com
cd ~/app
docker compose -f docker-compose.vm.yml ps          # all 8 services + health
curl -s localhost:80/health            | jq .        # via nginx (DB check)
curl -s localhost:80/api/v1/health/model | jq .      # model (inferred from breaker)
```

Public check (from anywhere):
```bash
curl -sS -o /dev/null -w '%{http_code}\n' https://sweng-group-07.eastus.cloudapp.azure.com/health
```

Model reachability (cold start ~2–3 min the first time):
```bash
curl -sS -L -H "Authorization: Bearer $VLLM_API_KEY" --max-time 240 \
  https://wieder-shahaf--inclusify-vllm-serve.modal.run/v1/models | jq '.data[].id'
# expect: "Qwen/Qwen2.5-3B-Instruct" and "inclusify"
```

---

## 2. Start / stop

The app services (postgres, redis, azurite, backend, worker, frontend, nginx,
caddy) run with `restart: unless-stopped`, so they survive reboots. To stop/start:

```bash
docker compose -f docker-compose.vm.yml stop          # stop all (site goes down)
docker compose -f docker-compose.vm.yml start         # bring back up
docker compose -f docker-compose.vm.yml restart backend worker   # after an .env change
```

**The Modal GPU scales itself to zero when idle — nothing to start/stop.** The
app-side `MODEL_SCALE_TO_ZERO=true` guardrail keeps the model-health poll from
waking it, so it stays cheap. There is **no GPU VM to manage** for this deploy.

---

## 3. Logs

```bash
docker compose -f docker-compose.vm.yml logs -f backend      # FastAPI
docker compose -f docker-compose.vm.yml logs -f worker       # Arq queue worker
docker compose -f docker-compose.vm.yml logs -f caddy        # TLS / ACME issuance
docker compose -f docker-compose.vm.yml logs --tail 100 nginx
```

---

## 4. Deploy a new version

### Automatic (the normal path)
Merge a PR to `main` → GitHub Actions (`deploy.yml`) builds images to GHCR, SSHes
into the VM, runs `docker compose pull && up -d`, and health-checks the HTTPS
endpoint. The VM never builds. Watch it:
```bash
gh run list --workflow "Build & Deploy" --branch main --limit 5
gh run watch <RUN_ID> --exit-status
```

### Manual deploy on the VM (rare)
Use the tag currently deployed (the VM's CI GHCR login is short-lived, so a plain
`up` that tries to pull `:latest` fails with `denied` — pin the SHA and skip pull):
```bash
cd ~/app
TAG=$(docker inspect --format '{{.Config.Image}}' \
      $(docker compose -f docker-compose.vm.yml ps -q backend) | sed 's/.*://')
IMAGE_TAG="$TAG" docker compose -f docker-compose.vm.yml up -d --pull never backend worker
```
To pull a fresh image manually, `docker login ghcr.io` first (PAT with `read:packages`).

### Apply an nginx.conf change
`docker compose up -d` does **not** recreate nginx when only the mounted config
changes — reload it explicitly:
```bash
docker compose -f docker-compose.vm.yml exec nginx nginx -t && \
docker compose -f docker-compose.vm.yml exec nginx nginx -s reload
```

---

## 5. Database

Postgres runs as a container on the VM (not managed Azure). Schema/seed auto-apply
on first start from `~/app/db/`.

```bash
docker compose -f docker-compose.vm.yml exec postgres \
  psql -U postgres -d inclusify -c "SELECT email, role FROM users LIMIT 20;"

# recent analyses
docker compose -f docker-compose.vm.yml exec postgres \
  psql -U postgres -d inclusify -c \
  "SELECT d.created_at, ar.status, ar.runtime_ms FROM documents d \
   JOIN analysis_runs ar ON ar.document_id = d.document_id \
   ORDER BY d.created_at DESC LIMIT 10;"
```

---

## 6. Environment & secrets

App config lives in `~deploy/app/.env` (mode 600, `deploy`-owned). CI never writes
it — it's the one secret-bearing file on the box. Compose forwards the relevant
keys to the backend/worker.

```bash
grep -E '^(VLLM_|LLM_PROVIDER|MODEL_SCALE|FEATURE_)' ~/app/.env   # non-secret view
# to change a value + apply:
sed -i 's|^LLM_PROVIDER=.*|LLM_PROVIDER=vllm|' ~/app/.env
docker compose -f docker-compose.vm.yml up -d --pull never backend worker
```

Key vars: `VLLM_URL`, `VLLM_API_KEY`, `VLLM_MODEL_NAME=inclusify`, `VLLM_TIMEOUT=240`,
`MODEL_SCALE_TO_ZERO=true`, `LLM_PROVIDER=vllm`, `JWT_SECRET`, `PGPASSWORD`,
`GOOGLE_CLIENT_ID/SECRET`. **CI secrets/variables** (GitHub): `SSH_PRIVATE_KEY`
secret; `SSH_HOST`, `VM_DEPLOY_ENABLED` variables.

Switch model provider: set `LLM_PROVIDER=mock` (deterministic, no GPU) or `vllm`
(real Modal endpoint) in `.env`, then restart backend+worker.

---

## 7. Troubleshooting

| Symptom | Fix |
|--------|-----|
| `/health` → 503 "database not available" | `docker compose -f docker-compose.vm.yml restart postgres` (check `logs postgres`) |
| Analysis returns 0 issues / errors after idle | Modal cold start (~2–3 min). First request through the edge needs `nginx proxy_read_timeout 300s` (already set on `/api/`). Check `logs backend`. |
| Model shows unavailable | `curl /api/v1/health/model` — it infers from the circuit breaker; if `circuit_breaker:"open"`, the model errored repeatedly. Test the endpoint directly (§1). |
| First deploy to a fresh VM: R7 health check 504s | Caddy is still getting its first LE cert (~1–2 min); the check uses `--retry-all-errors` to wait it out. Check `logs caddy`. |
| TLS not valid | `docker compose -f docker-compose.vm.yml logs caddy` — look for ACME errors; ensure ports 80/443 open (NSG) and `FQDN` set in `.env`. |
| Uptime monitor red | UptimeRobot keyword monitor on `/health` (keyword `healthy`). Confirm the site is actually up; check backend. |
| CI status | `gh run list --workflow "Build & Deploy" --branch main --limit 5`; `gh run view <ID> --log-failed` |
| Deploy fails with `no space left on device` | The 29 GB root disk filled with superseded deploy images (~2.3 GB per backend build; only *untagged* images are dangling, so Docker's GC never reclaimed the replaced tags). `docker image prune -af` keeps only what the running stack references. The deploy job now does this automatically after the health check, so this should not recur. Check with `df -h /` and `docker system df`. |
| Tempted to move `/var/lib/docker` to the 147 GB `/mnt` | **Don't.** `/mnt` is the Azure *ephemeral* temp disk — wiped on deallocate/resize. The Postgres named volume lives under the Docker root, so relocating it there loses the database on the next VM stop. |

---

## 8. Cost

- **Modal vLLM** — serverless, scales the GPU to zero when idle; you pay per second
  of inference only. Keep `MODEL_SCALE_TO_ZERO=true` so the health poll never pins
  it warm.
- **Course VM** — a single always-on Azure VM (provisioned by the staff). Stop it
  from the Azure portal / `az vm deallocate` between work sessions to conserve
  credit if desired; the stack comes back up on start (`restart: unless-stopped`).

---

## Architecture quick reference

```
Browser ──443──▶ Caddy (Let's Encrypt TLS)
                   └─▶ nginx edge (:80, rate limit, WS upgrade, 300s proxy for /api)
                        ├─ /api,/auth,/users,/health ─▶ backend ×N (FastAPI)
                        └─ everything else            ─▶ frontend (Next.js)
   backend ─▶ postgres · redis (queue/auth/ratelimit) · azurite (blob)
           ─▶ Modal vLLM (Qwen2.5-3B + inclusify LoRA, scale-to-zero) over HTTPS
   worker ×M (Arq, same image as backend) ─▶ same postgres/redis/Modal
```

All services are containers on the one VM; only Caddy publishes ports (80/443).
The model is the only off-box dependency (Modal, public HTTPS + Bearer auth).
