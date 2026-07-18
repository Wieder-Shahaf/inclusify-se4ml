# Inclusify — SE4ML Final Report

| | |
|---|---|
| **Course** | Software Engineering for ML (SE4ML), Technion, Spring 2026 |
| **Team** | Shahaf Wieder · Barak Sharon · Maxim Budnev (group 07) |
| **Baseline** | Inclusify — B.Sc. NLP webapp (LGBTQ-inclusive-language analysis, HE/EN) |
| **This repo** | `inclusify-se4ml` — the SE4ML hardening built *on top of* that baseline |
| **Live deployment** | https://sweng-group-07.eastus.cloudapp.azure.com |
| **Date** | 2026-07-18 (T-E3, FR-E3/AC-E3) |

This report covers, per `SE4ML_PRD_E_Grade-Protection.md` FR-E3:

| Required by FR-E3 | Chapter |
|---|---|
| Service map (local topology + cloud deployment) | **2** |
| Queue algorithm + fairness/scalability justification (**required**, AC-B5) | **3** |
| Moderation + anti-spam design | **4** |
| Security / CORS | **5** |
| Analysis-provider seam (+ the P3 agent-integration note) | **6** |

Chapters 2–4 are the per-epic sections delivered by T-A1.5, T-B2.6 and T-C2.4
(assembled here; provenance in Appendix A). Chapters 5–6 are authored by T-E3.
AC-E3 — "the report contains the required queue justification and the
moderation/anti-spam section" — is satisfied by Chapters 3 and 4.

---

## Chapter 1 — What SE4ML added on top of the baseline

The baseline product is given and immutable: a Next.js + FastAPI webapp that
detects LGBTQphobic, outdated, biased, or pathologizing language in academic
texts (Hebrew + English) using a QLoRA-fine-tuned Qwen2.5-3B served by vLLM.
SE4ML does not re-grade the model; the graded work is the software engineering
layered on top:

- **Epic A — hardened core webapp:** single-entry nginx edge, stateless
  backend that scales with `--scale backend=N`, an Azure-Blob storage port
  (Azurite locally), security/CORS hardening, and citation plumbing on the
  analysis-provider seam.
- **Epic B — parallelization I:** a multi-document priority queue (Arq on
  Redis) with a two-level scheduler — WFQ/round-robin across clients,
  urgent/SJF/aging within a client — stress-proven starvation-free (Chapter 3).
- **Epic C — parallelization II:** an online forum (posts, comments,
  reactions, real-time DMs and notifications) whose every write passes
  pre-publish LLM moderation and layered anti-spam, sharing Epic B's
  concurrency budget (Chapter 4).
- **Epic D — deployment & CI/CD:** a full pipeline on GitHub Actions — tests
  gate everything, images ship to GHCR, an SSH deploy lands them on the
  instructor-provisioned Azure course VM behind Caddy TLS, with an external
  uptime monitor (Chapter 2, §4).
- **Epic E — grade protection:** continuous bug-hunting, proposal-claim
  reconciliation, this report, the demo video, and the pre-deadline freeze.

Two conventions shape every change:

- **Local-first.** Everything above runs and is demonstrable on
  `docker compose` with `LLM_PROVIDER=mock` — no GPU or keys. Cloud is an
  env-var swap, not a rewrite (the deployment in Chapter 2 §4 uses the same
  images and compose topology).
- **Feature-flag UX (NFR-X9).** P2-only features (queue, forum) are gated in
  API and UI by one backend capability check (`GET /api/v1/config`). Flags
  off ⇒ the unchanged baseline product; flags on ⇒ purely additive.

---

## Chapter 2 — Service map: realized topology (T-A1.5)

> Source: `report/epic-A-service-map.md` (T-A1.5, AC-A1/AC-A6), written
> against the then-planned Azure Container Apps target. The cloud mapping
> below is **updated to the topology actually delivered on 2026-07-11**, when
> the staff CI/CD assignment superseded that target with an
> instructor-provisioned course VM (see §4 of this chapter and
> `backlog/epic-D/STAFF-CI-RECONCILIATION.md`). §-references inside this
> chapter refer to its own numbered sections.

### 1. The map

```
                        ┌─────────────────────────────┐
  browser ── :80 ──────▶│  nginx edge (nginx/)        │   the ONLY public entry
                        │  limit_req 20 r/s, burst 40 │   (CONTRACT-TOPO)
                        └──────┬──────────────┬───────┘
              /api/, /auth, /users,           │  / (everything else)
              /health, /docs                  ▼
                        ┌──────▼───────┐  ┌───────────────┐
                        │ backend ×N   │  │ frontend      │
                        │ FastAPI :8000│  │ Next.js :3000 │
                        │ (stateless)  │  └───────────────┘
                        └┬────┬────┬───┘
        ┌────────────────┘    │    └───────────┬──────────────┐
        ▼                     ▼                ▼              ▼
  ┌───────────┐        ┌───────────┐    ┌────────────┐  ┌──────────────────┐
  │ postgres  │        │ redis     │    │ azurite    │  │ vLLM (remote)    │
  │ :5432     │        │ :6379     │    │ blob :10000│  │ Modal serverless │
  └───────────┘        └───────────┘    └────────────┘  └──────────────────┘
        ▲                     ▲                ▲
        └───────── worker ×M (Arq, same image as backend) ─────── Epic B
```

| Service | Compose profile | Local port exposure | Cloud (as deployed, 2026-07-11) |
|---|---|---|---|
| nginx | dev + prod | **:80 published** — single public entry | kept as the internal edge behind Caddy on the course VM (Decision A1.1 held) |
| backend | dev + prod | `expose: 8000` only — **no published port**; reachable only via the edge | same GHCR image (`ghcr.io/wieder-shahaf/inclusify-backend`, `latest` + git-SHA tags) on the VM |
| worker | dev + prod | none | same backend image, Arq entrypoint, on the VM |
| frontend | dev + prod | :3000 published for dev/OAuth convenience; also served at :80 via the edge | GHCR `-vm` image baked with the public `NEXT_PUBLIC_API_URL` (same-origin behind the edge) |
| postgres | **dev only** | :5432 (dev convenience) | postgres:16 container on the VM, volume-backed, `restart: unless-stopped` |
| redis | **dev only** | :6379 (dev convenience) | redis:7 container on the VM, `restart: unless-stopped` |
| azurite | **dev only** | :10000 (dev convenience) | Azurite container on the VM behind the storage port; real Azure Blob remains the same one-connection-string swap (AC-A6) |
| vLLM | not in compose | `LLM_PROVIDER=mock` needs no model at all | **serverless Modal vLLM** (Qwen2.5-3B + inclusify LoRA in one process, scale-to-zero), public HTTPS + bearer key via `VLLM_URL`/`VLLM_API_KEY` |
| caddy | VM only | — | the only service publishing ports on the VM (80/443): Let's Encrypt TLS, HTTP→HTTPS |

### 2. How the AC-A1 properties are realized

- **Single public entry.** The backend publishes no host port (`expose` only);
  every API path (`/api/`, `/auth`, `/users`, `/health`, `/docs`) reaches it
  exclusively through nginx. The frontend keeps :3000 published as a
  deliberate dev/OAuth convenience — only the *scaled* backend tier is
  edge-only.
- **Stateless backend × N.** `docker compose up --scale backend=N` works
  because nginx re-resolves the `backend` service name per request through
  Docker's embedded DNS (`resolver 127.0.0.11`, variable `proxy_pass`),
  round-robining across all N replica IPs instead of pinning the first IP at
  boot. All state lives in postgres/redis/blob; JWTs make auth
  replica-agnostic, and the rate limiter (T-A3.3) is Redis-backed so limits
  hold across replicas.
- **Internal services private (prod).** The prod profile simply omits the
  published data-service ports; on the VM, postgres/redis/azurite run as
  private containers on the compose network and **only caddy publishes
  ports** — nothing internal is reachable from outside. The dev profile
  publishes their ports for tooling convenience only.
- **Storage behind a port (AC-A6).** `backend/app/core/blob_storage.py`
  (CONTRACT-BLOB) is the storage seam: Azurite locally and on the VM; managed
  Azure Blob is the same swap — one connection-string env var, no code change.
- **Analysis provider seam.** The model tier is remote (vLLM over HTTP) behind
  `LLM_PROVIDER` (CONTRACT-AGENT): `vllm` → HybridDetector→vLLM, `mock` →
  MockLLM for local dev/tests. The P3 audit-agent slots in behind the
  same seam without topology change (Chapter 6).

### 3. Decision A1.1 — nginx under a platform ingress

**Decision: keep nginx as an explicit internal edge in both environments**,
rather than relying on the platform ingress alone (recorded in
`nginx/nginx.conf` header).

Rationale:
- **Local/cloud parity.** The graded, locally-demonstrable topology (`--scale
  backend=3` behind one entry, AC-A1) is identical to what ships; deployment
  becomes an env swap, not a topology change.
- **Portable coarse rate limit.** `limit_req` (20 r/s + burst 40 per client
  IP) is a first line of defense that travels with the stack; the
  authoritative cross-replica limiter is the Redis one (T-A3.3, NFR-X3).
- **One-line routing evidence.** The upstream split (API paths → backend,
  everything else → frontend) is inspectable in `nginx/nginx.conf` instead of
  spread across platform ingress rules.

Cost accepted: one extra hop and container. **As shipped, the decision held
verbatim:** on the course VM the platform-ingress role is played by Caddy
(TLS termination on 80/443) with nginx kept as the internal edge behind it —
the deploy reused the local topology unchanged, plus one Caddyfile.

### 4. As deployed — the course VM and the CI/CD pipeline (Epic D)

The staff CI/CD assignment (authoritative, 2026-07) replaced the PRD-era
self-managed Azure Container Apps + T4 GPU VM plan with **one
instructor-provisioned Azure VM per group** (ports 22/80/443 only, a
least-privilege `deploy` user, key-only SSH). Delivered 2026-07-11; all staff
requirements R1–R10 are satisfied — the full requirement map lives in
`backlog/epic-D/STAFF-CI-RECONCILIATION.md`. Public URL:
**https://sweng-group-07.eastus.cloudapp.azure.com**.

- **CI on every push and PR** (`.github/workflows/ci.yml`): backend
  ruff + pytest, frontend eslint + `tsc --noEmit` + jest, repo-structure
  sanity, a `.env`-commit guard, a gitleaks full-history secret scan, and the
  **required queue stress test** as a blocking job. Any failing stage turns
  the whole run red (no `continue-on-error`); PR runs never deploy.
- **Deploy on green main** (`.github/workflows/deploy.yml`): build and push
  both images to GHCR (`latest` + short-SHA tags, R3/R4) → SSH as `deploy`
  to the VM, sync compose/Caddyfile/nginx/db files, `docker compose pull &&
  up -d` — the VM never builds (R5) — then a `curl --fail --retry-all-errors`
  health check against `https://<fqdn>/health` (R7).
- **TLS & availability:** Caddy auto-issues/renews Let's Encrypt certificates
  and redirects HTTP→HTTPS (R10). An external UptimeRobot monitor polls
  `/health` every 5 minutes with alerting; a down→up incident was staged and
  recorded (R9).
- **Model tier:** the real model runs on a **serverless Modal vLLM**
  (`LLM_PROVIDER=vllm`, scale-to-zero). The first request after idle rides a
  ~2–3-minute GPU cold start, so nginx's `/api/` read timeout is raised to
  300 s to avoid edge 504s during warm-up.
- **Secrets:** SSH key as an Actions secret, host/flags as variables; app
  secrets (JWT, DB password) are generated on the VM and live only in its
  `.env` — never in the repo, images, or logs (R6; see Chapter 5 §5.6).

---

## Chapter 3 — Multi-document priority queue: algorithm & fairness/scalability justification (T-B2.6, AC-B5)

> Source: `report/epic-B-queue.md` (T-B2.6) — the write-up required by
> `SE4ML_PRD_B_Document-Queue.md` §9 (AC-B5), included in full.
> §-references inside this chapter refer to its own numbered sections.
> Scope: the scheduling algorithm behind Epic B's queue (10 pts, 7 of which
> are quality points tied to this write-up per PRD-B §3) and the evidence
> that it is starvation-free and scales. Feature wiring (T-B1.x,
> T-B2.1/.4/.5) and the stress harness itself (T-B3.1) are covered by their
> own tasks; this section explains and justifies the algorithm they
> implement and measured, as built on `main` (PRs #8–#11, #16).

### 1. The algorithm: two-level scheduling

The queue uses a **two-level scheduler**, split across two modules:

- **Outer level — fair-share client selection.**
  `backend/app/modules/queue/dispatcher.py::dispatch_round()` runs
  **weighted-fair-queueing (WFQ) with equal weights**, which reduces to
  **round-robin over clients**: each round iterates the set of clients with
  pending work (`queue:clients`, a Redis `SET`) and dispatches **at most one
  job per client**, via `ZPOPMIN` on that client's queue. A client with an
  empty queue drops out of the rotation and rejoins on its next enqueue.
- **Inner level — intra-client priority.**
  `backend/app/modules/queue/scheduler.py::score()` orders jobs *within* the
  client picked by the outer level: **urgent first**, then **shortest-job-first
  (SJF) by document length**, with **aging** so a long-waiting job is
  eventually promoted regardless of length or urgency.
- **Concurrency bound (orthogonal to ordering).**
  `backend/app/modules/queue/semaphore.py` caps concurrent model calls
  (`QUEUE_MAX_CONCURRENT`, default 16) independent of queue order — it
  throttles *execution*, not *dispatch*.

#### 1.1 Two formulations, two different choices

The PRD (§7.3) poses two separate "single vs. two-level" questions, and the
implementation answers each one differently:

**(a) Outer structure: two-level (WFQ + per-client policy) over a single
global score across all jobs.** A single global priority queue spanning
every client — even one whose score already includes an urgent/SJF/age
term — makes fairness an *emergent property of tuned weights*: a client with
many jobs simply contributes more entries near the head of a global
min-heap, and no weight choice guarantees a bound on another client's wait
that is independent of that backlog's size. Splitting into a **per-client
queue + round-robin dispatcher** makes fairness **structural** instead:
each client gets exactly one dispatch slot per round by construction, so one
client's backlog size cannot enter the wait-time bound for another (§3
below). It also keeps intra-client policy swappable — a client (or, in
Epic C, forum moderation) could use a different inner ordering without
touching the fairness mechanism.

**(b) Inner ordering: single composite score over explicit sequential tiers.**
Having chosen a two-level split, the PRD still allows the *intra-client*
step to be either explicit tiers (compare urgent, then compare length, then
compare age, as three separate comparisons) or one composite score. The
implementation picked the **composite score**, stated in `scheduler.py`'s
own docstring:

```
score = doc_length·W_LEN − age_seconds·W_AGE − (URGENT_BONUS if urgent)
```

lower score dispatches sooner, and is used directly as the `ZADD` value for
`ZPOPMIN`. Rationale (from the module docstring): one `ZADD` + one `ZPOPMIN`
per client, no secondary in-process sort, and aging composes as a plain
linear term rather than a third comparison level. `URGENT_BONUS = 1000.0` is
a large constant offset — effectively a tier, since no realistic
length/age combination overturns it — while `W_LEN`/`W_AGE` are tunable
per-workload weights (defaults: ~50 KB of extra length is overtaken by
~490s of extra wait).

### 2. Established techniques → where they live

| Technique | Role | Code | Mechanism |
|---|---|---|---|
| **Weighted Fair Queueing / round-robin** | Outer, inter-client fairness (anti-starvation core) | `dispatcher.py::dispatch_round()` | One `ZPOPMIN` per client per round over `queue:clients` (Redis `SET`); equal weights ⇒ round-robin |
| **SJF (shortest-job-first)** | Inner, intra-client ordering | `scheduler.py::score()` | `doc_length · W_LEN` term — shorter docs get a lower (sooner) score |
| **Aging** | Inner, SJF-starvation fix | `scheduler.py::score()` + `reprioritize_client()` | `− age_seconds · W_AGE` term, recomputed every dispatch round so wait time keeps lowering the score |
| **Urgent tier** | Inner, priority override | `scheduler.py::URGENT_BONUS`, `scheduling_index.py::URGENT_OFFSET` | Constant score offset applied at enqueue (`URGENT_OFFSET`) and reaffirmed on every rescore (`URGENT_BONUS`) |
| **Concurrency semaphore** | Bounds parallel model calls | `semaphore.py::model_call_slot()` | `asyncio.Semaphore(QUEUE_MAX_CONCURRENT)`, shared by Epic B analysis and Epic C moderation (`CONTRACT-SEM`) |
| **Durable, idempotent job lifecycle** | Scalability/durability substrate | `worker.py::process_job`, `enqueue_for_processing` | Arq (Redis-backed) job queue; `queued→running→done|failed`; terminal-state check makes redelivery a no-op; `_job_id=str(job_id)` makes re-enqueue during the queued→picked-up race a dedup, not a duplicate |

The Redis layout itself (`scheduling_index.py`) is intentionally thin: one
`SET` of active client ids and one `ZSET` per client, rebuildable from
Postgres (`analysis_jobs WHERE status='queued'`) if Redis is lost — Postgres
stays the source of truth for status/results, Redis is a disposable
scheduling index.

### 3. No-starvation justification (AC-B2)

Round-robin's fairness bound is a structural property, not a tuned one:
because `dispatch_round()` dispatches **one job per active client per
round**, a client's wait for its *n*-th pending job is bounded by
`n × (number of active clients) × round_interval` — a function of *that
client's own queue depth* and the *number of concurrently active clients*,
and **not of any other single client's backlog size**. A client with 1 job
queued behind a client with 100 gets serviced in the very next round it
participates in, whether the other client has 100 or 100,000 jobs pending.

Aging is the second, independent safety net: `reprioritize_client()` re-runs
`score()` every round, so a job's score keeps falling the longer it waits
inside its own client's queue — the standard fix for SJF's failure mode
(a steady stream of short jobs indefinitely deferring a long one). Because
aging operates *inside* a client's ZSET, it composes with — rather than
fights — the outer round-robin: a client's own backlog can never starve one
of its own jobs forever, and no client can starve another's job at all,
since the outer level never lets a job's ordering depend on a different
client's queue contents.

### 4. Scalability justification (AC-B3)

- **Stateless dispatch rounds.** Each round is a fresh Redis read
  (`SMEMBERS` + per-client `ZPOPMIN`) with no accumulated in-process state,
  so dispatch work is trivially horizontally repeatable.
- **Worker pool scaling.** Workers are plain Arq processes
  (`arq app.modules.queue.worker.WorkerSettings`); `docker compose --scale
  worker=N` adds throughput without code changes, and Arq's own durability
  (Redis-persisted jobs, redelivery on restart) satisfies NFR-B4.
- **Bounded model concurrency, decoupled from worker count.**
  `QUEUE_MAX_CONCURRENT` caps concurrent model calls **per process**
  (`semaphore.py`). This is documented as a `ponytail` shortcut with a named
  ceiling: with `--scale worker=N` the *effective* global bound is `N ×
  QUEUE_MAX_CONCURRENT`, so the per-process size must be chosen with replica
  count in mind; a Redis-based distributed semaphore is the upgrade path if a
  hard global cap across replicas is ever required.
- **Honest tradeoff — the dispatcher is not a singleton.** `dispatcher.py`'s
  own docstring states the ideal is a *single* dispatcher instance, so
  "exactly one job per client per round" holds globally. Instead,
  `run_dispatcher()` is started from **every** Arq worker replica's
  `on_startup` (`worker.py::_startup`) — because a worker replica existing is
  the precondition for jobs needing dispatching, and it avoids running a
  separate always-on process. With `--scale worker=M` this yields **M
  concurrent round-robin loops** polling the same Redis state, which weakens
  the guarantee to "one job per client per round, per loop" rather than one
  globally. This is safe — `ZPOPMIN` is atomic, and Arq dedups deliveries by
  `_job_id` so no job runs twice — but it is an approximation, not the exact
  bound in §3, once `M > 1`. The documented upgrade path is a single
  leader-elected dispatcher loop, deferred because course-project scale
  doesn't load-bear the extra precision.

### 5. Stress evidence (T-B3.1)

`backend/loadtests/locustfile_queue_stress.py` submits 69 documents across 9
concurrent clients (a 40-doc heavy client, a 2-doc light client, an urgent
job submitted after 8 already-queued non-urgent siblings, plus 6 filler
clients × 3 docs) against `POST /api/v1/ingestion/upload/batch`, with
`LLM_PROVIDER=mock` + `MOCK_LLM_DELAY_MS=1500`, and hard-asserts: (a) the
light client's max wait stays under a bound that does not depend on the
heavy backlog's size, and drains while ≤50% of the heavy client's docs have
finished; (b) the urgent job's Arq `enqueue_time` precedes all of its
still-preemptable non-urgent siblings'; (c) doubling workers beats the prior
run's throughput by a ≥1.15× margin; (d) every job reaches `done` (none
stuck, none `failed`).

| PR | Dispatcher under test | Workers | Docs | Elapsed | Throughput | Light max wait (bound 15s) | Heavy done before light drains | Urgent-first evidence |
|---|---|---|---|---|---|---|---|---|
| #14 | harness-owned pump (nothing in the app called `run_dispatcher()` yet) | 1 | 69 | 25.25s | 2.73 docs/s | 3.84s | 2/40 | dispatched at round-1 position #8 |
| #14 | harness-owned pump | 2 | 69 | 15.58s | 4.43 docs/s (1.62× run 1) | 2.07s | 1/40 | dispatched at position #3 |
| #17 (authoritative) | shipped dispatcher, started from every worker's `on_startup` (#16) | 1 | 69 | 26.30s | 2.62 docs/s | 4.36s | 1/40 | enqueued 08:15:23.419Z, ~618ms ahead of earliest preemptable sibling (08:15:24.037Z) |
| #17 (authoritative) | shipped dispatcher | 2 | 69 | 22.67s | 3.04 docs/s (1.16× run 1) | 2.56s | 1/40 | enqueued 08:15:59.105Z, ~78ms ahead of earliest preemptable sibling (08:15:59.183Z) |

All four assertions passed in both PR #14 runs and both PR #17 runs.

**Which run is authoritative, and why.** PR #14's numbers exercised the
*algorithm* — its own harness ran `dispatch_round()` directly because
nothing in the app called `run_dispatcher()` yet (a bug PR #14 found and
reported: jobs sat `queued` forever). PR #17 reruns the same scenario after
PR #16 wired `run_dispatcher()` into every worker's `on_startup`, so it
exercises the shipped production path end-to-end and is the number that
speaks to the system as deployed.

**Honest caveats:**
- **PR #17's scaling margin was tight.** Worker=2 measured 3.04 docs/s
  against a required floor of `2.62 × 1.15 = 3.01` docs/s — roughly a 1%
  pass margin, not the more comfortable 1.62× seen in #14's runs. The PR
  body flags this directly and attributes it to run-to-run Docker Desktop
  timing variance rather than a queue defect, citing an earlier throwaway
  run that measured 4.15 vs. a 2.70 baseline (1.54×) under the same code.
  Docker Desktop's VM scheduling is not a controlled benchmarking
  environment; throughput figures here should be read as "scaling holds,"
  not as precise multipliers.
- **Urgent-first margins shrank too** (#14: several dispatch positions;
  #17: 618ms then 78ms) because #17 asserts against real wall-clock Arq
  `enqueue_time` under a live, continuously-running dispatcher instead of a
  test-controlled pump — the harness explicitly excludes siblings that were
  dispatched before the urgent job could even exist (a live-dispatcher race,
  not a fairness miss), and both runs still had zero exclusions.
- A second bug PR #14 found (duplicate re-dispatch of in-flight jobs, since
  a popped-but-not-yet-picked-up job was re-`ZADD`ed by the next round) is
  fixed on `main` via `_job_id=str(job_id)` in
  `worker.py::enqueue_for_processing`, giving Arq native dedup; PR #17's
  numbers are measured against that fix.

### 6. Reproducing the evidence

From `backend/`, against the compose dev stack (`LLM_PROVIDER=mock`,
`MOCK_LLM_DELAY_MS=1500` in `backend/.env`):

```bash
cd backend
python loadtests/locustfile_queue_stress.py --label worker=1

# Scale workers, rerun with the throughput printed by run 1 (AC-B3):
docker compose --profile dev up -d --scale worker=2
python loadtests/locustfile_queue_stress.py --label worker=2 \
       --baseline-throughput <docs/s from run 1>
```

Defaults target the compose dev stack from the host (nginx edge at
`http://localhost`, published Postgres/Redis ports); override with
`--host` / `--pg-*` / `--redis-url`. The dispatcher must already be running
(every Arq worker replica starts one on `on_startup`) — the harness only
submits jobs and observes. See `backend/loadtests/README.md` for the full
flag reference.

---

## Chapter 4 — Forum moderation & anti-spam: design justification (T-C2.4)

> Source: `report/epic-C-moderation-antispam.md` (T-C2.4), included in full.
> Scope: the two quality-point buckets of Epic C (5 pts per
> `SE4ML_PRD_C_Forum-Moderation.md` §3) — **pre-publish harmful-content
> detection** (T-C2.1/T-C2.2) and **anti-spam / overload protection**
> (T-C2.3) — as built on `main` (PRs #31–#35). The forum features they guard
> (posts/comments/DMs/reactions/notifications) are covered by their own
> tasks; this section explains and justifies the protection design and its
> explicit tie to the parallel-programming infrastructure shared with Epic B.

### 1. Pre-publish moderation (FR-C7, AC-C3)

**Every write is scanned before it exists.** All three write paths — post,
comment, DM — call one seam, `forum/moderation.moderate_or_raise(text)`,
*before* any row is inserted or media stored. Harmful content is rejected with
`422 {code: moderation_blocked, reason}`; nothing to roll back, nothing ever
visible to other clients.

**The verdict is a fast two-rung ladder, not the full analysis loop:**

1. **Lexicon check — zero model cost.** A small curated HE/EN denylist of
   unambiguous harmful terms (plus a deterministic `[HARMFUL-FIXTURE]` marker
   for tests and demos) is matched by lowercase substring. A hit rejects
   immediately — no GPU call, no semaphore acquisition, sub-millisecond. The
   rejection reason names the category and never echoes the slur.
2. **Single-shot provider `classify` — one bounded model call.** Text that
   passes the lexicon gets exactly one `classify(text) → harmful|ok` call on
   the analysis-provider seam (CONTRACT-AGENT). Locally/CI this is
   `MockLLMProvider.classify` — deterministic verdicts, honoring
   `MOCK_LLM_DELAY_MS` so concurrency tests exercise real interleaving. In
   cloud (`LLM_PROVIDER=vllm`) it is `HybridDetector.classify`, one
   chat-completion call. This is deliberately *not* the full per-sentence
   analysis pipeline: moderation latency sits on the user's submit button, so
   the check is one call, not N.

**Q2 posture (PRD-C §14) — resolved: base Qwen2.5-3B, not the LoRA.** The
per-message check runs on the **base** `Qwen/Qwen2.5-3B-Instruct` model, not
the fine-tuned `inclusify` LoRA. vLLM serves both from one process
(`--enable-lora` exposes both model IDs), so `classify` selects the base model
by name (`VLLM_BASE_MODEL_NAME`) while document analysis keeps the LoRA — no
extra server, no second GPU. This is deliberate: the LoRA is fine-tuned for
structured span-level detection and skews a binary safety verdict, whereas the
base instruct model handles a yes/no moderation prompt well. The classifier is
few-shot prompted (HE/EN examples) and fails **open** — on breaker-open,
timeout, or any model error it returns `ok`, so a model outage (e.g. a Modal
cold start) degrades moderation to the lexicon instead of blocking every forum
write (NFR-X6). A live battery (17/17: subtle harm caught, benign passed, and
report/quote/criticize-the-harm cases correctly allowed) validates the prompt;
`test_vllm_integration.py::TestForumModeration` re-runs it against a live
endpoint. The P3 audit agent can still replace this behind the same `classify`
seam with no write-path changes.

### 2. Moderation shares Epic B's concurrency infrastructure (NFR-C2, AC-C5)

This is the staff's explicit framing — moderation as *parallel programming*
shared with the document queue — and it is literal in the code:

- The one model call runs inside `async with model_call_slot()` — **the same
  semaphore** (CONTRACT-SEM, `QUEUE_MAX_CONCURRENT`, sized to the GPU's
  `--max-num-seqs`) that Epic B's queue workers acquire for document analysis.
  One shared budget means the GPU is never oversubscribed and neither workload
  can starve the other: a moderation burst waits its turn behind in-flight
  analysis calls and vice versa, instead of stacking unbounded concurrent
  requests onto vLLM.
- Moderation is fully async: while one request waits on a classify slot, the
  event loop serves other forum traffic — the forum stays responsive under
  load (NFR-C2).
- **Evidence (AC-C5):** `test_forum_moderation.py` runs 8 concurrent
  moderations interleaved with 4 concurrent queue-style model calls under
  `QUEUE_MAX_CONCURRENT=2` with an artificial 30 ms model delay, behind a 5 s
  deadline. Assertions: peak in-semaphore concurrency is exactly the bound
  (2), all queue-side calls complete (no starvation), all 12 tasks finish (no
  deadlock).

The lexicon rung doubles as a load-shedding layer for this shared budget: the
most common abusive content is rejected before it ever competes with the
document queue for a model slot.

### 3. Anti-spam & overload protection (FR-C8, NFR-C3, AC-C4)

One seam, `forum/antispam.check_forum_limits(request, user_id, scope,
media_size)`, runs first on every write path (before moderation — cheapest
checks shed load earliest). Three layers, all reusing Epic A's Redis rate
limiter (CONTRACT-RL) rather than new counting machinery:

1. **Media size cap (413).** `media_size > 50 MB` rejects locally, before any
   Redis or storage round-trip. Deliberately **not fail-open**: a Redis outage
   must not let oversized uploads flood blob storage or the DB.
2. **Per-scope per-user cap (429 + Retry-After).** `ratelimit:forum:{post|comment|dm}:{user}`,
   default 10 writes/minute per kind — a user at the post cap can still DM.
3. **Burst-flood guard (429).** A second, tighter cross-scope window —
   `ratelimit:forum:burst:{user}`, default 20 writes/10 s — so the PRD's
   "1000 messages" flood is cut off within the first seconds even when spread
   across posts, comments, and DMs.

The Redis counters are **cross-replica** (the same limiter that survives
`--scale backend=N` in Epic A), and fail open on Redis outage by design —
rate limiting is defense-in-depth, and a cache blip must not lock every user
out; the non-negotiable cap (media size) does not depend on Redis at all.

**Server health under abuse (NFR-C3):** floods terminate at the first Redis
INCR (one O(1) round-trip per rejected request — no DB, no model, no
storage); oversized uploads terminate at an integer comparison. The expensive
resources (Postgres, blob storage, the shared GPU budget) sit behind all
three layers.

**Evidence (AC-C4):** `test_forum_antispam.py` — over-cap 429 with
Retry-After; cross-scope burst trip; 413 over the media cap including with
Redis down (hard-fail proven); fail-open rate checks without Redis; per-scope
key isolation.

### 4. Defense-in-depth summary (write-path order)

```
client → 413 media cap (local, hard)
       → 429 per-scope cap (Redis, fail-open)
       → 429 burst guard  (Redis, fail-open)
       → 422 lexicon      (local, no model call)
       → 422 classify     (one model call, shared semaphore w/ Epic B queue)
       → persist + notify (Postgres / blob / per-user WS)
```

Cheapest checks first; each layer protects everything to its right; the only
model-priced step shares its budget with the document queue instead of
competing with it.

---

## Chapter 5 — Security & CORS (T-E3; Epic A Story A-S4 + baseline verification)

Security work split into two kinds: **verifying** what the baseline already
did right (tagged `[BASELINE]`, T-A2.1/T-A3.1 — verification that also
*found and fixed* gaps), and **adding** what was missing (tagged `[GAP]`,
T-A3.2/T-A3.3 + deployment hygiene). Layer by layer:

### 5.1 Identity & sessions (verified — and two gaps fixed)

FastAPI-Users provides the auth substrate: **Argon2** password hashing, JWT
access tokens, refresh tokens stored server-side in **Redis** (revocable),
and Google OAuth. The T-A2.1 verification confirmed these live — and raised
two real gaps, both fixed in PR #21:

- **OAuth CSRF `state` (T-A3.5):** the Google OAuth flow now carries and
  verifies the `state` parameter, closing login-CSRF.
- **Logout revocation (T-A3.6):** logout adds the token to a Redis denylist,
  so a stolen-but-logged-out token no longer works until natural expiry.

JWTs also serve the scaling story: auth is replica-agnostic, so
`--scale backend=N` needs no sticky sessions (Chapter 2 §2).

### 5.2 Input layer (verified)

Every DB query in `backend/app/db/repository.py` and
`backend/app/modules/admin/queries.py` uses asyncpg `$n` **parameterized
placeholders** — no string-built SQL anywhere. Every route body/query is a
**Pydantic v2** model, so type/shape validation happens at the trust boundary
before any handler logic (T-A3.1). Upload paths add their own guards: Docling
extraction fails fast on empty output, and forum media is size-capped before
any storage round-trip (Chapter 4 §3).

### 5.3 CORS (T-A3.2, AC-A4/NFR-X2)

`backend/app/main.py` configures an **explicit allowlist** with a structural
fail-safe rather than a documented convention:

- Origins come from `ALLOWED_ORIGINS` (comma-separated, per-environment).
  Because `allow_credentials=True`, a `*` origin must never reach
  `CORSMiddleware` — so `_resolve_allowed_origins()` **strips `*` loudly**
  (warning log) and falls back to explicit local-dev origins if the env is
  empty or wildcard-only. Misconfiguration degrades safely instead of
  becoming "any site can read authenticated responses".
- Methods and headers are enumerated exactly (`GET/POST/PUT/PATCH/DELETE/
  OPTIONS`; `Authorization`, `Content-Type`) — no `"*"` anywhere.
- `max_age=600` caches preflights, halving the OPTIONS round-trips on
  chatty pages.
- Behind the nginx edge (and Caddy on the VM), frontend and API share one
  origin, so the production path needs no CORS at all — the allowlist covers
  the dev split (`:3000` → `:8000`) and any explicitly configured extra
  origin.

### 5.4 Rate limiting & abuse (T-A3.3, CONTRACT-RL, NFR-X3)

Two lines of defense with different jobs:

- **Edge:** nginx `limit_req` — 20 r/s with burst 40 per client IP — cheap,
  travels with the stack, absorbs dumb floods before they reach Python.
- **Authoritative:** `backend/app/core/ratelimit.py`, a **Redis fixed-window
  limiter** (one `INCR` + TTL per check) returning **429 with
  `Retry-After`**. Being Redis-backed makes it correct across replicas —
  the baseline's in-memory feedback limiter was replaced because per-process
  counters silently multiply the real limit under `--scale backend=N`.
  Fixed-window is a deliberate, documented simplification (boundary bursts
  possible; sliding-window ZSET is the named upgrade path if edge bursts
  ever matter).
- The forum's three-layer anti-spam (per-scope caps, burst guard, media cap)
  composes on this same primitive — see Chapter 4 §3 for the fail-open vs.
  hard-fail reasoning per layer.

### 5.5 Failure containment (T-A3.4, AC-A5)

The remote model is the least reliable dependency, so it is fenced:
`circuit_breaker.py` (`vllm_breaker`) wraps every vLLM call. Verification
found the dangerous variant of "handling" this: breaker-open used to return
a **silent 200 with zero issues** — a false negative persisted as a clean
run. Fixed in PR #28: no LLM success now yields an honest **503 + UI
banner** (or, when `ANALYSIS_FALLBACK_TO_HYBRID` is on, an instant fallback
to the default provider) — never a fabricated "no issues found". Security
headers ride on every API response (`X-Content-Type-Options: nosniff`,
`X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`
— T-A3.8, raised by the T-A3.1 audit); HSTS deliberately lives at the TLS
terminator (Caddy), not the plain-HTTP local API.

### 5.6 Privacy & deployment hygiene (Epic D, R6/R10)

- **Private mode:** when a user analyzes with `private_mode=true`, the run is
  fully in-memory — enforced by `db/schema.sql` column defaults and
  constraints, not just app code, so a future code path can't accidentally
  persist a private run.
- **Secrets:** never in the repo — CI runs a **gitleaks full-history scan**
  plus a `.env`-commit guard on every push. Deploy credentials are a
  GitHub-Actions secret (SSH key) targeting a **least-privilege, key-only
  `deploy` user**; app secrets (JWT, DB password) are generated on the VM
  and exist only in its local `.env`.
- **Surface:** the VM exposes 22/80/443 only; Caddy is the sole
  port-publishing container, terminating **Let's Encrypt TLS** with
  HTTP→HTTPS redirect (Chapter 2 §4).

---

## Chapter 6 — The analysis-provider seam & the agent-integration note (T-E3; CONTRACT-AGENT)

FR-E3's last required item: document the seam through which analysis (and
moderation) providers are swapped, and state clearly where the
`inclusify-audit-agent` stands relative to SE4ML.

### 6.1 The seam (T-A4.1, CONTRACT-AGENT — frozen 2026-07-02, PR #4)

`backend/app/modules/analysis/provider.py` defines the one Protocol every
provider implements:

```python
class AnalysisProvider(Protocol):
    async def analyze(text, language="auto", chunks=None)
        -> tuple[list[Issue], analysis_mode, CallMetrics]
```

`LLM_PROVIDER` selects the implementation — **config, not code**:

- `vllm` (default, and the deployed value): `HybridDetector` → remote vLLM
  over HTTP (the serverless Modal endpoint; Qwen2.5-3B + the inclusify LoRA
  in one process).
- `mock`: `MockLLMProvider` — deterministic HE/EN fixtures, no GPU or keys,
  honoring `MOCK_LLM_DELAY_MS` for artificial per-call latency. This is what
  the graded concurrency evidence runs on (queue stress, Chapter 3 §5;
  moderation interleaving, Chapter 4 §2) — exactly the staff's "mock LLM
  with delay" suggestion.

Moderation rides the same seam via a second, optional method:
`classify(text) → "harmful"|"ok"`. It is deliberately **not** part of the
Protocol — the moderation seam probes for it with `getattr` and degrades to
lexicon-only if a provider lacks it — so a future provider without a
classifier is still a valid analysis provider.

Resilience around the seam: if the configured provider raises, the router
falls back to `HybridDetector` instantly (`ANALYSIS_FALLBACK_TO_HYBRID`,
default on; flag off ⇒ clean 503, never a crash — T-A4.4, PR #28).

### 6.2 Citation plumbing — delivered and waiting for the agent (T-A4.2/T-A4.3, AC-A3)

The proposal's "cited analysis" is fully plumbed end-to-end (PR #27):

- `Issue.citation {name, url, publisher}` on the provider seam;
- citations resolved into `guideline_sources` (get-or-create, cached per
  run) and linked via `suggestions.source_id`;
- read back through `get_run_details` and rendered in the "Why?" side panel,
  result cards, and history rows (HE/EN) — including an explicit
  **"Unverified — no citation"** state.

Both current providers supply no citations, **by design**: a hard-coded
GLAAD reference the baseline faked onto every finding was removed as
dishonest. The empty `guideline_sources` / `glossary_terms` rows and the
`source_id` linkage are the agent's slot to fill.

### 6.3 The P3 note (scope boundary)

The `inclusify-audit-agent` — a LangGraph agent exposing
`run_audit`/`classify_span`, planned as an HTTP sidecar with RAG over
guideline sources — is a **separate P3 deliverable, outside SE4ML scope**.
What SE4ML grades is the *seam* documented above, and it is agent-ready by
construction: the agent arrives as one more `AnalysisProvider` (an HTTP
client to the sidecar) selected by `LLM_PROVIDER=agent` — no topology
change (Chapter 2 §2), no write-path change for moderation (Chapter 4 §1),
and a citation pipeline already rendering whatever it returns (§6.2).

---

## Appendix A — Provenance & evidence

| Chapter | Source | Task (PRs) |
|---|---|---|
| 2 (§1–3) | `report/epic-A-service-map.md`, cloud column reconciled to the delivered VM topology | T-A1.5 (#29); topology T-A1.1–T-A1.4 (#3, #5, #6) |
| 2 (§4) | `backlog/epic-D/STAFF-CI-RECONCILIATION.md` (staff R1–R10 map) | T-D1.x/T-D2.x (#39, #64–#67) |
| 3 | `report/epic-B-queue.md` (verbatim) | T-B2.6 (#25); algorithm #8–#11, #16; stress #14, #17 |
| 4 | `report/epic-C-moderation-antispam.md` (verbatim) | T-C2.4 (#38, #83); moderation/anti-spam #31–#35 |
| 5 | authored by T-E3 from the delivered code + task briefs | T-A2.1/T-A3.x (#19, #21, #23, #28, #29), Epic D R6/R10 |
| 6 | authored by T-E3 from `provider.py` + task briefs | T-A4.1–T-A4.4 (#4, #27, #28) |

Reproducible evidence lives in the repo: the queue stress harness
(`backend/loadtests/`, run instructions in Chapter 3 §6), the concurrency
and protection test suites (`backend/tests/test_forum_moderation.py`,
`test_forum_antispam.py`), the CI/deploy workflows
(`.github/workflows/ci.yml`, `deploy.yml`), and the live deployment at
https://sweng-group-07.eastus.cloudapp.azure.com.
