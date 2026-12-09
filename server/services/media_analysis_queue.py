"""Durable media analysis queue and bounded worker."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from .ig_supabase import sb_rpc, sb_select
from .media_analysis import analyze
from .media_history import list_reports
from .media_decisions import list_recommendations, recent_history

QUEUE = "media_analysis_queue"
logger = logging.getLogger(__name__)


async def request(client_id: str, days: int, *, refresh: bool) -> None:
    await sb_rpc("request_media_analysis", {
        "p_client": client_id, "p_days": days, "p_refresh": refresh,
    })


async def status(client_id: str) -> dict:
    reports, evaluations, jobs, history = await asyncio.gather(
        list_reports(client_id),
        sb_select("media_optimization_evaluations",
                  select="recommendation_id,days,due_at,evaluation",
                  filters={"client_id": f"eq.{client_id}"}, order="due_at.desc", limit=40),
        sb_select(QUEUE, select="status,due_at,failure", filters={"client_id": f"eq.{client_id}"}, limit=1),
        recent_history(client_id),
    )
    job = jobs[0] if jobs else {}
    state = job.get("status", "idle")
    due_at = job.get("due_at")
    next_update = None
    if due_at and state in {"completed", "failed", "queued"}:
        due = datetime.fromisoformat(due_at)
        next_update = (due + timedelta(hours=6) if state in {"completed", "failed"} else due).isoformat()
    recommendations = await list_recommendations(client_id, reports[0]["id"]) if reports else []
    return {
        "reports": reports, "recommendations": recommendations,
        "evaluations": evaluations, "history": history,
        "status": state, "next_update": next_update, "failure": job.get("failure"),
    }


async def _process(job: dict, authorization: str | None = None) -> tuple[dict, bool]:
    report = None
    failure = None
    try:
        report = await asyncio.wait_for(analyze(
            job["client_id"], job["days"], unified=True, authorization=authorization,
        ), timeout=150)
        if not report["providers"]:
            failure = "AI_UNAVAILABLE"
        elif report.get("partial"):
            failure = "PARTIAL_ANALYSIS"
    except TimeoutError:
        failure = "ANALYSIS_TIMEOUT"
    except HTTPException as exc:
        failure = f"ANALYSIS_HTTP_{exc.status_code}"
    except Exception as exc:
        logger.warning("Media analysis failed (%s)", type(exc).__name__)
        failure = "ANALYSIS_FAILED"

    if report is None:
        report = {
            "analysis": "Análise indisponível nesta tentativa.",
            "campaigns": [], "read_only": True, "providers": [], "partial": True,
            "recommendations": [],
            "snapshot": {"version": 1, "processing_status": "failed", "failures": [failure]},
        }
    confirmed = await sb_rpc("finish_media_analysis", {
        "p_client": job["client_id"], "p_lease": job["lease"],
        "p_report": report, "p_failure": failure,
    })
    return report, confirmed is True


async def process_requested(client_id: str) -> None:
    """Start this tenant's due request, sharing the scheduled worker's lease."""
    try:
        jobs = await sb_rpc("claim_media_analysis", {"p_client": client_id})
        if jobs:
            await _process(jobs[0])
    except Exception as exc:
        logger.warning("Requested analysis could not complete (%s)", type(exc).__name__)


async def run_requested(client_id: str, days: int, authorization: str | None) -> dict:
    await request(client_id, days, refresh=True)
    jobs = await sb_rpc("claim_media_analysis", {"p_client": client_id})
    if not jobs:
        recent = await list_reports(client_id)
        if recent:
            return {**recent[0]["result"], "history_saved": True}
        raise HTTPException(409, "Uma análise já está em processamento.")
    report, saved = await _process(jobs[0], authorization)
    return {**report, "history_saved": saved}


async def run_batch(limit: int = 4) -> dict:
    await sb_rpc("recover_media_decisions", {})
    await sb_rpc("schedule_media_analyses", {})
    processed = 0
    for _ in range(limit):
        jobs = await sb_rpc("claim_media_analysis", {})
        if not jobs:
            break
        try:
            _, confirmed = await _process(jobs[0])
        except Exception as exc:
            logger.warning("Media analysis completion failed (%s)", type(exc).__name__)
            continue
        processed += int(confirmed)
    return {"processed": processed}
