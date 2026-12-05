"""Independent versioned approval of the editorial calendar, not its pieces."""
from datetime import date, timedelta
import httpx
from .ig_supabase import sb_select, sb_rpc
from .studio_calendar import StudioError

TABLE = "studio_calendar_plan_reviews"


def period(start, end):
    if not ((start.weekday() == 0 and end == start + timedelta(days=7)) or
            (start.day == 1 and end == (start.replace(day=28)+timedelta(days=4)).replace(day=1))):
        raise StudioError("PLAN_PERIOD_INVALID")
    return {"p_start":start.isoformat(),"p_end":end.isoformat()}


async def _row(client_id, start, end):
    rows = await sb_select(TABLE, filters={"client_id":f"eq.{client_id}",
        "period_start":f"eq.{start.isoformat()}","period_end":f"eq.{end.isoformat()}"},limit=1)
    return rows[0] if rows else None


def public_review(row, final=False):
    keys = ("id","period_start","period_end","version","status","snapshot","updated_at")
    result = {k:row[k] for k in keys}
    # Clients never receive internal review comments, internal actor names or old drafts.
    result["history"] = [{k:e.get(k) for k in ("id","action","version","actor_name","comment","created_at")}
        if not final else {k:e.get(k) for k in ("id","action","version","comment","created_at")}
        for e in row.get("history",[]) if not final or
        (e.get("version")==row["version"] and e.get("action") in ("forward","final_approve","final_changes"))]
    return result


async def state(client_id,start,end):
    args=period(start,end)
    row=await _row(client_id,start,end)
    live=await sb_rpc("calendar_plan_snapshot",{"p_client_id":client_id,**args})
    return {"review":public_review(row) if row else None,
            "changed":bool(row and row["snapshot"]!=live),"count":len(live)}


async def queue(client_id,month,final=False):
    try:
        start=date.fromisoformat(month+"-01")
    except ValueError:
        raise StudioError("PLAN_PERIOD_INVALID") from None
    end=(start.replace(day=28)+timedelta(days=4)).replace(day=1)
    result=[]
    while True:
        rows=await sb_select(TABLE,filters={"client_id":f"eq.{client_id}",
            "period_start":f"lt.{end}","period_end":f"gt.{start}",
            "status":"eq.final_review" if final else "in.(internal_review,internal_approved)"},
            order="period_start.asc,id.asc",limit=100,offset=len(result))
        result.extend(public_review(row,final) for row in rows)
        if len(rows)<100:return result


async def transition(client_id,start,end,action,version,actor,actor_name,comment=None):
    args=period(start,end)
    try:
        row=await sb_rpc("transition_calendar_plan",{"p_client_id":client_id,**args,
            "p_action":action,"p_version":version,"p_actor":actor,"p_actor_name":actor_name,"p_comment":comment})
    except httpx.HTTPStatusError as exc:
        code=exc.response.json().get("message")
        if code in ("PLAN_PERIOD_INVALID","PLAN_CHANGED","PLAN_EMPTY","PLAN_TOO_LARGE","PLAN_STAGE_INVALID","COMMENT_REQUIRED"):
            raise StudioError(code) from None
        raise
    return {"review":public_review(row,action.startswith("final_")),"changed":False,"count":len(row["snapshot"])}
