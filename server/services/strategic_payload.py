"""Report-only input curation. No AI, IO, sampling or re-computation.

The canonical snapshot and frozen evidence are unchanged. Repeated row keys
are transmitted once, with explicit columns; missing fields remain missing.
"""
from copy import deepcopy
import hashlib
import json
import os

VERSION = "strategic-context-v2"
TABLE_KEYS = ("columns", "rows")
TABLE_INSTRUCTIONS = """
As tabelas compactas têm columns (nomes dos campos) e rows (valores na mesma
ordem). Cada linha é um registro; quando existe additional_fields, seu objeto
contém os demais campos daquele registro. Null continua significando dado
indisponível, não zero. Use os IDs originais das tabelas, sem abreviar.
O histórico é fornecido uma única vez em historical_context. Pesquisa externa
atual não foi solicitada para este período fechado; use as evidências
persistidas do relatório, sem inferir ausência de atividade de mercado.
"""

def enabled():
    return os.getenv("STRATEGIC_REPORT_COMPACT_CONTEXT", "1").strip().lower() not in {"0", "off", "false"}

def encoded(value, *, compact=True):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":") if compact else None)

def size(value, *, compact=True):
    return len(encoded(value, compact=compact).encode("utf-8"))

def _pack_rows(items):
    if not isinstance(items, list) or len(items) < 3 or not all(isinstance(row, dict) for row in items):
        return items
    # Use insertion order for clarity and never conflate absent fields with null.
    columns = [key for key in items[0] if all(key in row for row in items)]
    if len(columns) < 3 or "additional_fields" in columns:
        return items
    extra = any(set(row) != set(columns) for row in items)
    rows = [[row[key] for key in columns] + ([{k: v for k, v in row.items() if k not in columns}] if extra else []) for row in items]
    table = {"columns": columns + (["additional_fields"] if extra else []), "rows": rows}
    return table if size(table) < size(items) else items

def _expand_rows(table):
    """Used by tests and local verification, not a model call."""
    if not isinstance(table, dict) or set(table) != set(TABLE_KEYS):
        return table
    columns = table["columns"]
    expanded = []
    for values in table["rows"]:
        row = dict(zip(columns, values))
        row.update(row.pop("additional_fields", {}))
        expanded.append(row)
    return expanded

def compact(payload):
    result = deepcopy(payload)
    operation = result.get("real_operation")
    if isinstance(operation, dict) and "historical_context" in operation and operation["historical_context"] == result.get("historical_context"):
        del operation["historical_context"]
    # Pack only known, homogeneous domain record lists; never arbitrary text.
    for key in ("metrics", "sources", "top_campaigns"):
        if key in result:
            result[key] = _pack_rows(result[key])
    policy = result.get("analysis_policy")
    if isinstance(policy, dict) and "metric_changes" in policy:
        policy["metric_changes"] = _pack_rows(policy["metric_changes"])
    history = result.get("historical_context")
    if isinstance(history, dict):
        for context in (history, history.get("instagram_content_context"), history.get("instagram_story_context")):
            if isinstance(context, dict) and "monthly_summary" in context:
                context["monthly_summary"] = _pack_rows(context["monthly_summary"])
    return result

def expand(payload):
    result = deepcopy(payload)
    for key in ("metrics", "sources", "top_campaigns"):
        if key in result:
            result[key] = _expand_rows(result[key])
    policy = result.get("analysis_policy")
    if isinstance(policy, dict) and "metric_changes" in policy:
        policy["metric_changes"] = _expand_rows(policy["metric_changes"])
    history = result.get("historical_context")
    if isinstance(history, dict):
        for context in (history, history.get("instagram_content_context"), history.get("instagram_story_context")):
            if isinstance(context, dict) and "monthly_summary" in context:
                context["monthly_summary"] = _expand_rows(context["monthly_summary"])
    return result

def _coverage_identity(payload):
    """Ignore job timestamps only when explicit source coverage determines compatibility."""
    stable = deepcopy(payload)
    sources = stable.get("sources") or []
    active = [s for s in sources if s.get("status") in {"available", "partial"}]
    if not active or not all(s.get("data_max_available") for s in active):
        return stable
    for source in sources:
        source.pop("last_sync_at", None)
        coverage = source.get("coverage")
        if isinstance(coverage, dict):
            coverage.pop("last_sync_at", None)
            coverage.pop("projection_success_at", None)
    operation = stable.get("real_operation") or {}
    for section in (operation, operation.get("previous_period") or {}):
        for key in ("shopify", "meta", "google_ads", "ga4", "instagram"):
            provider = section.get(key)
            if not isinstance(provider, dict):
                continue
            provider.pop("last_success_at", None)
            coverage = provider.get("coverage")
            if isinstance(coverage, dict):
                coverage.pop("last_sync_at", None)
                coverage.pop("projection_success_at", None)
    policy = stable.get("analysis_policy") or {}
    policy.pop("source_sync_spread_hours", None)
    return stable

def fingerprint(payload, frozen_input, *, analysis_version):
    # The full semantic input matters, including coverage, historic values,
    # provenance, editorial context and frozen source evidence.
    stable = _coverage_identity(payload)
    canonical = {"version": VERSION, "analysis_version": analysis_version,
                 "payload": stable, "frozen": frozen_input}
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()

def report_sizes(before, after):
    # Only byte counts; no prompt, tenant content or estimated provider tokens.
    return {"before_bytes": size(before, compact=False), "after_bytes": size(after),
            "blocks": {key: {"before": size(before[key], compact=False), "after": size(after[key]) if key in after else 0}
                       for key in before}}
