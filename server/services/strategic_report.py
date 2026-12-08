"""Internal strategic report foundation. No additional model call or live web fetch.

Reuse completed, tenant-scoped intelligence analysis. Qualitative evidence is
frozen separately and cannot silently change an existing analytical version.
"""
from __future__ import annotations
import asyncio
import calendar
from collections import Counter
from math import isfinite
import re
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import httpx
from .ig_supabase import sb_select, sb_insert, sb_upsert
from .intelligence_reports import load_report
from .studio_calendar import StudioError

EVIDENCE="strategic_report_evidence"
NOTES="strategic_report_notes"
SCOPED_NOTES="strategic_report_scoped_notes"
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
        rows=await sb_select("ig_comments",select="comment_id,sentiment,theme",
            filters={"client_id":f"eq.{cid}","and":f"(timestamp.gte.{lo},timestamp.lt.{hi})"},
            order="timestamp.desc,comment_id.asc",limit=501)
    except httpx.HTTPStatusError:
        # Missing sentiment column or unavailable source is not a zero.
        return {"status":"unavailable"}
    sampled=rows[:500]
    counts={k:0 for k in ("positivo","neutro","negativo","misto","sem_analise")}
    themes=Counter()
    for row in sampled:
        sentiment=row.get("sentiment")
        counts[sentiment if sentiment in counts else "sem_analise"]+=1
        # Only existing classified, short topic labels; never raw comments/usernames.
        theme=str(row.get("theme") or "").strip().lower()
        if sentiment in ("positivo","neutro","negativo","misto") and re.fullmatch(r"[a-zà-ÿ]+(?:[ -][a-zà-ÿ]+){0,3}",theme) and len(theme)<=60:
            themes[(theme,sentiment)]+=1
    return {"status":"observed" if sampled else "no_data","sample_count":len(sampled),
            "truncated":len(rows)>500,"sentiment":counts,
            "themes":[{"theme":theme,"sentiment":tone,"count":n}
                      for (theme,tone),n in sorted(themes.items(),key=lambda x:(-x[1],x[0]))[:12]]}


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


async def _benchmark(cid,start,end):
    lo,hi=_bounds(start,end)
    try:
        rows=await sb_select("benchmark_evidence",select="id,title,category,source_url,observed_at",
            filters={"client_id":f"eq.{cid}","and":f"(observed_at.gte.{lo},observed_at.lt.{hi})"},
            order="observed_at.desc,id.asc",limit=51)
    except httpx.HTTPStatusError:
        return {"status":"unavailable"}
    sampled=rows[:50]
    return {"status":"observed" if sampled else "no_data","sample_count":len(sampled),
            "truncated":len(rows)>50,"observations":[
                {"id":r["id"],"title":str(r.get("title") or "")[:240],
                 "category":r.get("category"),"observed_at":r.get("observed_at"),
                 "url":_url(r.get("source_url"))} for r in sampled[:6]]}


def transversal_signals(record,evidence):
    """Conservative editorial joins on frozen observations, no fresh source or model call.

    Co-occurrence is not a correlation estimate, causal finding, or evidence of
    full coverage. Require confirmed commercial comparisons; never substitute
    missing or partial data with zero. Keep historical snapshots unchanged.
    """
    def finite(v):
        return type(v) in (int,float) and isfinite(v)
    metrics={m["id"]:m for m in record.get("metrics_snapshot",[]) if m.get("id")}
    def falling(key):
        m=metrics.get(key,{})
        return (m.get("status")=="confirmed" and all(finite(m.get(f)) for f in
                ("value","previous_value","variation_percent"))
                and m["previous_value"]>0 and m["value"]<m["previous_value"]
                and m["variation_percent"]<0)
    commercial=next((k for k in ("orders","revenue") if falling(k)),None)
    if not commercial:
        return []
    label="Pedidos" if commercial=="orders" else "Faturamento"
    out=[]
    comments=evidence.get("comments") or {}
    counts=comments.get("sentiment") or {}
    if comments.get("status")=="observed" and type(counts.get("negativo")) is int and counts["negativo"]>0:
        out.append({"id":"consumer-commerce-v1","topic":"consumer","kind":"hypothesis",
            "title":f"{label} em queda e comentários negativos: vale investigar a jornada",
            "interpretation":"Os dois sinais foram registrados no mesmo período. Vale investigar se os assuntos apontados pelos consumidores também aparecem na jornada comercial.",
            "recommendation":"Revisar os temas dos comentários e as etapas de compra antes de alterar a estratégia.",
            "limitation":"A amostra de comentários não representa todos os consumidores. A coexistência não comprova relação nem causa da queda.",
            "metric_ids":[commercial],"evidence_ids":["comments"]})
    market=[]
    if (evidence.get("clipping") or {}).get("status")=="observed" and (evidence.get("clipping") or {}).get("articles"):
        market.append("clipping")
    if (evidence.get("benchmark") or {}).get("status")=="observed" and (evidence.get("benchmark") or {}).get("observations"):
        market.append("benchmark")
    if market:
        out.append({"id":"market-commerce-v1","topic":"market","kind":"investigate",
            "title":f"{label} em queda: revisar o contexto de mercado",
            "interpretation":"Há registros de mercado do mesmo período que podem orientar a investigação, sem atribuir a queda a uma notícia ou concorrente.",
            "recommendation":"Conferir as observações de mercado e verificar se há mudanças relevantes para o posicionamento e a oferta da marca.",
            "limitation":"Não há vínculo demonstrado entre os registros externos e o desempenho comercial.",
            "metric_ids":[commercial],"evidence_ids":market})
    return out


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


async def collect_evidence(cid,start,end,*,source_scope=None):
    collectors={"comments":_comments,"clipping":_clipping,"benchmark":_benchmark}
    selected=list(collectors) if source_scope is None else [k for k in collectors if k in source_scope.sources]
    results=await asyncio.gather(*(collectors[k](cid,start,end) for k in selected),return_exceptions=True)
    evidence={k:result if not isinstance(result,Exception) else {"status":"unavailable"} for k,result in zip(selected,results)}
    if source_scope is None:
        evidence["radar"]={"status":"historical_not_verified"}
    return evidence


async def capture(cid,aid,*,source_scope=None):
    from .strategic_synthesis import PRIVATE_SNAPSHOT, VERSION
    record=await _record(cid,aid)
    if source_scope is not None and not source_scope.accepts(record):
        raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
    frozen=(record.get("data_quality") or {}).get(PRIVATE_SNAPSHOT)
    if source_scope is not None and (not isinstance(frozen,dict) or frozen.get("version")!=VERSION or not isinstance(frozen.get("evidence"),dict)):
        raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
    prior=await _existing(cid,aid)
    if prior:
        if source_scope is not None and prior.get("evidence") != frozen["evidence"]:
            raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
        return prior
    if frozen is not None:
        if not isinstance(frozen,dict) or frozen.get("version")!=VERSION or not isinstance(frozen.get("evidence"),dict):
            raise StudioError("STRATEGIC_SAVE_FAILED")
        evidence=frozen["evidence"]
    else:
        if source_scope is not None:
            raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
        start,end=_period(record)
        evidence=await collect_evidence(cid,start,end)
    try:
        row=await sb_insert(EVIDENCE,{"analysis_id":aid,"client_id":cid,"evidence":evidence})
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code!=409:raise
        row=await _existing(cid,aid)
    if not row:raise StudioError("STRATEGIC_SAVE_FAILED")
    if source_scope is not None and row.get("evidence") != evidence:
        raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
    return row


async def latest_for_period(cid,start,end,*,source_scope=None):
    """Prefer the last prepared report over unrelated analysis attempts."""
    from .strategic_synthesis import public_row
    from .technical_text import humanize_analysis_row
    _period({"period_start":start,"period_end":end})
    filters={"client_id":f"eq.{cid}","period_start":f"eq.{start}",
             "period_end":f"eq.{end}","status":"eq.completed"}
    if source_scope is not None:
        filters["data_quality->>commercial_report_scope"]=f"eq.{source_scope.marker}"
    rows=await sb_select("ai_analyses",select="*,strategic_report_evidence!inner(analysis_id)",
                         filters=filters,order="created_at.desc,id.desc",limit=1)
    if not rows:
        # First report can still be prepared from an existing completed analysis.
        rows=await sb_select("ai_analyses",filters=filters,order="created_at.desc,id.desc",limit=1)
    row=rows[0] if rows else None
    if not row or row.get("client_id")!=cid or row.get("period_start")!=start or row.get("period_end")!=end or row.get("status")!="completed":
        return {"analysis":None}
    if source_scope is not None and not source_scope.accepts(row):
        return {"analysis":None}
    return {"analysis":public_row(humanize_analysis_row({k:v for k,v in row.items() if k!="strategic_report_evidence"}))}


def require_scoped_version(record, row, source_scope):
    """Validate immutable report and frozen evidence before any editorial query."""
    from .strategic_synthesis import PRIVATE_SNAPSHOT, VERSION
    frozen=(record.get("data_quality") or {}).get(PRIVATE_SNAPSHOT)
    if not source_scope.accepts(record) or not isinstance(frozen,dict) or frozen.get("version")!=VERSION or not isinstance(frozen.get("evidence"),dict) or not row or row.get("evidence")!=frozen["evidence"]:
        raise StudioError("STRATEGIC_REPORT_NOT_FOUND")


async def read(cid,aid,uid,*,source_scope=None):
    record=await _record(cid,aid)
    if source_scope is not None and not source_scope.accepts(record):
        raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
    row=await _existing(cid,aid)
    if not row:return {"captured":False,"notes":[]}
    table=NOTES
    filters={"client_id":f"eq.{cid}","analysis_id":f"eq.{aid}"}
    projection="topic,author_id,author_name,body,updated_at"
    if source_scope is not None:
        require_scoped_version(record,row,source_scope)
        table=SCOPED_NOTES
        filters["scope_marker"]=f"eq.{source_scope.marker}"
        projection+=",client_id,analysis_id,scope_marker"
    notes=await sb_select(table,select=projection,filters=filters,
                          order="updated_at.asc,author_id.asc",limit=500)
    if source_scope is not None:
        notes=[n for n in notes if n.get("client_id")==cid and n.get("analysis_id")==aid and n.get("scope_marker")==source_scope.marker]
    return {"captured":True,"captured_at":row["captured_at"],"evidence":row["evidence"],
            "transversal":transversal_signals(record,row["evidence"]),
            "notes":[{"topic":n["topic"],"author_name":n["author_name"],"body":n["body"],
                      "updated_at":n["updated_at"],"mine":n["author_id"]==uid}
                     for n in notes if n.get("body")]}


async def save_note(cid,aid,uid,author,topic,body,*,source_scope=None):
    record=await _record(cid,aid)
    if source_scope is not None and not source_scope.accepts(record):
        raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
    if topic not in TOPICS or len(body)>3000:raise StudioError("STRATEGIC_NOTE_INVALID")
    captured=await _existing(cid,aid)
    if not captured:raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
    table=NOTES
    conflict="analysis_id,topic,author_id"
    payload={"client_id":cid,"analysis_id":aid,"author_id":uid,
             "author_name":str(author or "Equipe Mugô")[:120],"topic":topic,
             "body":body.strip(),"updated_at":datetime.now(timezone.utc).isoformat()}
    if source_scope is not None:
        require_scoped_version(record,captured,source_scope)
        table=SCOPED_NOTES
        payload["scope_marker"]=source_scope.marker
        conflict="analysis_id,scope_marker,topic,author_id"
    await sb_upsert(table,[payload],on_conflict=conflict)
    return await read(cid,aid,uid,**({"source_scope":source_scope} if source_scope is not None else {}))
