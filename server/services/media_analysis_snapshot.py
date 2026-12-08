"""Server-only storage contract for immutable media analysis snapshots."""
from typing import Any

from .ig_supabase import sb_insert, sb_select


async def latest(client_id: str) -> dict[str, Any] | None:
    rows = await sb_select(
        "media_analysis_snapshots",
        filters={"client_id": f"eq.{client_id}"},
        order="created_at.desc,id.desc",
        limit=1,
    )
    return rows[0] if rows else None


async def save(client_id: str, report: dict[str, Any]) -> dict[str, Any]:
    row = await sb_insert("media_analysis_snapshots", {
        "client_id": client_id,
        "report": report,
    })
    if not row or row.get("client_id") != client_id or not row.get("id"):
        raise RuntimeError("Media analysis snapshot persistence not confirmed")
    return row
