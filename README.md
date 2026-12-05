# Inclusify SE4ML

When one researcher uploads a stack of papers, the next person’s single document should still get a turn. This Technion team project extends Inclusify’s Hebrew and English academic writing tool with batch uploads, fair scheduling, and a way to follow each job through model inference to its finished report.

[Architecture diagram](docs/architecture.png) · [Project poster (PDF)](docs/Inclusify-Poster-SE4ML.pdf) · [Original Inclusify product](https://github.com/Wieder-Shahaf/inclusify-project)

![System architecture showing the browser, API, queue, workers, inference service, storage, and telemetry](docs/architecture.png)

*Follow the bottom trace from upload through inference to the WebSocket notification. For the product view, open the [Hebrew upload screen](docs/screenshots/analyze-he.png) or [reviewer’s findings panel](docs/screenshots/findings-drawer.png).*

## Follow one document

| Step | What happens | Inspect |
|---|---|---|
| Queue | Each document becomes a job. The dispatcher shares capacity across users. Within each user’s queue, priority depends on urgency, size, and time already spent waiting. | [Dispatcher](backend/app/modules/queue/dispatcher.py) · [Scheduler](backend/app/modules/queue/scheduler.py) |
| Analyze | Arq workers take jobs from Redis and call a QLoRA-tuned Qwen2.5-3B model served by vLLM. PostgreSQL stores analysis results. | [Worker](backend/app/modules/queue/worker.py) · [Model evaluation](ml/retrain_run/eval_report.md) |
| Return | The Next.js client receives progress over WebSockets. OpenTelemetry connects the upload, queue, and worker events so an engineer can investigate a slow report. | [Observability guide](observability/README.md) |

## See the scheduling behavior locally

From a fresh clone, use Docker Compose and OpenSSL. The local demo uses deterministic fixture findings and a short inference delay so queue behavior is visible without a GPU or API key.

```bash
cp .env.example .env
printf 'JWT_SECRET=%s\n' "$(openssl rand -base64 48)" >> .env
printf 'LLM_PROVIDER=mock\nMOCK_LLM_DELAY_MS=500\n' >> .env
docker compose --profile dev up
```

Open <http://localhost>, register a local account, and upload several documents together. Watch each document finish independently, then open <http://localhost/grafana> to inspect the run. [Sample documents](test-files/README.md)

## Two ways to evaluate the system

**Software behavior.** The queue stress harness submits batches across clients and checks waiting time, urgent-job ordering, job completion, and the change in throughput when a second worker is added. [Load-test instructions](backend/loadtests/README.md)

**Model behavior.** On 78 expert-adjudicated cases, the selected adapter recorded a macro-F1 of **0.706**. On 65 sentences from highlighted documents it recorded **0.221**. The evaluation report explains why the team selected that adapter and where its predictions still diverged from the annotations. [Baseline, candidate results, and selection criteria](ml/retrain_run/eval_report.md)

**Team** · Shahaf Wieder, Barak Sharon, and Maxim Budnev, Technion. The original product was developed with Achva LGBT Organization. Shahaf’s merged contributions include limiting OCR to scanned PDFs and adding integration tests against PostgreSQL. [OCR change](https://github.com/Wieder-Shahaf/inclusify-se4ml/pull/126) · [Database tests](https://github.com/Wieder-Shahaf/inclusify-se4ml/pull/137) · [Deployment and operations](docs/OPERATIONS.md)
