# Epic B — Multi-Document Priority Queue: Algorithm & Fairness/Scalability Justification

Scope: the scheduling algorithm behind Epic B's queue (10 pts, 7 of which are
quality points tied to this write-up per `SE4ML_PRD_B_Document-Queue.md` §3)
and the evidence that it is starvation-free and scales. Feature wiring
(T-B1.x, T-B2.1/.4/.5) and the stress harness itself (T-B3.1) are covered
elsewhere; this section explains and justifies the algorithm they implement
and measured, as built on `main` (PRs #8–#11, #16).

## 1. The algorithm: two-level scheduling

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

### 1.1 Two formulations, two different choices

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

## 2. Established techniques → where they live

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

## 3. No-starvation justification (AC-B2)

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

## 4. Scalability justification (AC-B3)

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

## 5. Stress evidence (T-B3.1)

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

## 6. Reproducing the evidence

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
