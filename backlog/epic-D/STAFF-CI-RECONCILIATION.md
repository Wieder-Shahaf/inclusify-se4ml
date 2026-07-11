# Epic D ⇄ Staff CI/CD Assignment — Reconciliation (updated 2026-07-11)

The course staff published the authoritative CI/CD assignment
(`sw4ml docs/staff/student-ci-azure-assignment.md`, + review Q&A + system
overview SVG). It **changed Epic D's deploy target**: instead of our own Azure
Container Apps (the PRD-D-era Q1 answer), the instructor provisions **one
Azure VM per group** (ports 22/80/443, `deploy` user, key-only SSH).

**✅ Done (2026-07-11).** The VM landed and the pipeline is live: the app runs
publicly at **https://sweng-group-07.eastus.cloudapp.azure.com** (VM
`sweng-group_07`; a least-privilege `deploy` user runs the CI deploy). All staff
requirements **R1–R10 are satisfied**, and the self-managed Container Apps target
was **removed** (deploy.yml `deploy` job + `azure-complete-epic-d.sh` deleted, #64).
The real model runs on a **serverless Modal vLLM** (`LLM_PROVIDER=vllm`,
scale-to-zero; #65).

## Requirement map — done / pending / why

| Req | What the staff require | Status |
|---|---|---|
| R1 trigger | pipeline on every push to main + on PRs; PR runs must NOT deploy | ✅ done — ci.yml runs on both; deploy job lives in deploy.yml (push-to-main only), PRs never deploy |
| R2 build & test | full automated tests gate everything; failing tests block | ✅ done — ruff+pytest (355), eslint+tsc+jest, repo sanity, **required queue-stress job** (#39), all blocking |
| R3 image build | Dockerfile build; tags: `latest` AND short git SHA; reproducible from repo | ✅ done — SHA tag was already there; `latest` added in this PR (R3.2 gap closed) |
| R4 GHCR push | ghcr.io via built-in GITHUB_TOKEN, both tags | ✅ done — deploy.yml build-and-push job |
| R5 deploy to VM | SSH as `deploy`, VM runs `docker compose pull && up -d` (never builds), idempotent, `restart: unless-stopped` | ✅ **done** — `deploy-vm` job (SSH + scp compose/Caddyfile/nginx/db + GHCR login with the job token + pull&&up, gated on `VM_DEPLOY_ENABLED=true`); `docker-compose.vm.yml` pulls GHCR images with `restart: unless-stopped`, only caddy publishes ports. Frontend pulls the single same-origin `-vm` image baked with `NEXT_PUBLIC_API_URL=https://$FQDN` |
| R6 secrets | SSH key as Actions secret, host/user as variables; nothing in repo/logs; key-only SSH | ✅ **done** — `SSH_PRIVATE_KEY` secret + `SSH_HOST`/`VM_DEPLOY_ENABLED` variables; least-privilege `deploy` user, key-only; app secrets live only in the VM `.env` (JWT/PG generated on the box, never scp'd); gitleaks full-history scan green |
| R7 health check | pipeline curls `https://<fqdn>/health` with `--fail --retry` after deploy | ✅ **done** — deploy-vm curls `https://$SSH_HOST/health`; uses `--retry-all-errors` (not just `--retry-connrefused`) so it rides out Caddy's ~1–2 min first-cert TLS window instead of 504-ing (#67) |
| R8 failure behaviour | any stage fails ⇒ whole run red | ✅ done — plain sequential jobs, no continue-on-error anywhere |
| R9 external uptime monitor | third-party monitor on the public health endpoint, ≤5 min, alerting, demo a down→up | ✅ **done** — UptimeRobot keyword monitor on `/health` (5-min interval, email alert); a down→up incident was staged (backend stopped → monitor Down + alert → restarted → Up) and is recorded in the monitor's event log |
| R10 HTTPS | Let's Encrypt at the staff FQDN, auto-renew, HTTP→HTTPS | ✅ **done** — Caddy issued a real Let's Encrypt cert for the FQDN (valid, not staging); HTTP→HTTPS 308; auto-renew is a Caddy default |

## What changes in the existing Epic D artifacts when the VM lands

1. **deploy.yml deploy job** → replaced by: `webfactory/ssh-agent` (or `ssh -i`)
   with `SSH_PRIVATE_KEY` secret + `SSH_HOST` variable → `ssh deploy@$SSH_HOST
   "cd app && docker compose pull && docker compose up -d"` → the R7 curl.
   The `AZURE_DEPLOY_ENABLED` gate pattern stays (flip when the key exchange
   is done).
2. **A VM compose file** (`docker-compose.vm.yml` or prod profile extension):
   prod images from GHCR (`image:` refs with the SHA tag), `restart:
   unless-stopped` on every service, plus the `caddy` service publishing
   80/443. The VM never builds (R5.2) — `pull && up`, nothing else.
3. **infra/scripts/azure-complete-epic-d.sh** — was the Container Apps
   provisioner, not needed for the course deliverable; **deleted in #64** along
   with the deploy.yml `deploy` (Container Apps) job.
4. **T-F4.1 (cloud telemetry)** — simpler than planned: the observability
   compose file can run on the same VM (it already joins the app network), so
   `OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318` works unchanged.
   Grafana stays private (only 22/80/443 are open) — view via SSH tunnel, or
   route it behind Caddy under a path if the demo needs it public.

## Group-07 checklist for VM day — ✅ completed 2026-07-11

1. ✅ Deploy keypair `group07_deploy` installed on the VM's `deploy` user (the VM
   is in a subscription we control, so the key was pushed via `az vm user update`
   + a `deploy` user created — no instructor round-trip needed).
2. ✅ Repo secret `SSH_PRIVATE_KEY`; variables `SSH_HOST` = FQDN, `VM_DEPLOY_ENABLED=true`.
3. ✅ Manual `docker compose -f docker-compose.vm.yml pull && up -d` verified, then
   the deploy job + Caddy TLS + R7 check went green end-to-end.
4. ✅ UptimeRobot monitor on `/health`; a down→up incident staged and recorded.
5. Deliverables (for the report): pipeline diagram + secrets list (names only),
   R1–R10 map (this table), links to a green run and a red run (the red run
   exists: PR #39's first Secret Scan failure).

### Post-VM follow-ups also landed
- **Cold-start edge timeout (#66):** the analyze endpoint calls a scale-to-zero
  Modal vLLM; the first request after idle waits ~2–3 min for the GPU cold start.
  nginx's 60s default `proxy_read_timeout` was raised to 300s on `/api/` so the
  edge doesn't 504 before the backend responds.
- **DM sound asset (#67):** `frontend/public/note.mp3` was referenced but never
  committed (404 in prod); now shipped in the frontend image.
