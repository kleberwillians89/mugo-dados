"""Paid-media report history; storage failures must not hide live analysis."""
import logging
from services.ig_supabase import sb_insert, sb_select

TABLE = "media_ai_analyses"

async def save_report(client_id, days, report):
    if not report.get("providers"):
        return {**report, "history_saved": False}
    try:
        row = await sb_insert(TABLE, {"client_id": client_id, "days": days, "report": report})
        return {**report, "history_saved": bool(row)}
    except Exception:
        logging.getLogger(__name__).warning("Media history storage unavailable")
        return {**report, "history_saved": False}

async def list_reports(client_id):
    rows = await sb_select(TABLE, select="id,created_at,days,report", filters={"client_id": f"eq.{client_id}"}, order="created_at.desc,id.desc", limit=5)
    return [{"result": row["report"], "at": row["created_at"], "days": row["days"]} for row in rows]
