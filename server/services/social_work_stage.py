"""Read model: the social job's operational stage, not a second approval.

Only existing authorized task IDs, explicit links or a unique social_media
assignment in the originating briefing are used. No status is written, no
task is created, and no approval decision is inferred from this projection.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from uuid import UUID
from .ig_supabase import sb_select

CANDIDATE = ("pending", "in_progress")
CATEGORIES = ("Social media", "Social Media", "social media")


def _uuid(value):
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError):
        return None


async def _all(table, client_id, columns, filters):
    rows = []
    while True:
        batch = await sb_select(table, select=columns,
            filters={"client_id": f"eq.{client_id}", **filters},
            order="id.asc", limit=100, offset=len(rows))
        rows.extend(batch)
        if len(batch) < 100:
            return rows


async def _by_ids(table, client_id, columns, field, ids, extra=None):
    result = []
    ids = sorted({_uuid(i) for i in ids if _uuid(i)})
    for start in range(0, len(ids), 100):
        result.extend(await _all(table, client_id, columns,
            {field: "in.(" + ",".join(ids[start:start+100]) + ")", **(extra or {})}))
    return result


async def stage_for_task(client_id, task):
    tid = _uuid(task.get("id"))
    if not tid or task.get("status") not in CANDIDATE or str(task.get("category") or "").casefold() != "social media" or task.get("calendar_item_id"):
        return None
    links = await _all("task_work_links", client_id, "id,module,record_id,operation_key",
                      {"task_id": f"eq.{tid}", "link_status": "eq.linked"})
    # Mixed-module jobs retain their own task-level workflow.
    if any(l.get("module") not in ("social_media", "calendar") for l in links):
        return None
    matrix_ids = {_uuid(l["record_id"]) for l in links if l.get("module") == "social_media" and l.get("record_id")}
    post_ids = {_uuid(l["record_id"]) for l in links if l.get("module") == "calendar" and l.get("record_id")}
    # A briefing explicitly assigning exactly one social-media task is
    # authoritative even when a later matrix was generated from its ID
    # instead of the task picker. Never match by title or category alone.
    briefs = await _all("studio_briefs", client_id, "id,tasks",
        {"tasks": "cs." + json.dumps([{"task_id": tid}], separators=(",", ":"))})
    brief_ids = []
    for brief in briefs:
        assigned = {str(t.get("task_id")) for t in brief.get("tasks") or [] if t.get("role") == "social_media"}
        if assigned == {tid} and _uuid(brief.get("id")):
            brief_ids.append(brief["id"])
    from_brief = await _by_ids("studio_content_matrices", client_id, "id,approval_status,approval_version,brief_id",
                              "brief_id", brief_ids, {"status": "eq.ativa"})
    if from_brief:
        other_links = await _by_ids("task_work_links", client_id, "id,task_id,record_id", "record_id",
                                    [m["id"] for m in from_brief],
                                    {"module":"eq.social_media","link_status":"eq.linked"})
        conflicts = {str(l["record_id"]) for l in other_links if str(l.get("task_id")) != tid}
        from_brief = [m for m in from_brief if str(m["id"]) not in conflicts]
    explicit = await _by_ids("studio_content_matrices", client_id, "id,approval_status,approval_version,brief_id",
                             "id", matrix_ids, {"status": "eq.ativa"})
    matrices = {str(m["id"]): m for m in [*from_brief, *explicit]}
    brief_matrix_ids = {str(m["id"]) for m in from_brief}
    ops = await _by_ids("studio_matrix_opportunities", client_id, "id,matrix_id,status,calendar_item_id",
                        "matrix_id", matrices, {"status": "neq.descartada"})
    active_matrices = set()
    owned_ops = {}
    for op in ops:
        mid = str(op["matrix_id"])
        # For routed single-pauta work, don't attribute other people's
        # cells of the same matrix to this task.
        owned = mid in brief_matrix_ids or any(
            l.get("module") == "social_media" and str(l.get("record_id")) == mid
            and (not str(l.get("operation_key") or "").startswith("social-route:")
                 or str(l["operation_key"]).endswith(":" + str(op["id"]))) for l in links)
        if owned:
            active_matrices.add(mid)
            owned_ops.setdefault(mid,set()).add(str(op["id"]))
            if _uuid(op.get("calendar_item_id")):
                post_ids.add(op["calendar_item_id"])
    # Verify submitted version exists, rather than trusting a half-written flag.
    review_matrices = {mid: matrices[mid] for mid in active_matrices
                       if matrices[mid].get("approval_status") == "em_revisao"}
    if review_matrices:
        events = await _by_ids("studio_matrix_approval_events", client_id, "id,matrix_id,version,snapshot",
                               "matrix_id", review_matrices, {"action": "eq.enviada"})
        if any(str(e["matrix_id"]) in review_matrices
               and e.get("version") == review_matrices[str(e["matrix_id"])].get("approval_version")
               and owned_ops[str(e["matrix_id"])] & {str(o.get("id")) for o in (e.get("snapshot") or {}).get("opportunities", []) if o.get("status") != "descartada"}
               for e in events):
            return {"status": "internal_review", "source": "matrix"}
    posts = await _by_ids("studio_calendar_items", client_id, "id,status", "id", post_ids, {"deleted_at": "is.null"})
    reviewing = {str(p["id"]) for p in posts if p.get("status") == "em_revisao"}
    if reviewing:
        requests = await _all("studio_approval_requests", client_id, "id,item_ids", {
            "status": "eq.aberto", "expires_at": f"gte.{datetime.now(timezone.utc).isoformat()}"})
        with_client = {str(i) for r in requests for i in r.get("item_ids") or []}
        if reviewing - with_client:
            return {"status": "internal_review", "source": "calendar"}
        # Final approval remains owned by the existing task/client workflow.
    if active_matrices or posts:
        return {"status": "in_progress", "source": "social_media"}
    return None


async def stages(client_id, tasks):
    candidates = [t for t in tasks if t.get("status") in CANDIDATE and str(t.get("category") or "").casefold() == "social media" and not t.get("calendar_item_id")]
    if not candidates:
        return {}
    result = {}
    # bounded parallel reads, never broaden the set of authorized task IDs
    for start in range(0, len(candidates), 6):
        batch = candidates[start:start+6]
        values = await asyncio.gather(*(stage_for_task(client_id, t) for t in batch), return_exceptions=True)
        for t, value in zip(batch, values):
            if isinstance(value, Exception):
                print(f"[social_work_stage] unavailable client_id={client_id} {type(value).__name__}")
            elif value:
                result[str(t["id"])] = value
    return result


def attach(tasks, values):
    return [{**t, "social_work_stage": values[t["id"]]} if t["id"] in values and t.get("status") in CANDIDATE else t for t in tasks]


async def scoped_stages(client_id, only_user=None):
    filters = {"status": "in.(pending,in_progress)", "category": "in.(" + ",".join(CATEGORIES) + ")",
               "calendar_item_id": "is.null"}
    if only_user:
        filters["or"] = f"(assignee_user_ids.cs.{{{only_user}}},assignee_user_id.eq.{only_user},created_by.eq.{only_user})"
    rows = await _all("studio_tasks", client_id, "id,status,category,calendar_item_id", filters)
    return await stages(client_id, rows)
