"""Internal strategic report foundation. No additional model call or live web fetch.

Reuse completed, tenant-scoped intelligence analysis. Qualitative evidence is
frozen separately and cannot silently change an existing analytical version.
"""
from __future__ import annotations
import asyncio
import calendar
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import httpx
from .ig_supabase import sb_select, sb_insert, sb_upsert
from .intelligence_reports import load_report
from .studio_calendar import StudioError

EVIDENCE="strategic_report_evidence"
NOTES="strategic_report_notes"
TOPICS={"executive","performance","consumer","market","next_steps"}
SP=ZoneInfo("America/Sao_Paulo")


def _period(record):
    start,end=date.fromisoformat(record["period_start"]),date.fromisoformat(record["period_end"])
    if not ((start.weekday()==0 and end==start+timedelta(days=6)) or
            (start.day==1 and end.day==calendar.monthrange(start.year,start.month)[1] and start.month==end.month and start.year==end.year)):
        raise StudioError("STRATEGIC_PERIOD_INVALID")
    if end>=datetime.now(SP).date():
        raise StudioError("STRATEGIC_PERIOD_OPEN")
    return start,end


def _bounds(start,end):
    return (datetime.combine(start,time.min,SP).isoformat(),
            datetime.combine(end+timedelta(days=1),time.min,SP).isoformat())


def _url(value):
    try:
        parsed=urlsplit(str(value or ""))
        return str(value) if parsed.scheme in ("https","http") and parsed.hostname and not parsed.username and not parsed.password else None
    except ValueError:
        return None


async def _comments(cid,start,end):
    lo,hi=_bounds(start,end)
    try:
        rows=await sb_select("ig_comments",select="comment_id,sentiment",
            filters={"client_id":f"eq.{cid}","and":f"(timestamp.gte.{lo},timestamp.lt.{hi})"},
            order="timestamp.desc,comment_id.asc",limit=501)
    except httpx.HTTPStatusError:
        # Missing sentiment column or unavailable source is not a zero.
        return {"status":"unavailable"}
    sampled=rows[:500]
    counts={k:0 for k in ("positivo","neutro","negativo","misto","sem_analise")}
    for row in sampled:
        sentiment=row.get("sentiment")
        counts[sentiment if sentiment in counts else "sem_analise"]+=1
    return {"status":"observed" if sampled else "no_data","sample_count":len(sampled),
            "truncated":len(rows)>500,"sentiment":counts}


async def _clipping(cid,start,end):
    lo,hi=_bounds(start,end)
    try:
        rows=await sb_select("studio_clippings",select="id,title,source,url,published_at,kind,relevant",
            filters={"client_id":f"eq.{cid}","status":"neq.arquivado","and":f"(published_at.gte.{lo},published_at.lt.{hi})"},
            order="published_at.desc,id.asc",limit=201)
    except httpx.HTTPStatusError:
        return {"status":"unavailable"}
    sampled=rows[:200]
    selected=[r for r in sampled if r.get("relevant") is True][:6]
    # Unclassified/non-relevant articles are not represented as recommendations.
    return {"status":"observed" if sampled else "no_data","sample_count":len(sampled),
            "truncated":len(rows)>200,
            "articles":[{"id":r["id"],"title":str(r.get("title") or "")[:400],
                         "source":str(r.get("source") or "")[:160],"published_at":r.get("published_at"),
                         "kind":r.get("kind"),"url":_url(r.get("url"))} for r in selected]}


async def _record(cid,aid):
    try:
        record,_=await load_report(cid,aid)
    except RuntimeError:
        raise StudioError("STRATEGIC_REPORT_NOT_FOUND") from None
    _period(record)
    return record


async def _existing(cid,aid):
    rows=await sb_select(EVIDENCE,filters={"client_id":f"eq.{cid}","analysis_id":f"eq.{aid}"},limit=1)
    return rows[0] if rows else None


async def capture(cid,aid):
    record=await _record(cid,aid)
    prior=await _existing(cid,aid)
    if prior:
        return prior
    start,end=_period(record)
    comments,clipping=await asyncio.gather(_comments(cid,start,end),_clipping(cid,start,end),return_exceptions=True)
    if isinstance(comments,Exception):comments={"status":"unavailable"}
    if isinstance(clipping,Exception):clipping={"status":"unavailable"}
    evidence={"comments":comments,"clipping":clipping,
              "radar":{"status":"historical_not_verified"}}
    try:
        row=await sb_insert(EVIDENCE,{"analysis_id":aid,"client_id":cid,"evidence":evidence})
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code!=409:raise
        row=await _existing(cid,aid)
    if not row:raise StudioError("STRATEGIC_SAVE_FAILED")
    return row


async def read(cid,aid,uid):
    await _record(cid,aid)
    row=await _existing(cid,aid)
    if not row:return {"captured":False,"notes":[]}
    notes=await sb_select(NOTES,select="topic,author_id,author_name,body,updated_at",
                          filters={"client_id":f"eq.{cid}","analysis_id":f"eq.{aid}"},
                          order="updated_at.asc,author_id.asc",limit=500)
    return {"captured":True,"captured_at":row["captured_at"],"evidence":row["evidence"],
            "notes":[{"topic":n["topic"],"author_name":n["author_name"],"body":n["body"],
                      "updated_at":n["updated_at"],"mine":n["author_id"]==uid}
                     for n in notes if n.get("body")]}


async def save_note(cid,aid,uid,author,topic,body):
    await _record(cid,aid)
    if topic not in TOPICS or len(body)>3000:raise StudioError("STRATEGIC_NOTE_INVALID")
    if not await _existing(cid,aid):raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
    await sb_upsert(NOTES,[{"client_id":cid,"analysis_id":aid,"author_id":uid,
                           "author_name":str(author or "Equipe Mugô")[:120],"topic":topic,
                           "body":body.strip(),"updated_at":datetime.now(timezone.utc).isoformat()}],
                    on_conflict="analysis_id,topic,author_id")
    return await read(cid,aid,uid)
