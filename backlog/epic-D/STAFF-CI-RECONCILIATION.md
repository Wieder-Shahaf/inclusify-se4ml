# Epic D ⇄ Staff CI/CD Assignment — Reconciliation (2026-07-04)

The course staff published the authoritative CI/CD assignment
(`sw4ml docs/staff/student-ci-azure-assignment.md`, + review Q&A + system
overview SVG). It **changes Epic D's deploy target**: instead of our own Azure
Container Apps (the PRD-D-era Q1 answer), the instructor provisions **one
Azure VM per group** (`course-groupNN.eastus.cloudapp.azure.com`, ports
22/80/443, `deploy` user, key-only SSH). **We are waiting for the staff to
publish our VM** — that is the single blocker on the remaining work.

## Requirement map — done / pending / why

| Req | What the staff require | Status |
|---|---|---|
| R1 trigger | pipeline on every push to main + on PRs; PR runs must NOT deploy | ✅ done — ci.yml runs on both; deploy job lives in deploy.yml (push-to-main only), PRs never deploy |
| R2 build & test | full automated tests gate everything; failing tests block | ✅ done — ruff+pytest (355), eslint+tsc+jest, repo sanity, **required queue-stress job** (#39), all blocking |
| R3 image build | Dockerfile build; tags: `latest` AND short git SHA; reproducible from repo | ✅ done — SHA tag was already there; `latest` added in this PR (R3.2 gap closed) |
| R4 GHCR push | ghcr.io via built-in GITHUB_TOKEN, both tags | ✅ done — deploy.yml build-and-push job |
| R5 deploy to VM | SSH as `deploy`, VM runs `docker compose pull && up -d` (never builds), idempotent, `restart: unless-stopped` | 🟢 **code-complete** — `deploy-vm` job in deploy.yml (SSH + scp compose/Caddyfile + GHCR login with the job token + pull&&up, gated on `VM_DEPLOY_ENABLED`) and `docker-compose.vm.yml` (GHCR images, restart policies, only caddy publishes ports). The frontend pulls a `-vm` image variant baked with `NEXT_PUBLIC_API_URL=https://$FQDN` (same-origin through caddy→nginx; the plain image bakes the Container-Apps backend URL). Activates on VM day |
| R6 secrets | SSH key as Actions secret, host/user as variables; nothing in repo/logs; key-only SSH | ⏳ pending VM for the keypair exchange (generate `group07_deploy`, send `.pub` to instructor, store secret) · ✅ hygiene half done — gitleaks full-history scan is a required CI job (#39), repo scans clean |
| R7 health check | pipeline curls `https://<fqdn>/health` with `--fail --retry` after deploy | 🟢 **code-complete** — the deploy-vm job ends with the staff's exact curl against `https://$SSH_HOST/health` |
| R8 failure behaviour | any stage fails ⇒ whole run red | ✅ done — plain sequential jobs, no continue-on-error anywhere |
| R9 external uptime monitor | third-party monitor on the public health endpoint, ≤5 min, alerting, demo a down→up | ⏳ pending VM + **needs a human account** (UptimeRobot or similar) — cannot be done before there is a public endpoint |
| R10 HTTPS | Let's Encrypt at the staff FQDN, auto-renew, HTTP→HTTPS | 🟢 **code-complete** — `caddy` service in docker-compose.vm.yml + `infra/vm/Caddyfile` (`{$FQDN} → reverse_proxy nginx:80`); issuance itself can only happen once the VM is live on port 80 |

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
3. **infra/scripts/azure-complete-epic-d.sh** — now scoped to the *product*
   (Achva) Container Apps deployment only; NOT needed for the course
   deliverable. Do not run it for Epic D grading purposes.
4. **T-F4.1 (cloud telemetry)** — simpler than planned: the observability
   compose file can run on the same VM (it already joins the app network), so
   `OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318` works unchanged.
   Grafana stays private (only 22/80/443 are open) — view via SSH tunnel, or
   route it behind Caddy under a path if the demo needs it public.

## Group-07 checklist for VM day

1. `ssh-keygen -t ed25519 -C "group07-deploy" -f group07_deploy -N ""` →
   send `group07.pub` to the instructor (never the private key).
2. Repo settings: secret `SSH_PRIVATE_KEY`; variable `SSH_HOST` = the FQDN.
3. SSH in once, verify `docker compose pull && up -d` manually (staff
   milestone 4), then wire the deploy job + Caddy + R7 check.
4. Set up the uptime monitor (R9) and stage one down→up event before the demo.
5. Deliverables: README pipeline diagram + secrets list (names only),
   REPORT.md mapping R1–R8, links to one green and one red run (the red run
   exists already: PR #39's first Secret Scan failure).
