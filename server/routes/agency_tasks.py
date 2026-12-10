"""Agency-only task center, read-only foundation."""
from datetime import datetime
from zoneinfo import ZoneInfo
from collections import Counter
from typing import Optional
from fastapi import APIRouter, Header, Query, HTTPException
from services.tenant import require_agency_admin, require_user_client_access
from services.ig_supabase import sb_select
from services.my_tasks import clean_search
from services.studio_tasks import TABLE, STATUSES

router = APIRouter(prefix="/api/agency/tasks", tags=["agency-tasks"])

async def snapshot(authorization, client_id=None, status=None, limit=200, offset=0, priority=None, assignee=None, assignee_query=None):
    uid = await require_agency_admin(authorization)
    filters = {}
    if client_id:
        await require_user_client_access(uid, client_id, fresh=True)
        filters["client_id"] = f"eq.{client_id}"
    if status:
        if status not in STATUSES:
            raise HTTPException(400, "Status inválido")
        filters["status"] = f"eq.{status}"
    if priority:
        if priority not in ("low", "medium", "high", "urgent"):
            raise HTTPException(400, "Prioridade inválida")
        filters["priority"] = f"eq.{priority}"
    if assignee:
        filters["assignee_name"] = f"eq.{assignee}"
    elif term := clean_search(assignee_query):
        literal_term = term.replace("_", r"\_")
        filters["assignee_name"] = f"ilike.*{literal_term}*"
    rows = await sb_select(TABLE, select="id,client_id,title,status,priority,due_date,assignee_name,created_at,updated_at,completed_at",
                           filters=filters, order="due_date.asc.nullslast,id.asc", limit=limit+1, offset=offset)
    return {"tasks": rows[:limit], "has_more": len(rows)>limit, "offset": offset, "limit": limit}

@router.get("")
async def list_agency_tasks(client_id: Optional[str] = None, status: Optional[str] = None,
                            limit: int = Query(200, ge=1, le=200), offset: int = Query(0, ge=0),
                            authorization: Optional[str] = Header(None), priority: Optional[str] = None,
                            assignee: Optional[str] = Query(None, max_length=150),
                            assignee_query: Optional[str] = Query(None, max_length=80)):
    return await snapshot(authorization, client_id, status, limit, offset, priority, assignee, assignee_query)

@router.get("/assignees")
async def list_agency_assignees(authorization: Optional[str] = Header(None)):
    await require_agency_admin(authorization)
    names = set()
    filters = {"assignee_name": "not.is.null"}
    while True:
        rows = await sb_select(TABLE, select="assignee_name", filters=filters, order="assignee_name.asc", limit=500)
        if not rows:
            break
        names.update(row["assignee_name"] for row in rows if row["assignee_name"].strip())
        if len(rows) < 500:
            break
        filters = {"assignee_name": f'gt.{rows[-1]["assignee_name"]}'}
    return {"assignees": sorted(names, key=lambda name: (name.casefold(), name))}


@router.get("/operational-context")
async def operational_context(authorization: Optional[str] = Header(None)):
    """Bounded aggregate input for a future agency-scoped Mugô IA, not a chat endpoint."""
    counts = Counter()
    overdue = due_today = 0
    today = datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
    more = False
    for offset in range(0, 2000, 200):
        page = await snapshot(authorization, limit=200, offset=offset)
        for task in page["tasks"]:
            status = task.get("status")
            counts[status] += 1
            due = task.get("due_date")
            if due and status not in ("completed", "cancelled"):
                overdue += int(due < today)
                due_today += int(due == today)
        more = page["has_more"]
        if not more:
            break
    return {"scope": "agency", "date": today, "status_counts": dict(counts),
            "overdue": overdue, "due_today": due_today, "partial": more,
            "note": "Leitura limitada a 2000 tarefas; não inclui histórico de auditoria."}
