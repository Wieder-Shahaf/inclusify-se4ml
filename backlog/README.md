# Inclusify SE4ML — Agent Backlog

This backlog turns the `SE4ML_PRD_*` PRDs into a dependency-aware set of **epics → stories → tasks**, shaped so **many coding agents can work in parallel without colliding**.

## What's here
```
backlog/
  index.yaml              # the spine: all epics/stories/55 tasks, the DAG, contracts, waves
  README.md               # this file
  TEMPLATE.md             # the task-brief format
  epic-A/ epic-B/ epic-C/ epic-D/ epic-E/ epic-F/   # all present — every T-* expanded
    <story-folder>/T-<id>.md              # 55 self-contained task briefs total (epic-F = Observability)
```

## The model (why it's shaped this way)

1. **Epics already existed** — they are PRDs A–E. We added the **Story** layer (a coherent vertical slice one agent can own) and expanded each one-line PRD task into a **self-contained brief**.
2. **Contract-first, then fan out.** The epics collide on a few shared seams (`ws_manager`, the `analysis_jobs` schema, the `run_audit`/`classify_span` agent interface, the Azure Blob adapter, the rate limiter, the semaphore). These are listed under `contracts:` in `index.yaml`. **Freeze and merge them (Wave 0) before fanning out** — otherwise parallel agents each re-infer them and diverge.
3. **Dispatch by wave, isolate by worktree.** `waves:` is a topological grouping of the DAG. Run a wave's tasks in parallel, **one git worktree per agent**, gate the next wave on the prior merging.

## How an orchestrator consumes `index.yaml`
1. Pick the lowest-numbered wave whose `gate` is satisfied.
2. For each task in it, confirm every `depends_on` is merged and every contract it `consumes` is frozen → it's **dispatchable**.
3. Hand the agent **only its brief file** (`epic-*/…/T-*.md`) + the files in `owns:` + the `reads:` context. Not the whole PRD set — that's the context-isolation win.
4. Each agent works in its own worktree, satisfies the `dod:` acceptance criteria (with a test), and opens a PR.
5. Merge → mark done → re-evaluate dispatchable set.

## Rules that keep parallel agents safe
- **`owns:` is exclusive.** Two dispatchable tasks must not list the same file. Where they would (e.g. `docker-compose.yml`, `ws_manager`), the earlier task **freezes the contract** and later tasks only consume it.
- **Never break `[BASELINE]`.** Those tasks are verify-only; build agents must not edit baseline behavior without a `[NEW]` task saying so.
- **Point-bearing tasks** (`point_bearing: true`) are graded quality — Epic B's fairness/scalability core and Epic C's moderation/anti-spam. Give them your strongest agents and adversarial verification.
- **Epic E is not build work** — it's verification, the report, the demo, and the freeze. Different DoD; don't dispatch it like a feature.
- **Epic F (Observability) is not graded** — a cross-cutting NFR-X8 upgrade (OTel traces + metrics → Grafana) whose job is to produce the *evidence* the report (T-B2.6/T-C2.4) and demo (T-E4) cite, and to make the graded concurrency debuggable. Keep it local-first and lean; peripheral parts are P2.

## ⚠️ One setup step
Every `owns:` path is relative to the baseline repo **`/Users/shahafwieder/inclusify`**, which is **already a git repo** — place `backlog/` at its top level alongside the existing `.planning/`. Worktree isolation works out of the box. Do NOT break `[BASELINE]`-tagged code.

## Status — reconciled against the codebase ✓
All **55 task briefs are present** (Epics A–F), and the `owns:` paths, tags, and contract interfaces were **reconciled against `/Users/shahafwieder/inclusify` on 2026-06-25** (read-only) — see **`RECONCILIATION.md`** for the verified baseline facts and every correction applied. The backlog is dispatch-ready.

Residual decisions left for build time (not blockers):
- Whether the queue's `analysis_jobs` extends the existing `analysis_runs` (its `status` already has `queued`/`running`) or is a separate scheduling table — T-B1.1.
- Staff **Q1** is **resolved → Azure** (Container Apps + PostgreSQL + Cache for Redis + Blob + T4 vLLM VM; images from GHCR). Railway/Modal/R2 is the separate P1/client track, out of SE4ML scope. **Q2** (moderation model) remains open.

To regenerate a brief after editing `index.yaml`, expand its entry through `TEMPLATE.md`.

## Delivery log (through 2026-07-02)

All merged PRs, mapped to their task brief (or marked cross-cutting where no single
brief owns them — see the relevant brief's own `## Status` section for narrative):

| PR | Task ID | Purpose |
|---|---|---|
| #2 | T-A1.1 / T-A1.2 / T-A1.3 | nginx edge + stateless scaled backend (CONTRACT-TOPO) |
| #3 | — | CI fix: `deploy.yml` pushes to GHCR, not ACR |
| #4 | T-A4.1 | MockLLM provider seam (CONTRACT-AGENT) |
| #5 | T-B1.1 | `analysis_jobs` schema + multi-doc upload (CONTRACT-JOBS) |
| #6 | T-B1.3 | Per-user WS channels (CONTRACT-WS) |
| #7 | T-A3.3 | Redis-backed rate limiter (CONTRACT-RL) |
| #8 | T-B2.1 | Arq worker + job lifecycle |
| #9 | T-B2.2 | Intra-client priority scheduler — urgent/SJF/aging |
| #10 | T-B2.3 | Fair-share WFQ dispatcher — anti-starvation core |
| #11 | T-B2.5 | Worker runs analysis via provider, persists + notifies |
| #12 | T-B2.4 | Shared model-call concurrency semaphore (CONTRACT-SEM) |
| #13 | T-A1.4 | Storage port put/get/delete (CONTRACT-BLOB) |
| #14 | T-B3.1 | Stress harness — ≥50 docs, fairness + scalability assertions |
| #15 | T-A1.4 | Storage review nits — cleanup pass |
| #16 | — | Bugfix: queue dispatcher wiring + Arq job-id dedup |
| #17 | — | Bugfix: stress harness reconciled to the live dispatcher (post-#16) |
| #18 | — | NFR-X9 capability endpoint (`GET /api/v1/config`) + queue feature gate |
| #19 | T-A2.1 | Auth baseline verification note |
| #20 | T-A2.2 | Personal dashboard — per-user document list + status |
| #21 | — | Auth fixes: T-A3.5 (OAuth CSRF state) + T-A3.6 (logout revocation) |
| #22 | — | Auth fix: T-A3.7 resolved — RBAC is two-tier (user/site_admin) |
| #23 | T-A3.2 | CORS allowlist — no `*`+credentials, preflight cache |
| #24 | T-B1.2 | Per-document report rows with live queue status |
| #25 | T-B2.6 | Report: Epic B queue algorithm + fairness/scalability justification |
| #27 | T-A4.2 / T-A4.3 | Citation persistence + 'Why?' UI display plumbing (AC-A3) |
| #28 | T-A4.4 / T-A3.4 | Provider fallback flag + clean 503 on LLM outage (AC-A5) |
| #29 | T-A1.5 / T-A2.3 / T-A3.1 | Service-map report + baseline verification notes; raised & fixed T-A3.8 (security headers) |
| #30 | — | README aligned with the SE4ML build plan; team update |
| #31 | — | Epic C foundation: forum schema, FEATURE_FORUM gate, frozen moderation/antispam seams, media endpoint, gated nav (FR-C9) |
| #32 | T-C2.3 | Anti-spam: per-user caps, cross-scope burst guard, 50MB media cap (quality) |
| #33 | T-C2.1 / T-C2.2 | Pre-publish moderation — lexicon + one-shot classify on the shared semaphore (quality) |
| #34 | T-C1.4 | Direct messaging — real-time over per-user WS, persisted history |
| #35 | T-C1.1 / T-C1.2 / T-C1.6 | Posts + comments + cold seed + forum UI |
| #36 | T-C2.3 | Fix: limiter got the redis wrapper, not the client — never enforced (caught by live docker smoke) |
| #37 | T-C1.3 / T-C1.5 | Reactions + live notifications + personal-area stats |
| #38 | T-C2.4 | Report: moderation + anti-spam design; Epic C statuses (this PR) |
| #39 | T-D1.1 / T-D1.2 / T-D2.4-CI | CI gates: required queue-stress job + gitleaks secret scan |
| #40 | T-D2.3 (+ D2.1/D2.2 prep) | Real auto-deploy on green + one-shot Azure completion script |
| #41 | T-F1.1 | Observability stack: Collector+Tempo+Prometheus+Grafana on the shared network (AC-F1) |
| #42 | T-F1.2 | OTel SDK + auto-instrumentation + queue trace propagation (CONTRACT-OTEL, AC-F2) |
| #43 | T-F2.2 | Forum telemetry: moderation latency, semaphore contention, abuse rejects |
| #44 | T-F2.1 | Queue telemetry: fairness/scalability/throughput metrics |
| #45 | T-F3.1 | Four provisioned Grafana dashboards (AC-F4) |
| #46 | — | Epic D+F statuses (this PR) |

**State:** Epics A, B, C, **D**, and **F** complete. **Epic D is live** — CI gates
every commit (stress gate + secret scan) and green pushes to `main` auto-deploy to
the course Azure VM over SSH (GHCR pull, Caddy Let's Encrypt HTTPS, UptimeRobot
monitor with a demonstrated down→up); the app is public at
**https://sweng-group-07.eastus.cloudapp.azure.com**. All staff requirements R1–R10
are satisfied; the self-managed Container Apps target (and
`azure-complete-epic-d.sh`) was removed in favour of the instructor VM — see
`backlog/epic-D/STAFF-CI-RECONCILIATION.md`. The real model runs on a serverless
**Modal vLLM** (`LLM_PROVIDER=vllm`, scale-to-zero). Epic E continuous.

### Epic D deploy + vLLM landing (2026-07-11)

| PR | Purpose |
|---|---|
| #64 | Drop the Azure Container Apps target; deploy only to the course VM |
| #65 | Wire the backend to the serverless Modal vLLM (303 follow-redirects + a scale-to-zero cost guardrail) |
| #66 | Raise the nginx `/api/` proxy timeout to 300s for vLLM cold starts |
| #67 | Ship `note.mp3` (DM sound, was 404 in prod) + re-land the R7 `--retry-all-errors` health-check fix |
| #68 | gitignore Azurite emulator runtime files |
