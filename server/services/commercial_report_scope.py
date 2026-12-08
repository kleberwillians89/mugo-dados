"""Initial source-scoped report input, for controlled tests only.

A source is granted by both the tenant contract and the user's read codes.
No broad executive snapshot, business memory, prior analysis or external
research is loaded and subsequently redacted. The persisted read model is
projected to specific columns before it is queried. This is not an HTTP grant.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from math import isfinite
from typing import Iterable

from .ig_supabase import sb_select

SCOPE_VERSION = "commercial-report-v1"
SCOPE_KEY = "commercial_report_scope"

# Independent source definitions, not cross-source KPIs.
# Do not infer commerce from Shopify when the actual provider may be Wake.
METRICS = {
    "ga4": ("google", "google.view", "ga4_sessions", "sessions", "Sessões", "Google Analytics 4", "integer"),
    "meta": ("meta", "meta.view", "meta_spend", "meta_investment", "Investimento Meta", "Meta Ads", "currency"),
    "google_ads": ("google", "google.view", "google_ads_spend", "google_ads_investment", "Investimento Google Ads", "Google Ads", "currency"),
}
EVIDENCE = {
    "comments": ("engagement", "engagement.view"),
    "clipping": ("clipping", "clipping.view"),
    "benchmark": ("benchmark", "clipping.view"),
}


@dataclass(frozen=True)
class ReportScope:
    sources: tuple[str, ...]

    def __post_init__(self):
        if self.sources != tuple(sorted(set(self.sources))) or not set(self.sources) <= (METRICS.keys() | EVIDENCE.keys()):
            raise ValueError("invalid_commercial_report_scope")

    @property
    def marker(self) -> str:
        return SCOPE_VERSION + ":" + ",".join(self.sources)

    def accepts(self, record: dict) -> bool:
        return (record.get("data_quality") or {}).get(SCOPE_KEY) == self.marker


def resolve_scope(modules: Iterable[str], codes: Iterable[str]) -> ReportScope:
    contracted, permissions = set(modules), set(codes)
    if "reports" not in contracted or "social_report.view" not in permissions:
        raise PermissionError("report_not_authorized")
    return ReportScope(tuple(sorted(
        source for source, (module, code, *_) in {**METRICS, **EVIDENCE}.items()
        if module in contracted and code in permissions
    )))


async def scope_for_authorized_request(client_id: str, user_id: str, *, generation: bool=False, edit: bool=False):
    """Only after canonical HTTP tenant authorization; no scope from the browser."""
    from fastapi import HTTPException
    from .commercial_access import pilot_selected, contract_for
    from .commercial_delegation import project_codes
    from .member_departments import global_department_admin
    from .team_access import _member_access, REPORT_GENERATE
    if not pilot_selected(client_id):
        return None
    try:
        if await global_department_admin(user_id):
            return None
        access=await _member_access(client_id,user_id,fresh=True)
        if not access or access["status"]!="active":
            raise HTTPException(403,"Seu usuário não tem acesso ativo nesta empresa.")
        if access["role"]=="account_manager":
            return None
        contract=await contract_for(client_id,fresh=True)
        if contract is None:
            return None
        codes=project_codes(contract["module_keys"],access["codes"])
        scope=resolve_scope(contract["module_keys"],codes)
        if edit and "social_report.edit" not in codes:
            raise HTTPException(403,"Seu usuário não tem autorização para editar o relatório.")
        if generation and (REPORT_GENERATE not in codes or not set(scope.sources)&METRICS.keys()):
            raise HTTPException(403,"A geração exige autorização explícita e uma fonte de indicadores disponível no escopo contratado.")
        return scope
    except HTTPException:
        raise
    except PermissionError:
        raise HTTPException(403,"Relatório indisponível para os módulos e permissões desta empresa.") from None
    except Exception:
        raise HTTPException(503,"Não foi possível verificar o escopo autorizado do relatório.") from None


def _period_value(rows, field, start, end):
    values = {}
    invalid = False
    for row in rows:
        day = str(row.get("metric_date") or "")
        if not start.isoformat() <= day <= end.isoformat():
            continue
        value = row.get(field)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value < 0 or day in values:
            invalid = True
            continue
        values[day] = value
    expected = (end-start).days+1
    count = len(values)
    complete = count == expected and not invalid
    # Do not treat missing days or ambiguous rows as zero or confirmed totals.
    value = sum(values.values()) if complete else None
    return value, {
        "coverage_start": min(values, default=None), "coverage_end": max(values, default=None),
        "covered_days": count, "expected_days": expected,
        "is_partial": not complete, "completeness": "daily_projection" if complete else "unknown",
    }


async def collect_snapshot(client_id, start, end, scope: ReportScope):
    from .intelligence import _metric
    from .strategic_report import _period
    start, end = _period({"period_start":start, "period_end":end})
    days = (end-start).days+1
    previous_end = start-timedelta(days=1)
    previous_start = start-timedelta(days=days)
    selected = {key: METRICS[key] for key in scope.sources if key in METRICS}
    fields = ["client_id", "metric_date", *sorted({spec[2] for spec in selected.values()})]
    if selected:
        rows = await sb_select("dashboard_daily_metrics", select=",".join(fields),
            filters={"client_id":f"eq.{client_id}", "and":f"(metric_date.gte.{previous_start.isoformat()},metric_date.lte.{end.isoformat()})"},
            order="metric_date.asc", limit=days*2+1)
        rows = [r for r in rows if r.get("client_id") == client_id]
    else:
        rows = []
    metrics, sources = [], []
    for source, (_, _, field, mid, label, source_label, fmt) in selected.items():
        value, coverage = _period_value(rows, field, start, end)
        prior, _ = _period_value(rows, field, previous_start, previous_end)
        variation = (value-prior)/prior*100 if value is not None and prior not in (None,0) else None
        sources.append({"id":source,"label":source_label,"status":"available" if value is not None else "partial" if coverage["covered_days"] else "not_observed",
                        "data_max_available":coverage["coverage_end"],"last_sync_at":None,"coverage":coverage})
        metrics.append(_metric(mid,label,value,fmt=fmt,status="confirmed" if value is not None else "unavailable",
                                source=source,previous=prior,variation=variation))
    available = sum(m["value"] is not None for m in metrics)
    quality = round(100*available/len(metrics)) if metrics else 0
    return {"client":{"id":client_id,"name":"Empresa ativa"},
            "period":{"start":start.isoformat(),"end":end.isoformat(),"days":days,
                      "previous_start":previous_start.isoformat(),"previous_end":previous_end.isoformat()},
            "sources":sources,"metrics":metrics,
            "quality":{"score":quality,"status":"good" if quality>=75 else "partial" if quality>=40 else "limited",
                       "available_sources":available,"total_sources":len(sources),"errors":0,
                       "message":"Somente fontes autorizadas com cobertura diária observada; atualização integral não certificada.",
                       SCOPE_KEY:scope.marker},
            "crossings":[],"top_campaigns":[],"campaign_context_status":"not_requested",
            "business_context":{"available":False},"external_research":{"status":"not_requested","provider":None},
            "commerce_context":None,"executive_context":None,"historical_context":None}
