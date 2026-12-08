"""Paid-media report history; storage failures must not hide live analysis."""
from datetime import datetime, timedelta, timezone
from services.ig_supabase import sb_select

TABLE = "media_ai_analyses"

async def list_reports(client_id):
    rows = await sb_select(TABLE, select="id,created_at,days,report", filters={"client_id": f"eq.{client_id}", "or": "(report->>providers.is.null,report->>providers.neq.[])"},
                           order="created_at.desc,id.desc", limit=5)
    return [{"id": str(row["id"]), "result": row["report"], "at": row["created_at"], "days": row["days"]} for row in rows]


async def learning_context(client_id):
    try:
        entries = await list_reports(client_id)
    except Exception:
        return []
    history = []
    for entry in entries[:3]:
        report = entry["result"]
        if not isinstance(report, dict) or not report.get("providers"):
            continue
        history.append({
            "at": entry["at"], "days": entry["days"],
            "date_range": report.get("date_range"),
            "analysis": str(report.get("analysis", ""))[:1800],
            "recommendations": [
                {k: str(item.get(k, ""))[:300] for k in ("campaign_id", "action", "reason", "operation")}
                for item in (report.get("recommendations") or [])[:4] if isinstance(item, dict)
            ],
        })
    return history


async def recent_decisions(client_id: str, account_id: str | None) -> list[dict]:
    if not account_id:
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    try:
        return await sb_select(
            "media_recommendations", select="campaign_id,status,updated_at,proposal",
            filters={"client_id": f"eq.{client_id}", "account_id": f"eq.{account_id}",
                     "status": "in.(dispensada,executada,incerta,executando)", "updated_at": f"gte.{cutoff.isoformat()}"},
            order="updated_at.desc", limit=50,
        )
    except Exception:
        return []


async def optimization_context(client_id: str) -> list[dict]:
    try:
        rows = await sb_select(
            "media_optimization_evaluations", select="recommendation_id,days,evaluation",
            filters={"client_id": f"eq.{client_id}", "evaluated_at": "not.is.null"},
            order="evaluated_at.desc", limit=12,
        )
    except Exception:
        return []
    return rows
