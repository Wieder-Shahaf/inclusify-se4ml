# Epic C — Forum Moderation & Anti-Spam: Design Justification (T-C2.4)

Scope: the two quality-point buckets of Epic C (5 pts per `SE4ML_PRD_C_Forum-Moderation.md`
§3) — **pre-publish harmful-content detection** (T-C2.1/T-C2.2) and **anti-spam /
overload protection** (T-C2.3) — as built on `main` (PRs #31–#35). The forum
features they guard (posts/comments/DMs/reactions/notifications) are covered by
their own tasks; this section explains and justifies the protection design and
its explicit tie to the parallel-programming infrastructure shared with Epic B.

## 1. Pre-publish moderation (FR-C7, AC-C3)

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
   `MOCK_LLM_DELAY_MS` so concurrency tests exercise real interleaving. This
   is deliberately *not* the full per-sentence analysis pipeline: moderation
   latency sits on the user's submit button, so the check is one call, not N.

**Q2 posture (PRD-C §14).** Whether cloud moderation uses the full Qwen-3B or
a lighter classifier is a pending staff decision. The design isolates that
choice behind the provider seam: under `LLM_PROVIDER=vllm` (HybridDetector,
which has no classifier yet) moderation is lexicon-only, with the ceiling
documented in-code; the P3 audit agent (or a Qwen classify prompt) slots in
behind the same `classify` seam with no changes to any write path.

## 2. Moderation shares Epic B's concurrency infrastructure (NFR-C2, AC-C5)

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

## 3. Anti-spam & overload protection (FR-C8, NFR-C3, AC-C4)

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

## 4. Defense-in-depth summary (write-path order)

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
