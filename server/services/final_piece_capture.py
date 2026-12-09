"""Capture a final decision on the exact reviewed editorial revision.

No grant of approval rights. The existing authorized decision endpoints are
the only callers. Missing/stale revision or unavailable evidence storage
means no learning evidence, never an altered approval workflow.
"""
from __future__ import annotations

import asyncio

from .ig_supabase import sb_select, sb_rpc
from .studio_calendar import ITEMS_TABLE, _same_instant
from .storage_identity import media_reference_allowed

FIELDS = ("scheduled_at", "channel", "format", "pillar", "title", "hook", "caption_draft", "art_url")
# Changes to additional publication settings invalidate the version too, but
# they are not promoted to editorial examples or stored in this snapshot.
PUBLICATION_FIELDS = ("reels_options", "collaborators", "product_tags")
CAPTURE_TIMEOUT = 3.0


def revision(row: dict) -> str | None:
    value = row.get("updated_at")
    return value if isinstance(value, str) and len(value) <= 80 and _same_instant(value, value) else None


def _valid_row(row: dict, client_id: str, item_id: str) -> bool:
    return (row.get("client_id") == client_id and str(row.get("id")) == item_id
            and row.get("deleted_at") is None and all(k in row for k in FIELDS)
            and all(media_reference_allowed(link, client_id) for link in str(row.get("art_url") or "").split()))


async def panel_before(client_id: str, item_id: str, viewed: str | None) -> dict | None:
    if not viewed:
        return None
    try:
        from .studio_client import open_request_item_ids
        rows = await asyncio.wait_for(sb_select(ITEMS_TABLE, select="*", limit=1,
            filters={"client_id": f"eq.{client_id}", "id": f"eq.{item_id}", "deleted_at": "is.null"}), timeout=CAPTURE_TIMEOUT)
        if len(rows) == 1 and rows[0].get("status") == "em_revisao" and _valid_row(rows[0],client_id,item_id):
            if _same_instant(viewed, revision(rows[0])) and item_id in await asyncio.wait_for(open_request_item_ids(client_id), timeout=CAPTURE_TIMEOUT):
                return rows[0]
    except Exception:
        pass
    return None


async def record(client_id: str, item_id: str, before: dict | None, after: dict,
                 *, viewed: str | None, status: str, actor_id: str | None = None,
                 link_event_id: str | None = None, comment: str | None = None) -> bool:
    if not before or not viewed or not isinstance(after, dict) or bool(actor_id) == bool(link_event_id):
        return False
    try:
        if not (_valid_row(before,client_id,item_id) and _valid_row(after,client_id,item_id)
                and _same_instant(viewed, revision(before)) and revision(after)
                and status in ("aprovado","rejeitado") and after.get("status") == status
                and after.get("reviewed_at")):
            return False
        if any(not (_same_instant(before[k],after[k]) if k == "scheduled_at" else before[k] == after[k])
               for k in FIELDS) or any(before.get(k) != after.get(k) for k in PUBLICATION_FIELDS):
            return False
        result = await asyncio.wait_for(sb_rpc("record_final_piece_evidence", {
            "p_client_id":client_id,"p_item_id":item_id,"p_view_revision":viewed,
            "p_commit_revision":revision(after),"p_decision_at":after["reviewed_at"],
            "p_decision":"approved" if status=="aprovado" else "changes",
            "p_actor_id":actor_id,"p_link_event_id":link_event_id,"p_comment":comment,
        }), timeout=CAPTURE_TIMEOUT)
        return result is True
    except Exception as exc:
        # Evidence is optional for existing approvals. Log type only, never content.
        print(f"[final_piece_capture] unavailable error_type={type(exc).__name__}")
        return False
