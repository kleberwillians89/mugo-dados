"""Version-bound editorial evidence; not a source of automatic brand rules.

Internal primitive only. A consumer must first authorize tenant, module,
purpose and the individual right to read final review evidence. No cache,
LLM call, memory write, or fallback to unversioned post status.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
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
        if await matrix.get_matrix(client_id, matrix_id) != row:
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

# Existing agency-managed consumers only. Independent access is deliberately
# not granted here: the shared intelligence package has no individual scope.
async def _legacy_editorial_scope(client_id: str) -> bool:
    from .tenant import _REQUEST_CLIENT
    from .commercial_access import pilot_selected
    from .tenant_commercial_config import TABLE
    from .storage_identity import tenant_segment
    if not tenant_segment(client_id) or pilot_selected(client_id):
        return False
    if _REQUEST_CLIENT.get() not in (None, client_id):
        return False
    rows = await sb_select(TABLE, select="client_id,operation_mode,membership_guard_enabled",
                           filters={"client_id": f"eq.{client_id}"}, limit=2)
    return not rows or (len(rows) == 1 and rows[0].get("client_id") == client_id
                        and rows[0].get("operation_mode") == "agency_managed"
                        and rows[0].get("membership_guard_enabled") is False)


def _timestamp(value: Any) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("naive timestamp")
    return parsed.astimezone(timezone.utc)


def _piece_example(row: dict, client_id: str, since: datetime) -> dict | None:
    from .storage_identity import media_reference_allowed
    if (row.get("client_id") != client_id or not _uuid(row.get("id"))
            or not _uuid(row.get("item_id")) or row.get("invalidated_at") is not None
            or row.get("decision") not in ("approved", "changes")):
        return None
    authority = row.get("authority")
    if not ((authority == "authenticated_final" and _uuid(row.get("actor_id")) and not row.get("link_event_id"))
            or (authority == "delegated_link" and not row.get("actor_id") and _uuid(row.get("link_event_id")))):
        return None
    try:
        if not since <= _timestamp(row["decision_at"]) <= datetime.now(timezone.utc):
            return None
        if _timestamp(row["view_revision"]) > _timestamp(row["decision_at"]):
            return None
    except (ValueError, KeyError, TypeError):
        return None
    snap = row.get("snapshot")
    if not isinstance(snap, dict) or any(not media_reference_allowed(url, client_id)
                                         for url in str(snap.get("art_url") or "").split()):
        return None
    fields = _text_fields(snap, {"title": 160, "pillar": 80, "format": 40})
    out = {"source": "piece_final", "decision_id": row["id"], "record_id": row["item_id"],
           "decided_at": row["decision_at"], "authority": authority, "decision": row["decision"], **fields}
    if row["decision"] == "changes":
        note = _text_fields(row, {"comment": 300})
        return {**out, **note} if note else None
    return {**out, **_text_fields(snap, {"hook": 200, "caption_draft": 400})} if fields.get("title") else None


async def recent_editorial_evidence(client_id: str, *, since: str, include_plans: bool = False) -> dict:
    """Bounded fresh evidence, never cached, never inferred from a post status.

    Called only within existing authorized legacy services. No new HTTP grant.
    Revalidate operation mode after retrieval. A source failure never falls back
    to historical unversioned approvals. Planning evidence is kept separate.
    """
    empty = {"pieces": [], "plans": []}
    try:
        floor = _timestamp(since)
        if not await _legacy_editorial_scope(client_id):
            return empty
        plan_evidence = []
        if include_plans:
            async def matrices():
                candidates = await sb_select(matrix.MATRICES, select="id,client_id",
                    filters={"client_id": f"eq.{client_id}", "status": "eq.ativa",
                             "approval_status": "in.(aprovada_final,ajuste_solicitado)", "updated_at": f"gte.{since}"},
                    order="updated_at.desc", limit=2)
                return await asyncio.gather(*(matrix_evidence(client_id, r["id"]) for r in candidates
                                              if r.get("client_id") == client_id and _uuid(r.get("id"))))
            async def calendars():
                candidates = await sb_select(plans.TABLE, select="client_id,period_start,period_end",
                    filters={"client_id": f"eq.{client_id}", "status": "in.(approved,changes)",
                             "updated_at": f"gte.{since}"}, order="updated_at.desc", limit=2)
                return await asyncio.gather(*(calendar_evidence(client_id, date.fromisoformat(r["period_start"]),
                    date.fromisoformat(r["period_end"])) for r in candidates if r.get("client_id") == client_id))
            for result in await asyncio.gather(matrices(), calendars(), return_exceptions=True):
                if isinstance(result, list):
                    for item in result:
                        if item and floor <= _timestamp(item["decided_at"]) <= datetime.now(timezone.utc):
                            plan_evidence.append(item)
        rows = await sb_select("studio_final_piece_evidence",
            select="id,client_id,item_id,decision,authority,actor_id,link_event_id,view_revision,decision_at,snapshot,comment,invalidated_at",
            filters={"client_id": f"eq.{client_id}", "invalidated_at": "is.null", "decision_at": f"gte.{since}"},
            order="decision_at.desc,id.desc", limit=24)
        pieces = []
        seen = set()
        for row in rows:
            item = _piece_example(row, client_id, floor)
            if item and item["record_id"] not in seen:
                seen.add(item["record_id"])
                pieces.append(item)
        if not await _legacy_editorial_scope(client_id):
            return empty
        return {"pieces": pieces, "plans": plan_evidence}
    except Exception:
        return empty


def piece_signals(pieces: list[dict]) -> dict:
    approved, changes = [], []
    for row in pieces:
        origin = {"evidencia_final": row["decision_id"], "autoridade": row["authority"], "data": row["decided_at"]}
        common = {"formato": row.get("format"), "pauta": row.get("title", ""), **origin}
        if row["decision"] == "approved":
            approved.append({**common, "pilar": row.get("pillar",""), "gancho": row.get("hook",""),
                             "legenda": row.get("caption_draft",""),
                             "pelo_cliente": row["authority"] == "delegated_link"})
        else:
            changes.append({**common, "comentario": row["comment"]})
    return {"aprovados": approved[:5], "ajustes_pedidos": changes[:6]}
