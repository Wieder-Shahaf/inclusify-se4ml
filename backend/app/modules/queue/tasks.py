"""Job body (T-B2.5): run the analysis for one queued job.

Invokes the analysis provider (CONTRACT-AGENT — MockLLM locally, vLLM/agent in
cloud, selected by LLM_PROVIDER), persists an analysis_runs + findings, and emits
report_ready (CONTRACT-WS) to the owner. Called by the worker (process_job).
"""
import hashlib
import logging
import time
from datetime import datetime

from app.core import blob_storage
from app.core.blob_storage import download_text
from app.core.logging_config import bind_log_context
from app.core.telemetry.propagation import SPAN_ANALYSIS_PROVIDER, tracer, ws_push_span
from app.core.telemetry.queue_metrics import record_job_end, record_job_start
from app.db import repository as repo
from app.modules.admin.router import publish_to_user, report_ready_event
from app.modules.analysis.circuit_breaker import vllm_breaker
from app.modules.analysis.provider import get_provider
from app.modules.analysis.scoring import clean_text_score
from app.modules.queue.semaphore import model_call_slot

logger = logging.getLogger(__name__)

# ponytail: mirror of analysis.router._SEVERITY_TO_DB (4 entries) — avoids importing
# the heavy analysis router into the worker. Keep in sync if the mapping changes.
_SEVERITY_TO_DB = {
    "potentially_offensive": "high",
    "biased": "medium",
    "factually_incorrect": "medium",
    "outdated": "low",
}


async def process_analysis(conn, job, redis_client=None) -> str:
    """Analyze a job's document, persist the run + findings, notify the owner.
    Returns the run_id. Raises on unrecoverable errors (worker marks job failed)."""
    document_id = job["document_id"]
    client = job.get("client_id", "unknown")
    # client_id == str(user_id) for authed uploads — tag both so the Logs
    # dashboard can filter this job's lines by user.
    bind_log_context(document_id=document_id, user_id=client, client_id=client)

    # T-F2.1: wait time = now - submitted_at, off the row the worker already
    # fetched (no extra SELECT). Naive-datetime subtraction — ponytail: assumes
    # the DB session's clock is UTC (true for the compose Postgres default);
    # if that ever changes, move to a SQL-side EXTRACT(EPOCH...) like
    # scheduler.py's age_seconds. Missing submitted_at (e.g. older unit tests
    # with a hand-built job dict) just skips the sample, not an error.
    submitted_at = job.get("submitted_at")
    if submitted_at is not None:
        wait_s = (datetime.utcnow() - submitted_at).total_seconds()
        record_job_start(client, bool(job.get("urgent", False)), wait_s)
    proc_started = time.monotonic()

    try:
        # Raised messages become analysis_jobs.error_message, which is shown
        # verbatim in My Analyses — keep them user-facing; ids go to the logs.
        doc = await repo.get_document(conn, document_id)
        if doc is None:
            logger.error("process_analysis: document %s not found for job %s", document_id, job["job_id"])
            raise RuntimeError("The document could not be found.")

        language = doc["language"] or "auto"
        text = await download_text(doc["text_storage_ref"]) if doc["text_storage_ref"] else None
        if not text:
            # Fast-intake docs carry the RAW file, not text — extract it now
            # (worker-side, so the doc showed as `queued` immediately at upload).
            raw = await blob_storage.get(doc["file_storage_ref"]) if doc["file_storage_ref"] else None
            if not raw:
                logger.error("process_analysis: no stored text or file for document %s", document_id)
                raise RuntimeError("The original document is no longer stored — please upload it again.")
            from app.modules.ingestion.service import parse_document_async  # lazy: keep Docling out of worker import
            result = await parse_document_async(raw, doc["original_filename"] or "upload")
            if "error" in result:
                logger.error("process_analysis: extraction failed for %s: %s", document_id, result["error"])
                raise RuntimeError(result["error"])
            text = (result.get("text") or "").strip()
            if not text:
                logger.error("process_analysis: no extractable text for document %s", document_id)
                raise RuntimeError("No text could be extracted from this document.")
            language = result.get("detected_language") or language
            # Persist so a re-analysis reuses the text instead of re-extracting.
            text_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
            text_ref = await blob_storage.upload_text(text_sha, text)
            if text_ref:
                await repo.set_document_text(
                    conn, document_id, text_ref, text_sha,
                    result.get("detected_language"), result.get("page_count"),
                )
        started = time.monotonic()
        # Bound concurrent model calls (CONTRACT-SEM) — shared with forum moderation.
        async with model_call_slot():
            with tracer.start_as_current_span(SPAN_ANALYSIS_PROVIDER):
                issues, analysis_mode, call_metrics = await get_provider().analyze(text, language=language)
        runtime_ms = int((time.monotonic() - started) * 1000)

        # AC-A5, queue half: an unreachable model must FAIL the job — never
        # persist a silent "0 findings / score 100" run the user would read as
        # clean. llm_unavailable is the detector's own verdict (covers the
        # gather-timeout path where zero calls are recorded); the metrics
        # condition mirrors the analyze route. Mock-safe: the mock never sets
        # the flag, records no failed calls, and never trips the breaker.
        if call_metrics.llm_unavailable or (
            call_metrics.llm_successes == 0
            and (call_metrics.llm_calls > 0 or vllm_breaker.current_state == "open")
        ):
            logger.error(
                "process_analysis: model unavailable for %s (calls=%d successes=%d breaker=%s)",
                document_id, call_metrics.llm_calls, call_metrics.llm_successes,
                vllm_breaker.current_state,
            )
            raise RuntimeError("The analysis model was unavailable — please re-analyze.")

        # Same clean-text score as the direct analyze path — queued runs must
        # not show a blank score in history.
        score, _ = clean_text_score(
            len(text),
            [(iss.start, iss.end) for iss in issues if iss.confidence is None or iss.confidence > 0],
        )

        run_id = await repo.create_run(
            conn=conn,
            document_id=document_id,
            model_version=f"queue-{analysis_mode}",
            status="running",
            config_snapshot={"mode": analysis_mode, "language": language, "source": "queue"},
        )
        bind_log_context(run_id=run_id)
        async with conn.transaction():
            for iss in issues:
                finding_id = await repo.insert_finding(
                    conn=conn,
                    run_id=run_id,
                    category=iss.type,
                    severity=_SEVERITY_TO_DB.get(iss.severity, "medium"),
                    start_idx=iss.start,
                    end_idx=iss.end,
                    explanation=iss.description,
                    excerpt_redacted=iss.phrase or iss.flagged_text,
                    confidence=iss.confidence,
                )
                if iss.suggestion:
                    await repo.insert_suggestion(
                        conn=conn,
                        finding_id=finding_id,
                        language=language if language in ("he", "en") else "he",
                        replacement_text=iss.suggestion,
                    )
            await repo.finish_run(conn, run_id=run_id, status="succeeded", runtime_ms=runtime_ms, score=score)

        # Notify the owner exactly once. client_id is the WS channel key (== user_id
        # once upload auth is wired). report_id is filled in by B-S2 (report render).
        with ws_push_span(job["client_id"]):
            await publish_to_user(redis_client, job["client_id"], report_ready_event(document_id))
        logger.info("process_analysis: job %s → run %s (%d findings)", job["job_id"], run_id, len(issues))
    except Exception:
        record_job_end(client, "failed", time.monotonic() - proc_started)
        raise
    else:
        record_job_end(client, "done", time.monotonic() - proc_started)
        return str(run_id)
