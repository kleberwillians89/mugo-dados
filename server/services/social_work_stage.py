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
    # A confirmed version follows both approval stages. Mixed pending work
    # keeps the task in the highest actionable review stage, not completed.
    review_matrices = {mid: matrices[mid] for mid in active_matrices
                       if matrices[mid].get("approval_status") in ("em_revisao", "em_aprovacao_final", "ajuste_solicitado")}
    matrix_stages = set()
    if review_matrices:
        events = await _by_ids("studio_matrix_approval_events", client_id, "id,matrix_id,version,action,snapshot",
                               "matrix_id", review_matrices, {"action": "in.(enviada,aprovada,ajuste_solicitado,ajuste_final_solicitado)"})
        for mid, m in review_matrices.items():
            version = m.get("approval_version")
            version_events = [e for e in events if str(e["matrix_id"]) == mid and e.get("version") == version]
            submitted = any(e.get("action") == "enviada"
                            and owned_ops[mid] & {str(o.get("id")) for o in (e.get("snapshot") or {}).get("opportunities", [])
                                                  if o.get("status") != "descartada"} for e in version_events)
            if not submitted:
                continue
            actions = {e.get("action") for e in version_events}
            if m["approval_status"] == "em_revisao":
                matrix_stages.add("internal_review")
            elif m["approval_status"] == "em_aprovacao_final" and "aprovada" in actions:
                matrix_stages.add("client_review")
            elif m["approval_status"] == "ajuste_solicitado" and actions & {"ajuste_solicitado","ajuste_final_solicitado"}:
                matrix_stages.add("changes")
    posts = await _by_ids("studio_calendar_items", client_id, "id,status", "id", post_ids, {"deleted_at": "is.null"})
    reviewing = {str(p["id"]) for p in posts if p.get("status") == "em_revisao"}
    post_stages = set()
    rejected = {str(p["id"]) for p in posts if p.get("status") == "rejeitado"}
    if rejected:
        # A dedicated calendar adjustment already represents this piece in
        # the Kanban. Do not also move its monthly briefing task to Ajustes.
        adjustment_tasks = await _by_ids("studio_tasks", client_id, "id,calendar_item_id,status",
                                         "calendar_item_id", rejected,
                                         {"status":"eq.changes"})
        represented = {str(t["calendar_item_id"]) for t in adjustment_tasks}
        if rejected - represented:
            post_stages.add("changes")
    if reviewing:
        requests = await _all("studio_approval_requests", client_id, "id,item_ids", {
            "status": "eq.aberto", "expires_at": f"gte.{datetime.now(timezone.utc).isoformat()}"})
        with_client = {str(i) for r in requests for i in r.get("item_ids") or []}
        if reviewing - with_client:
            post_stages.add("internal_review")
        if reviewing & with_client:
            post_stages.add("client_review")
    # While planning is under decision, its own stage takes precedence.
    # After final approval, follow the actual remaining calendar work.
    for stage in ("changes", "internal_review", "client_review"):
        if stage in matrix_stages:
            return {"status": stage, "source": "matrix"}
    # A month/week planning review is independent of the individual posts.
    # Only an existing whole-matrix/brief task may follow this delivery.
    whole_plan = bool(brief_matrix_ids or any(l.get("module")=="social_media" and
                    not str(l.get("operation_key") or "").startswith("social-route:") for l in links))
    if whole_plan and post_ids:
        try:
            plans = await _all("studio_calendar_plan_reviews",client_id,"id,status,snapshot",
                               {"status":"in.(internal_review,internal_approved,final_review,changes)"})
            stages = {r["status"] for r in plans if
                      {str(o.get("id")) for o in r.get("snapshot",[])} & {str(i) for i in post_ids}}
            for state, stage in (("changes","changes"),("internal_review","internal_review"),
                                 ("final_review","client_review"),("internal_approved","in_progress")):
                if state in stages:
                    return {"status":stage,"source":"calendar_plan"}
        except Exception as exc:
            # Existing Kanban remains usable while migration is not yet installed.
            print(f"[social_work_stage] plan_stage_unavailable {type(exc).__name__}")
    for stage in ("changes", "internal_review", "client_review"):
        if stage in post_stages:
            return {"status": stage, "source": "calendar"}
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
