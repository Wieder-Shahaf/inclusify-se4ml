# QA Onboarding — Inclusify SE4ML

Get from zero to testing in ~15 minutes. Needs **Docker Desktop** running and the
**`gh` CLI** logged in. All commands work in macOS/Linux terminals and Git Bash on Windows.

## 1. One-time setup

```bash
git clone https://github.com/Wieder-Shahaf/inclusify-se4ml.git
cd inclusify-se4ml
git config core.hooksPath .githooks   # enables the no-direct-push-to-main guard
```

Save the `.env` you got from Shahaf at the repo root as `.env` (exact name, never commit it).

## 2. Start the stack

App + observability, with analysis on the mock provider — no GPU needed:

```bash
LLM_PROVIDER=mock MOCK_LLM_DELAY_MS=250 \
  docker compose -f docker-compose.yml -f docker-compose.observability.yml --profile dev up
```

First run builds the images (several minutes). Ports that must be free:
**80, 3000, 3001, 3200, 4318, 5432, 6379, 8000, 10000** — a local Postgres is the usual conflict.

## 3. Verify it works (3 minutes, before starting your checklist)

1. **App** — open http://localhost:3000 (**always `localhost`, never `127.0.0.1`** — OAuth
   breaks otherwise), log in, and upload `qa/analysis-fixture.txt` on the analyze page →
   **exactly 8 highlighted findings**. Zero findings on *other* documents is correct under
   mock — only the fixture phrases trigger.
2. **Telemetry pipe** — `./observability/smoke.sh` must exit green (sends a test
   span + metric through the collector and confirms they land in Tempo + Prometheus).
3. **Grafana** — open http://localhost:3001 (no login) → four dashboards: *Queue Fairness,
   Scalability, Moderation, HTTP-by-replica*. After step 1's upload, the queue boards
   should already show a blip.

## 4. Your tasks

Your checklist is your GitHub issue — **Barak: [#51]**, **Max: [#52]**. Each has its own
Setup notes and known seed findings. For every bug: branch `fix/<page>-<slug>` → fix the
root cause → verify on the stack → PR with `Part of #51/#52` in the body.
**Never push to `main`** — the hook from step 1 blocks it.

[#51]: https://github.com/Wieder-Shahaf/inclusify-se4ml/issues/51
[#52]: https://github.com/Wieder-Shahaf/inclusify-se4ml/issues/52

## 5. Tests during the fix loop

Run inside the containers — no local Python/Node needed:

```bash
docker compose exec backend python -m pytest tests/ -v
docker compose exec frontend npm test
```
