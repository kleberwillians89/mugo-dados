"""Paginação do Kanban sobre as tarefas existentes; arquivo calculado no banco."""
from typing import Optional
from datetime import datetime
from zoneinfo import ZoneInfo
from .ig_supabase import sb_select, sb_update, sb_rpc
from .studio_calendar import StudioError
from . import studio_tasks


async def settings(client_id: str) -> dict:
    rows = await sb_select("clients", select="task_archive_days", filters={"id": f"eq.{client_id}"}, limit=1)
    if not rows:
        raise StudioError("TASK_NOT_FOUND")
    return {"days": rows[0]["task_archive_days"]}


async def save_settings(client_id: str, days: int) -> dict:
    if days not in (0, 7, 15, 30):
        raise StudioError("STATUS_INVALID")
    await sb_update("clients", patch={"task_archive_days": days}, filters={"id": f"eq.{client_id}"})
    return {"days": days}


async def scoped_calendar_links(client_id: str, *, client_view: bool, only_user: Optional[str]) -> list:
    """Canonical links in the authorized task scope, independent of board page and filters."""
    filters = {"client_id": f"eq.{client_id}", "calendar_item_id": "not.is.null"}
    if client_view:
        filters["visible_to_client"] = "is.true"
    if only_user:
        filters["or"] = f"(assignee_user_ids.cs.{{{only_user}}},assignee_user_id.eq.{only_user},created_by.eq.{only_user})"
    rows = []
    while True:
        batch = await sb_select("studio_tasks", select="id,calendar_item_id,status,archive_reopened_at",
                                filters=filters, order="id.asc", limit=200, offset=len(rows))
        rows.extend(batch)
        if len(batch) < 200:
            return rows


async def page(client_id: str, *, client_view: bool, only_user: Optional[str],
               archive: bool = False, offset: int = 0, limit: int = 50,
               query: str = "", department: str = "", assignee: str = "", status: str = "",
               start: str = "", end: str = "", content: bool = False, cancelled: bool = False, overdue: bool = False) -> dict:
    filters = {"client_id": f"eq.{client_id}", "is_archived": f"is.{str(archive).lower()}"}
    clauses = []
    if client_view:
        filters["visible_to_client"] = "is.true"
    if only_user:
        clauses.append(f"or(assignee_user_ids.cs.{{{only_user}}},assignee_user_id.eq.{only_user},created_by.eq.{only_user})")
    if status:
        if status not in studio_tasks.STATUSES:
            raise StudioError("STATUS_INVALID")
        # A etapa interna continua oculta na visão cliente.
        filters["status"] = "in.(in_progress,internal_review)" if client_view and status == "in_progress" else f"eq.{status}"
        if client_view and status == "internal_review":
            filters["status"] = "eq.__hidden__"
    elif not cancelled and not archive:
        filters["status"] = "neq.cancelled"
    if overdue:
        # Same open statuses and São Paulo date as the dashboard; apply before pagination.
        clauses.append(f"status.in.({','.join(studio_tasks.OPEN_STATUSES)})")
        clauses.append(f"due_date.lt.{datetime.now(ZoneInfo('America/Sao_Paulo')).date().isoformat()}")
    if department:
        filters["category"] = f"eq.{department}"
    if assignee == "-":
        clauses.append("and(assignee_name.is.null,assignee_user_id.is.null,assignee_user_ids.eq.{})")
    elif assignee:
        # Quote PostgREST scalar values; never interpolate raw filter syntax.
        name = '"' + assignee.replace('\\', '\\\\').replace('"', '\\"') + '"'
        clauses.append(f"or(assignee_name.eq.{name},assignee_names.cs.{{{name}}})")
    if query.strip():
        term = query.strip().replace('\\', '\\\\').replace('"', '\\"').replace('%', '\\%').replace('_', '\\_').replace('*', '\\*')
        clauses.append(f'or(title.ilike."%{term}%",notes.ilike."%{term}%",category.ilike."%{term}%")')
    for value, op in ((start, "gte"), (end, "lte")):
        if value:
            from datetime import date
            try:
                value = date.fromisoformat(value).isoformat()
            except ValueError:
                raise StudioError("DUE_DATE_INVALID") from None
            clauses.append(f"due_date.{op}.{value}")
    if content:
        filters["calendar_item_id"] = "not.is.null"
    if clauses:
        filters["and"] = "(" + ",".join(clauses) + ")"
    social = {}
    if not client_view and not archive:
        from .social_work_stage import scoped_stages
        try:
            social = await scoped_stages(client_id, only_user)
        except Exception as exc:
            print(f"[task_archive] social_stage_unavailable client_id={client_id} {type(exc).__name__}")
        if status and social:
            matching = [tid for tid, stage in social.items() if stage["status"] == status]
            other = [tid for tid, stage in social.items() if stage["status"] != status]
            # The filter must apply before limit/offset, not to a page of rows.
            filters.pop("status", None)
            base = f"status.eq.{status}"
            if other:
                base = f"and({base},id.not.in.({','.join(other)}))"
            clauses.append(f"or({base},id.in.({','.join(matching)}))" if matching else base)
            filters["and"] = "(" + ",".join(clauses) + ")"
    linked = await scoped_calendar_links(client_id, client_view=client_view, only_user=only_user)
    # Reuse the existing idempotent synchronization before selecting a filtered page.
    await studio_tasks.reconcile_calendar_tasks(client_id, linked)
    rows = await sb_select("studio_task_board", select=studio_tasks.MULTI_COLUMNS + ",archived_at,is_archived",
                           filters=filters, order="due_date.asc.nullslast,created_at.asc,id.asc", limit=limit + 1, offset=offset)
    tasks = [{**studio_tasks.task_view(row, client_view=client_view), "archived": row["is_archived"],
              "completed_at": row.get("completed_at")} for row in rows[:limit]]
    notes = await studio_tasks.change_notes(client_id, [t["id"] for t in tasks if t["status"] == "changes"], client_view=client_view)
    for task in tasks:
        if task["id"] in notes:
            task["change_note"] = notes[task["id"]]
    await studio_tasks.add_requirement_progress(client_id, tasks)
    if social:
        from .social_work_stage import attach
        tasks = attach(tasks, social)
    return {"available": True, "tasks": tasks, "has_more": len(rows) > limit, "offset": offset,
            "linked_calendar_item_ids": sorted({str(row["calendar_item_id"]) for row in linked if row.get("calendar_item_id")})}


async def archive(client_id: str, task_id: str, *, user_id: str, client_view: bool, only_user: Optional[str]) -> dict:
    await studio_tasks._owned(client_id, task_id, client_view=client_view, only_user=only_user)
    try:
        row = await sb_rpc("archive_studio_task", {"p_client_id": client_id, "p_task_id": task_id, "p_actor_id": user_id})
    except Exception as exc:
        for code in ("REVIEW_PENDING", "STAGE_INVALID", "TASK_NOT_FOUND"):
            if code in str(exc):
                raise StudioError(code) from None
        raise
    return studio_tasks.task_view(row, client_view=client_view)
