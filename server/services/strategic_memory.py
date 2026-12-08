"""Report decisions are declarations, not task status or proof of execution.

The tenant and principal are resolved by the report route. Only canonical
recommendations from the captured version can be registered. No executor
is called. History is append-only and frozen into later reports.
"""
from datetime import date, datetime, time, timedelta
from hashlib import sha256
from math import isfinite
from zoneinfo import ZoneInfo
import json

from .ig_supabase import sb_insert, sb_select
from .studio_calendar import StudioError

TABLE = "strategic_report_decisions"
DECISIONS = {"adopted", "completed", "declined", "reconsider"}
SP = ZoneInfo("America/Sao_Paulo")
LIMIT = 200


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def metric_baseline(record, mid):
    metric = next((m for m in record.get("metrics_snapshot") or [] if m.get("id") == mid), None)
    if not metric or metric.get("status") != "confirmed" or not finite(metric.get("value")):
        return None
    # A single explicit commerce provider and definition are needed for the
    # conservative comparison pilot. Other indicators can still be followed.
    source = next((s for s in record.get("sources") or [] if s.get("id") == metric.get("source")), {})
    return {"metric_id": mid, "label": str(metric.get("label") or mid)[:120],
            "value": metric["value"], "format": metric.get("format"), "source": metric.get("source"),
            "provider": source.get("provider"), "kpi_source": source.get("kpi_source"),
            "coverage_end": source.get("data_max_available"),
            "covered": source.get("status") == "available" and (source.get("coverage") or {}).get("is_partial") is False}


def candidates(record, evidence):
    """Stable identity within this version; browser cannot supply action text."""
    analysis = record.get("analysis") or {}
    raw = [(a.get("recommendation"), a.get("metric_id")) for a in (analysis.get("actions") or [])[:12]]
    from .strategic_report import transversal_signals
    findings = (evidence.get("synthesis") or {}).get("findings") or []
    for finding in [*findings, *transversal_signals(record, evidence)]:
        mids = finding.get("metric_ids") or []
        if len(mids) == 1:
            raw.append((finding.get("recommendation"), mids[0]))
    result = {}
    for text, mid in raw:
        if not isinstance(text, str) or not text.strip() or len(text) > 1200 or not isinstance(mid, str) or not 1 <= len(mid) <= 200:
            continue
        baseline = metric_baseline(record, mid)
        if baseline is None:
            continue
        key = sha256(json.dumps([record["id"], text.strip(), mid], ensure_ascii=False).encode()).hexdigest()
        result[key] = {"action_key": key, "recommendation": text.strip(), "metric_id": mid, "baseline": baseline}
    return list(result.values())


def _public(row):
    return {k: row[k] for k in ("id", "analysis_id", "action_key", "decision", "recommendation",
                                "metric_id", "baseline", "period_start", "period_end", "author_name", "recorded_at") if k in row}


def _latest(rows):
    latest = {}
    for row in rows:
        latest.setdefault((row["analysis_id"], row["action_key"]), row)
    return list(latest.values())


async def state(cid, aid, *, source_scope=None):
    from .strategic_report import _record, _existing, require_scoped_version
    record = await _record(cid, aid)
    if source_scope is not None and not source_scope.accepts(record):
        raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
    captured = await _existing(cid, aid)
    if not captured:
        raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
    if source_scope is not None:
        require_scoped_version(record,captured,source_scope)
    try:
        rows = await sb_select(TABLE, filters={"client_id": f"eq.{cid}", "analysis_id": f"eq.{aid}"},
                               order="recorded_at.desc,id.desc", limit=LIMIT+1)
    except Exception:
        return {"status": "unavailable", "candidates": [], "history": [], "truncated": False}
    rows = [r for r in rows if r.get("client_id") == cid and r.get("analysis_id") == aid]
    items=candidates(record,captured["evidence"])
    if source_scope is not None:
        canonical={x["action_key"]:x for x in items}
        rows=[r for r in rows if r.get("decision") in DECISIONS and r.get("action_key") in canonical
              and all(r.get(k)==v for k,v in canonical[r["action_key"]].items())
              and r.get("period_start")==record["period_start"] and r.get("period_end")==record["period_end"]]
    return {"status": "available", "candidates": items,
            "history": [_public(r) for r in rows[:LIMIT]], "truncated": len(rows)>LIMIT}


async def register(cid, aid, uid, author, action_key, decision, *, source_scope=None):
    from .strategic_report import _record, _existing, require_scoped_version
    record = await _record(cid, aid)
    if source_scope is not None and not source_scope.accepts(record):
        raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
    captured = await _existing(cid, aid)
    if not captured:
        raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
    if source_scope is not None:
        require_scoped_version(record,captured,source_scope)
    item = next((x for x in candidates(record, captured["evidence"]) if x["action_key"] == action_key), None)
    if item is None or decision not in DECISIONS:
        raise StudioError("STRATEGIC_DECISION_INVALID")
    previous = await sb_select(TABLE, filters={"client_id": f"eq.{cid}", "analysis_id": f"eq.{aid}",
                               "action_key": f"eq.{action_key}"}, order="recorded_at.desc,id.desc", limit=1)
    # Do not duplicate the current declaration on a repeated click.
    if not previous or previous[0].get("decision") != decision:
        saved = await sb_insert(TABLE, {**item, "client_id": cid, "analysis_id": aid, "decision": decision,
            "author_id": uid, "author_name": str(author or "Equipe")[:120],
            "period_start": record["period_start"], "period_end": record["period_end"]})
        if not saved:
            raise StudioError("STRATEGIC_SAVE_FAILED")
    return await state(cid, aid, **({"source_scope":source_scope} if source_scope is not None else {}))


def _comparison(row, snapshot, start, end):
    """Only observed before/after values, never a measured causal effect."""
    baseline = row.get("baseline") or {}
    if row.get("decision") != "completed" or baseline.get("source") != "commerce":
        return None
    try:
        recorded = datetime.fromisoformat(row["recorded_at"].replace("Z", "+00:00")).astimezone(SP).date()
        old_start, old_end = date.fromisoformat(row["period_start"]), date.fromisoformat(row["period_end"])
        if recorded >= start or old_end >= start or (old_end-old_start) != (end-start):
            return None
    except (ValueError, TypeError, KeyError):
        return None
    current = metric_baseline({"metrics_snapshot": snapshot.get("metrics"), "sources": snapshot.get("sources")}, row["metric_id"])
    if not current or not finite(baseline.get("value")):
        return None
    if not all(baseline.get(k) and baseline[k] == current.get(k) for k in ("provider", "kpi_source", "source", "format")):
        return None
    if not (baseline.get("covered") and current.get("covered") and str(baseline.get("coverage_end") or "")[:10] >= old_end.isoformat() and str(current.get("coverage_end") or "")[:10] >= end.isoformat()):
        return None
    return {"before": baseline["value"], "after": current["value"], "format": current["format"],
            "label": current["label"], "source": current["source"],
            "limitation": "Indicadores de períodos de igual duração e mesma origem declarada. A variação não mede o efeito da ação; continuidade da conta não foi certificada."}


async def prior_context(cid, start, end, snapshot):
    """As-of the closed period; no decisions made later leak into old reports."""
    cutoff = datetime.combine(end+timedelta(days=1), time.min, SP).isoformat()
    try:
        rows = await sb_select(TABLE, filters={"client_id": f"eq.{cid}", "period_end": f"lt.{start.isoformat()}",
                               "recorded_at": f"lt.{cutoff}"}, order="recorded_at.desc,id.desc", limit=LIMIT+1)
    except Exception:
        return {"status": "unavailable", "items": [], "truncated": False}
    accepted = []
    for row in rows[:LIMIT]:
        try:
            if row.get("client_id") != cid or date.fromisoformat(row["period_end"]) >= start or datetime.fromisoformat(row["recorded_at"].replace("Z","+00:00")) >= datetime.fromisoformat(cutoff):
                continue
        except (TypeError, ValueError, KeyError):
            continue
        accepted.append(row)
    items = []
    for row in _latest(accepted)[:10]:
        item = {k: row.get(k) for k in ("analysis_id", "action_key", "decision", "recommendation", "metric_id", "period_start", "period_end", "recorded_at")}
        item["comparison"] = _comparison(row, snapshot, start, end)
        items.append(item)
    return {"status": "available", "items": items, "truncated": len(rows)>LIMIT or len(_latest(accepted))>10}


def model_context(memory):
    # Human decisions are editorial context only, not fresh numeric evidence.
    from mcp_readonly.tools import business_text
    return [{"recommendation": text, "decision": item["decision"]}
            for item in memory.get("items") or [] if item.get("decision") in DECISIONS
            and (text := business_text(item.get("recommendation"), 320))]
