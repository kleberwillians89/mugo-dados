"""Read-only evaluation of confirmed optimizations using complete local dates."""
import asyncio
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta, timezone

from .ig_supabase import sb_select, sb_update
from .google_ads import resolve_google_ads_context
from .media_live_read import google_kpis
from .meta_ad_publisher import _ad_account
from .meta_live_insights import campaign_performance

TABLE = "media_optimization_evaluations"
METRICS = {
    "OUTCOME_SALES": ("cost_per_purchase", False),
    "OUTCOME_LEADS": ("cost_per_lead", False),
    "OUTCOME_TRAFFIC": ("link_cpc", False),
    "OUTCOME_AWARENESS": ("cpm", False),
    "OUTCOME_ENGAGEMENT": ("ctr", True),
}
LIMITATIONS = [
    "Comparação observacional. Sazonalidade, fase de aprendizado e atribuição podem influenciar os resultados.",
    "Valores atribuídos pela Meta podem mudar após a janela observada.",
]


def evaluate(objective: str, before: dict, after: dict) -> dict:
    result = {"classification": "dados insuficientes", "before": before, "after": after,
              "limitations": LIMITATIONS}
    if objective not in METRICS:
        return result
    metric, higher_is_better = METRICS[objective]
    baseline, observed = before.get(metric), after.get(metric)
    if not baseline or observed is None or not before.get("spend") or not after.get("spend"):
        return result
    change = (observed - baseline) / baseline * (1 if higher_is_better else -1)
    return {**result, "metric": metric, "classification": (
        "melhorou" if change >= .1 else "piorou" if change <= -.1 else "estável"
    )}


async def _evaluate(job: dict) -> dict:
    cid = job["client_id"]
    rows = await sb_select("media_recommendations",
        filters={"client_id": f"eq.{cid}", "id": f"eq.{job['recommendation_id']}", "status": "eq.executada"}, limit=1)
    if not rows:
        return evaluate("", {}, {})
    row = rows[0]
    days = timedelta(days=job["days"])
    after_end = datetime.fromisoformat(job["due_at"]).astimezone(ZoneInfo("America/Sao_Paulo")).date()
    after_start = after_end - days
    before_end = after_start - timedelta(days=1)
    before_start = before_end - days
    periods = {
        "before": {"start": before_start.isoformat(), "end": (before_end - timedelta(days=1)).isoformat()},
        "after": {"start": after_start.isoformat(), "end": (after_end - timedelta(days=1)).isoformat()},
    }
    if row["platform"] == "google_ads":
        context = await resolve_google_ads_context(cid)
        if context.customer_id != row["account_id"]:
            return {**evaluate("", {}, {}), "reason": "ACCOUNT_CHANGED"}
        data = await sb_select("google_ads_daily_stats", filters={
            "client_id": f"eq.{cid}", "connection_id": f"eq.{context.connection_id}",
            "customer_id": f"eq.{context.customer_id}", "campaign_id": f"eq.{row['campaign_id']}",
            "and": f"(stat_date.gte.{before_start.isoformat()},stat_date.lt.{after_end.isoformat()})",
        }, limit=100)
        baseline = [item for item in data if item["stat_date"] < before_end.isoformat()]
        observed = [item for item in data if item["stat_date"] >= after_start.isoformat()]
        keys = ("cost", "impressions", "clicks", "conversions", "conversion_value")
        def aggregate(items: list) -> dict:
            return google_kpis({key: sum(float(item.get(key) or 0) for item in items) for key in keys}) if items else {}
        return {
            "classification": "dados insuficientes", "before": aggregate(baseline), "after": aggregate(observed), "periods": periods,
            "limitations": ["Objetivo de otimização do Google Ads não verificado. Conversões e valores são atribuídos pelo Google Ads."],
        }

    account = await _ad_account(cid)
    if account["act"] != row["account_id"]:
        return {**evaluate("", {}, {}), "reason": "ACCOUNT_CHANGED"}
    previous, current = await asyncio.gather(
        campaign_performance(cid, before_start.isoformat(), (before_end - timedelta(days=1)).isoformat(), account=account),
        campaign_performance(cid, after_start.isoformat(), (after_end - timedelta(days=1)).isoformat(), account=account),
    )
    confirmed_account = await _ad_account(cid)
    if confirmed_account["act"] != row["account_id"]:
        return {**evaluate("", {}, {}), "reason": "ACCOUNT_CHANGED"}
    evaluation = evaluate(row["proposal"].get("objective", ""),
                          previous.get(row["campaign_id"], {}), current.get(row["campaign_id"], {}))
    return {**evaluation, "periods": periods}


async def run_daily(limit: int = 24) -> dict:
    now = datetime.now(timezone.utc)
    jobs = await sb_select(TABLE, filters={"evaluated_at": "is.null", "due_at": f"lte.{now.isoformat()}"},
                           order="due_at.asc", limit=limit)
    evaluated = 0
    for job in jobs:
        try:
            result = await asyncio.wait_for(_evaluate(job), timeout=45)
        except Exception as exc:
            if datetime.fromisoformat(job["due_at"]) > now - timedelta(days=3):
                continue
            result = {**evaluate("", {}, {}), "error_type": type(exc).__name__}
        rows = await sb_update(TABLE, filters={
            "client_id": f"eq.{job['client_id']}", "recommendation_id": f"eq.{job['recommendation_id']}",
            "days": f"eq.{job['days']}", "evaluated_at": "is.null",
        }, patch={"evaluation": result, "evaluated_at": now.isoformat()})
        evaluated += bool(rows)
    return {"evaluated": evaluated}
