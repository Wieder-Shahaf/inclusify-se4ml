---
doc_kind: notes
lifecycle: living
status: active
scope: "Review Q&A on student-ci-azure-assignment.md and admin considerations"
updated: 2026-06-21
---
# Assignment Review — Q&A

## Part 1: Corrections to the assignment document

**Q1: 30 groups sending pubkeys via email is messy. Can we use Google Sheets?**

Yes. A Sheet with columns `group_name | public_key` works well. A short Python script using the Sheets API (or a CSV export) reads rows and writes `keys/<group_name>.pub`. Students paste their one-line public key into their row — no email. The script can sanity-check each value starts with `ssh-ed25519` before writing.

---

**Q2: Students use Windows. Will the ssh-keygen command in §3.1 work?**

Yes. `ssh-keygen` ships built-in with Windows 10/11 (OpenSSH optional feature, enabled by default since 2019). The exact command runs unchanged in PowerShell or CMD. Git Bash also has it.

---

**Q3: In §3.1, why is SSH_HOST the IP (not FQDN)? Why keep it as a secret? Why is SSH_USER a secret?**

- Using IP instead of FQDN for `SSH_HOST` is arbitrary — FQDN works equally well for SSH and is more stable (survives an IP change). Changed in the doc to recommend FQDN.
- `SSH_HOST` doesn't need to be a secret — the VM's address is not sensitive. It belongs in a GitHub Actions **variable** (not secret). Secrets are masked in logs; an IP/FQDN doesn't need masking.
- `SSH_USER` (`deploy`) is the same for every group and needs neither a secret nor a variable — it can be hardcoded in the workflow. Changed in the doc accordingly.

---

**Q4: Do users need to sign up to GHCR?**

No. GHCR is part of every GitHub account. Authentication in the pipeline uses the built-in `GITHUB_TOKEN` — no token creation or registry signup needed.

---

**Q5: R6.3 "no password" — is that in the students' hands?**

No. `PasswordAuthentication no` is enforced by `cloud-init.yaml`, which the admin controls. Students do not configure this. The requirement is in the doc so the grader knows to verify it is in effect, not for students to implement.

---

**Q6: How will R7 (post-deploy health check) run?**

```bash
curl --fail --retry 10 --retry-delay 5 --retry-connrefused https://<fqdn>/health
```

`--fail` makes curl exit non-zero on HTTP errors; `--retry` handles container startup delay. No explicit `sleep` needed. The pipeline step fails if the endpoint doesn't return 2xx within the retry window.

---

**Q7: R10 — why give alternatives to Let's Encrypt? Is "DNS label" the same as FQDN?**

- The "(or another publicly trusted CA via ACME)" clause was pedantic. Removed from the doc — students use Let's Encrypt.
- DNS label ≠ FQDN. The DNS label is the short prefix the admin sets (e.g. `course-group-01`). The FQDN is the full resolvable name (`course-group-01.eastus.cloudapp.azure.com`). The doc now clarifies this distinction and uses "FQDN" consistently.

---

**Q8: Why Caddy and not nginx?**

Caddy handles certificate issuance, renewal, and HTTP→HTTPS redirect automatically with a two-line config. With nginx you need certbot installed separately, a systemd timer for renewal, and a deploy hook to reload after renewal. Since TLS automation is not the learning objective, Caddy saves significant debugging time. Nginx is mentioned as an option too.

---

**Q9: Caddy — apt install or Docker?**

Docker is the better recommendation here — students are already using docker-compose, so adding a `caddy` service is one more block in `docker-compose.yml`. It keeps everything self-contained and avoids host-level package management. The doc now recommends the docker-compose approach.

---

**Q10: Milestone 4 — admin or student activated?**

Split: the VM is admin-created. "Can manually `docker compose pull && up`" is a student step — they SSH in and verify their compose file works before wiring up the pipeline. Reworded in the doc: *"SSH into your VM and verify you can manually run `docker compose pull && docker compose up -d` before wiring up the pipeline. (The VM was provisioned by the instructor.)"*

---

**Q11: Stretch goal "Provision the VM with IaC" — the admin already does this.**

Correct. Reframed in the doc: *"If you have your own Azure subscription, reproduce the VM provisioning with Terraform or Bicep (the instructor already does this — this goal means doing it yourself for a separate instance)."*

---

**Q12: Section 10 "inbound rules" — students can't change NSG rules.**

Correct. The NSG is admin-managed via Terraform. The bullet was replaced with: *"Do not expose extra ports from inside Docker (e.g. avoid `-p 8080:8080` for ports that should stay internal). The VM exposes ports 22, 80, and 443 only — the instructor has configured this."*

---

## Part 2: Which parts of the assignment can be offloaded to an AI agent?

**Q: Given the assignment doc, can an AI agent implement these steps? Which parts can be offloaded and which must be carried by the student?**

### Fully offloadable to an agent

An agent given only the assignment doc and the VM's FQDN can produce working output for:

- **All GitHub Actions YAML** — trigger rules, test/build/push/deploy/health-check stages, PR-blocks-deploy logic (R1–R5, R7, R8).
- **Dockerfile + docker-compose.yml** — if the app stack is named.
- **Caddyfile / TLS proxy config** — two-line Caddyfile with the FQDN.
- **README.md and REPORT.md** — structural boilerplate mapped to R1–R8.
- **SSH keygen command** — agent can run it and produce the public key.

### Partially offloadable

- **Tests (R2.3)** — agent can write tests, but only meaningful ones if it also wrote the application. A grader who looks carefully will spot tests that don't exercise real logic.
- **UptimeRobot (R9)** — agent can give exact setup steps but can't click through a browser UI or own the account. Automatable with the UptimeRobot API if given credentials.

### Cannot be offloaded

- **The server application** — an agent will write a trivially minimal stub. Whether that counts depends on whether a "real" app is required.
- **GitHub secrets/variables setup** — requires browser access or a GitHub token with admin scope.
- **Cert issuance (R10)** — Let's Encrypt requires the VM to be live and reachable on port 80. Agent can write the config but can't trigger the ACME handshake.
- **The live demo (§7)** — the main barrier. An agent cannot push a commit, watch the pipeline, and show a browser padlock in real time on the student's behalf.

### Pedagogical implication

The pipeline YAML is almost entirely generatable. A student who uses an agent and doesn't understand what was produced will fail the live demo the moment the grader asks *"why did you use `--retry-connrefused` here?"* or *"show me a failing PR run and explain what stopped the deploy."*

**Recommendations to make the assignment agent-resistant:**

1. Require a non-trivial application with a rubric for app quality.
2. During the demo, ask the student to explain a specific workflow step or config directive.
3. Require a written explanation of one failure they actually debugged.
4. Make R9.4 (down→up transition) live during the demo — ask the student to stop the container on the spot and show the monitor firing, then recover.

The live demo (§7) is the strongest protection. Keep it and add a short Q&A component.
