# T-F2.2 — Forum telemetry: moderation latency, semaphore contention, abuse rejects

| Field | Value |
|---|---|
| Epic / Story | F · F-S4 (Forum/moderation telemetry) |
| Tags | [NEW] |
| Priority | P2 |
| Point-bearing | no (produces AC-C4/AC-C5 evidence) |
| Wave | 3 |

**Depends on:** T-F1.2 (OTel contract), T-C2.1 (moderation), T-C2.3 (anti-spam) · **Blocks:** —
**Consumes contracts:** CONTRACT-OTEL, CONTRACT-SEM, CONTRACT-RL · **Freezes contract:** —

### Owns (may edit — exclusive)
- `backend/app/core/telemetry/forum_metrics.py` (metric definitions + emit helpers)
- **+ thin emit hooks** in the moderation + anti-spam paths (after the C tasks merge)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_C_Forum-Moderation.md` §6 (NFR-C2/C3), §9 (AC-C4/C5)
- the CONTRACT-OTEL naming conventions (T-F1.2)

### Build
Emit forum-quality metrics:
- `moderation_latency_seconds`, `moderation_blocked_total` — moderation behavior
- `moderation_semaphore_wait_seconds` — **shared-semaphore contention** (shows moderation isn't starving the document queue, AC-C5)
- `ratelimit_rejected_total`, `upload_rejected_oversize_total` — **anti-spam** (AC-C4)
Plus a moderation span on the shared concurrency infra so combined queue+forum load is traceable.

### Definition of Done (acceptance test)
- **AC-F3 (forum half):** the metrics populate in Prometheus during combined queue + moderation load.
- Tests: integration asserting emission under the concurrency test (PRD-C §10).

### Out of scope
The SDK/contract (T-F1.2), queue metrics (T-F2.1), dashboards (T-F3.1), moderation/anti-spam logic (Epic C).

## Status — ✅ done (2026-07-04) — PR #43
Moderation latency{outcome}/blocked{stage}/semaphore-wait + ratelimit and
oversize reject counters; forum.moderation span. Reconciled post-#44 to use
the instrumented model_call_slot (manual acquire would have AttributeError'd
and skipped in_use counting). Verified live: lexicon block + 429s recorded.
