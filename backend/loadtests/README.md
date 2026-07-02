# Load tests

Locust scripts for the two user-facing bottleneck endpoints, plus the Epic B
queue stress harness.

| Script | Endpoint | Payload |
| --- | --- | --- |
| `locustfile_upload.py` | `POST /api/v1/ingestion/upload` | Files from `./fixtures/` (PDF/DOCX/PPTX/TXT). Falls back to a synthetic Hebrew+English TXT when the fixtures dir is empty. |
| `locustfile_analyze_mixed.py` | `POST /api/v1/analysis/analyze` | Mixed Hebrew + English paragraph. |
| `locustfile_analyze_english.py` | `POST /api/v1/analysis/analyze` | English-only paragraph — use when isolating vLLM performance without Hebrew tokenization cost. |
| `locustfile_queue_stress.py` | `POST /api/v1/ingestion/upload/batch` | Synthetic TXT batches from many concurrent clients — the mandatory Epic B stress test (T-B3.1), see below. |

## Running

```bash
# From backend/ (so the default Python env has fastapi/uvicorn available
# for the local dev server you are targeting).
cd backend

# 1. Start the app you want to test (local):
uvicorn app.main:app --port 8000

# 2. In another terminal, launch locust and open http://localhost:8089
locust -f loadtests/locustfile_upload.py --host=http://localhost:8000

# 3. Headless CSV runs for the report — adjust -u to sweep 5/10/20:
locust -f loadtests/locustfile_upload.py --host=http://localhost:8000 \
       -u 5 -r 1 -t 2m --headless --csv=upload_5u
```

## Queue stress test (T-B3.1 — AC-B2/AC-B3)

`locustfile_queue_stress.py` doubles as a headless **scripted runner** (plain
`python`, no locust needed — CI-friendly, exit 1 on any failed assertion) and a
regular locustfile for manual swarms. It submits ≥50 synthetic docs across many
concurrent clients and hard-asserts: (a) no starvation — bounded per-client max
wait; (b) urgent dispatched first; (c) throughput scales with worker count;
(d) all jobs complete. Requires `LLM_PROVIDER=mock` and `MOCK_LLM_DELAY_MS>0`
(e.g. 1500) in the backend/worker env (`backend/.env` works for compose dev).

```bash
# Stack up (1 worker), then from backend/:
python loadtests/locustfile_queue_stress.py --label worker=1

# Scale workers, rerun with the throughput printed by run 1 — asserts AC-B3:
docker compose --profile dev up -d --scale worker=2
python loadtests/locustfile_queue_stress.py --label worker=2 \
       --baseline-throughput <docs/s from run 1>
```

Defaults target the compose dev stack from the host: API via the nginx edge
(`http://localhost`), Postgres/Redis on their published ports; override with
`--host/--pg-*/--redis-url`. Requires the shipped dispatcher to already be
running (every Arq worker replica starts one on startup — see
`app/modules/queue/worker.py`); this harness only submits jobs and observes.

## Fixtures

Drop sample `.pdf`, `.docx`, `.pptx`, `.txt` files into `backend/loadtests/fixtures/`.
The directory is git-ignored so real user documents never land in the repo.
Each locust user picks a fixture at random per request.
