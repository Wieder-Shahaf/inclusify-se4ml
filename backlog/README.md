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
