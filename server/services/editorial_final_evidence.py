"""Version-bound editorial evidence; not a source of automatic brand rules.

Internal primitive only. A consumer must first authorize tenant, module,
purpose and the individual right to read final review evidence. No cache,
LLM call, memory write, or fallback to unversioned post status.
"""
from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from .ig_supabase import sb_select, sb_rpc
from . import studio_matrix as matrix, calendar_plan_review as plans


def _uuid(value: Any) -> bool:
    try:
        return str(UUID(str(value))) == str(value)
    except (ValueError, TypeError, AttributeError):
        return False


def _events(events: Any, version: int, actions: set[str]) -> list[dict]:
    return [event for event in events if isinstance(event, dict)
            and event.get("version") == version and event.get("action") in actions] if isinstance(events, list) else []


def _authority(event: dict) -> bool:
    # An actor from the existing authorized transition, not a name or an
    # inferred reviewer from a status flag. Deleted/unknown actors are omitted.
    return _uuid(event.get("id")) and _uuid(event.get("actor_id")) and bool(event.get("created_at"))


def _text_fields(row: dict, fields: dict[str, int]) -> dict:
    from .studio_intelligence import clean_text
    return {key: text for key, size in fields.items()
            if (text := clean_text(row.get(key), size))}


async def matrix_evidence(client_id: str, matrix_id: str) -> dict | None:
    """Return only the current, exact submitted version with a final decision."""
    if not client_id or not _uuid(matrix_id):
        return None
    try:
        row = await matrix.get_matrix(client_id, matrix_id)
        version = row.get("approval_version")
        if (row.get("client_id") != client_id or str(row.get("id")) != matrix_id
                or row.get("status") != "ativa" or type(version) is not int or version < 1):
            return None
        status = row.get("approval_status")
        expected = {"aprovada_final": "aprovada_final", "ajuste_solicitado": "ajuste_final_solicitado"}.get(status)
        if not expected:
            return None
        events = row.get("approval_events")
        ops = row.get("opportunities")
        if not isinstance(events, list) or not isinstance(ops, list):
            return None
        if any(e.get("client_id") != client_id or str(e.get("matrix_id")) != matrix_id
               for e in events if isinstance(e, dict)):
            return None
        if any(not isinstance(o, dict) or o.get("client_id") != client_id or str(o.get("matrix_id")) != matrix_id
               for o in ops):
            return None
        submitted = _events(events, version, {"enviada"})
        decisions = _events(events, version, {"aprovada_final", "ajuste_final_solicitado"})
        if len(submitted) != 1 or len(decisions) != 1 or decisions[0].get("action") != expected or not _authority(decisions[0]):
            return None
        snapshot = submitted[0].get("snapshot")
        if not matrix._matches_submitted_plan(snapshot, row):
            return None
        decision = decisions[0]
        result = {"source": "matrix_final", "record_id": matrix_id, "version": version,
                  "decision_id": decision["id"], "decided_at": decision["created_at"],
                  "decision": "approved" if status == "aprovada_final" else "changes"}
        if result["decision"] == "changes":
            comment = _text_fields(decision, {"comment": 500})
            return {**result, **comment} if comment else None
        # Use submitted snapshot, never the mutable draft. Discarded
        # opportunities were not approved as deliverables.
        result["examples"] = [example for op in snapshot["opportunities"] if op.get("status") != "descartada"
                              and (example := _text_fields(op, {"title": 160, "hook": 200, "caption_draft": 400,
                                                 "pillar": 80, "format": 40, "platform": 40}))][:12]
        return result if result["examples"] else None
    except Exception:
        return None


async def calendar_evidence(client_id: str, start: date, end: date) -> dict | None:
    """Final plan approval covers schedule metadata, not post copy/art."""
    if not client_id:
        return None
    try:
        args = plans.period(start, end)
        filters = {"client_id": f"eq.{client_id}", "period_start": f"eq.{start.isoformat()}",
                   "period_end": f"eq.{end.isoformat()}"}
        rows = await sb_select(plans.TABLE, filters=filters, limit=2)
        if len(rows) != 1:
            return None
        row = rows[0]
        version = row.get("version")
        if (row.get("client_id") != client_id or row.get("period_start") != start.isoformat()
                or row.get("period_end") != end.isoformat() or not _uuid(row.get("id"))
                or type(version) is not int or version < 1):
            return None
        expected = {"approved": "final_approve", "changes": "final_changes"}.get(row.get("status"))
        if not expected:
            return None
        history = row.get("history")
        submitted = _events(history, version, {"submit"})
        decisions = _events(history, version, {"final_approve", "final_changes"})
        snapshot = row.get("snapshot")
        if (len(submitted) != 1 or len(decisions) != 1 or decisions[0].get("action") != expected
                or not _authority(decisions[0]) or not isinstance(snapshot, list) or not snapshot
                or submitted[0].get("snapshot") != snapshot):
            return None
        live = await sb_rpc("calendar_plan_snapshot", {"p_client_id": client_id, **args})
        if live != snapshot:
            return None
        # Detect a concurrent review change during the snapshot read.
        if await sb_select(plans.TABLE, filters=filters, limit=2) != rows:
            return None
        decision = decisions[0]
        result = {"source": "calendar_plan_final", "record_id": row["id"], "version": version,
                  "decision_id": decision["id"], "decided_at": decision["created_at"],
                  "decision": "approved" if expected == "final_approve" else "changes"}
        if result["decision"] == "changes":
            comment = _text_fields(decision, {"comment": 500})
            return {**result, **comment} if comment else None
        result["examples"] = [example for item in snapshot if isinstance(item, dict)
                              and (example := _text_fields(item, {"title": 160, "channel": 40, "format": 40,
                                                    "pillar": 80, "day": 10, "time": 5}))][:12]
        return result if result["examples"] else None
    except Exception:
        return None
