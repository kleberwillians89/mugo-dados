"""Tenant-scoped inventory of persisted source evidence for internal consumers."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from .commercial_modules import resolve_tenant_modules
from .data_health import client_data_health
from .ig_supabase import sb_select
from .periods import resolve_period
from .team_access import member_access
from .tenant import get_client_role, require_client_read, require_user_id


@dataclass(frozen=True)
class Dataset:
    table: str
    timestamp: str
    kind: str | None = None
    provider_filter: str | None = None


@dataclass(frozen=True)
class Source:
    module: str | None
    permission: str
    datasets: tuple[Dataset, ...] = ()
    providers: tuple[str, ...] = ()
    integration: str | None = None
    action: str | None = None


SOURCES = {
    "brand_context": Source(None, "brand_ai", (Dataset("studio_brand_profiles", "updated_at"),)),
    "planning_goals": Source("planning", "tasks", (
        Dataset("studio_projects", "updated_at", "planejamento"), Dataset("client_goals", "updated_at"),
    )),
    "crm": Source("crm", "customers", (Dataset("relationship_contacts", "last_synced_at"),)),
    "ecommerce": Source("ecommerce", "ecommerce", (
        Dataset("shopify_orders", "created_at_shopify"), Dataset("fbits_orders", "order_date"),
    ), providers=("shopify", "fbits")),
    "sales_attribution": Source("crm", "origins", providers=("shopify", "fbits", "ga4")),
    "paid_media": Source("media", "media", (Dataset("channel_daily_metrics", "metric_date", provider_filter="in.(tiktok_ads,pinterest_ads,linkedin_ads)"),), providers=("meta_ads", "google_ads"), action="campaign_management"),
    "whatsapp": Source("whatsapp", "origins", (Dataset("whatsapp_threads", "last_inbound_at"),),
                       integration="whatsapp", action="message_send"),
    "email_marketing": Source("email_marketing", "customers", (Dataset("email_campaigns", "updated_at"),),
                              integration="email", action="campaign_send"),
    "lead_capture": Source(None, "customers", (Dataset("lead_capture_events", "created_at"),),
                           integration="capture"),
    "social_media": Source("social_media", "social_media", (Dataset("channel_daily_metrics", "metric_date", provider_filter="in.(tiktok,pinterest,linkedin)"),), providers=("instagram", "instagram_content"),
                           action="publication"),
    "clipping": Source("clipping", "clipping", (Dataset("studio_clippings", "created_at"),)),
    "radar": Source("clipping", "clipping"),
    "benchmark": Source("benchmark", "clipping", (Dataset("benchmark_ig_snapshots", "collected_at"),)),
    "library": Source(None, "calendar", (Dataset("studio_library", "created_at"),)),
    "calendar_work_history": Source(None, "calendar", (
        Dataset("studio_calendar_items", "updated_at"), Dataset("studio_item_events", "created_at"),
    )),
    "events_production": Source(None, "tasks", (Dataset("studio_projects", "updated_at", "evento"),)),
}


async def _latest(client_id: str, dataset: Dataset, gate: asyncio.Semaphore) -> dict[str, Any]:
    filters = {"client_id": f"eq.{client_id}"}
    if dataset.kind:
        filters["kind"] = f"eq.{dataset.kind}"
    if dataset.provider_filter:
        filters["provider"] = dataset.provider_filter
    try:
        async with gate:
            rows = await sb_select(dataset.table, select=f"client_id,{dataset.timestamp}",
                                   filters=filters, order=f"{dataset.timestamp}.desc.nullslast", limit=1)
    except Exception:
        return {"dataset": dataset.table, "availability": "unknown", "last_data_at": None}
    valid = [row for row in rows if row.get("client_id") == client_id]
    return {"dataset": dataset.table, "availability": "observed" if valid else "not_observed",
            "last_data_at": valid[0].get(dataset.timestamp) if valid else None}


async def _integration(client_id: str, kind: str) -> dict[str, Any]:
    try:
        if kind == "whatsapp":
            from .whatsapp_native import active_number_ids
            from .whatsapp_sources import bridge_for
            if await active_number_ids(client_id):
                return {"configuration": "configured", "operational_state": "active_registration"}
            if bridge_for(client_id):
                return {"configuration": "configured", "operational_state": "unknown"}
            # Existing organization-level CRM connections cannot be disproved locally.
            return {"configuration": "unknown", "operational_state": "unknown"}
        if kind == "email":
            from .email_marketing import get_settings
            from .email_resend import configured, send_enabled
            settings = await get_settings(client_id)
            return {"configuration": "configured" if configured() and settings.get("from_email") else "not_configured",
                    "operational_state": "unknown" if send_enabled() else "sending_disabled"}
        rows = await sb_select("lead_capture_sources", select="client_id", limit=1,
                               filters={"client_id": f"eq.{client_id}", "active": "eq.true"})
        return {"configuration": "configured" if any(r.get("client_id") == client_id for r in rows) else "not_observed",
                "operational_state": "unknown"}
    except Exception:
        return {"configuration": "unknown", "operational_state": "unknown"}


def _provider_evidence(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "dataset": row["dataset"], "provider": row["provider"],
        "availability": "observed" if row.get("last_data_at") else "unknown",
        "last_data_at": row.get("last_data_at"), "freshness": row["state"],
        "coverage_end": row.get("coverage_end"), "last_successful_sync_at": row.get("last_successful_sync_at"),
        "period_coverage_verified": bool(row.get("coverage_end") and row.get("requested_end")
                                         and row["coverage_end"] >= row["requested_end"]),
        "configuration": ("unknown" if row.get("error_code") in {"FRESHNESS_READ_FAILED", "CONNECTION_AMBIGUOUS"}
                          else "configured" if row["connected"] else "not_observed"),
        "reason": row.get("error_code"),
    }


async def inventory(client_id: str, authorization: str | None, *, start: str, end: str) -> dict[str, Any]:
    """Return metadata only. Permissions are advisory and never authorize execution."""
    if not client_id or not client_id.strip():
        raise HTTPException(422, "Informe a empresa explicitamente.")
    cid = await require_client_read(client_id, authorization)
    uid = await require_user_id(authorization)
    role = await get_client_role(cid, authorization)
    privileged = role in {"platform_admin", "agency_admin", "account_manager"}
    access = None if privileged else await member_access(cid, uid)
    if access and access["status"] != "active":
        raise HTTPException(403, "Acesso inativo nesta empresa.")
    codes = (access or {}).get("codes", ())
    visible = {key: source for key, source in SOURCES.items()
               if privileged or f"{source.permission}.view" in codes}
    period = resolve_period(start=start, end=end)
    if (period.end - period.start).days > 365:
        raise HTTPException(422, "Informe um período de até 366 dias.")
    start, end = period.start.isoformat(), period.end.isoformat()
    gate = asyncio.Semaphore(6)

    async def health():
        if any(source.providers for source in visible.values()):
            try:
                result = await client_data_health(cid, start, end)
                if result.get("client_id") == cid:
                    return {row["provider"]: _provider_evidence(row) for row in result["sources"]}
            except Exception:
                pass
        return {}

    commercial, evidence_by_provider = await asyncio.gather(resolve_tenant_modules(cid), health())

    async def describe(key: str, source: Source) -> dict[str, Any]:
        evidence = list(await asyncio.gather(*(_latest(cid, dataset, gate) for dataset in source.datasets)))
        evidence.extend(evidence_by_provider.get(provider, {
            "provider": provider, "availability": "unknown", "configuration": "unknown",
        }) for provider in source.providers)
        if source.integration:
            integration = await _integration(cid, source.integration)
        elif source.providers:
            integration = {"configuration": "per_provider", "operational_state": "per_provider"}
        else:
            integration = {"configuration": "not_applicable", "operational_state": "not_applicable"}
        commercial_state = (
            "not_catalogued" if source.module is None else "unknown" if commercial.get("resolution_error")
            else "available" if source.module in commercial["commercial_modules"] else "not_in_plan"
        )
        observed = any(row["availability"] == "observed" for row in evidence)
        edit = privileged or f"{source.permission}.edit" in codes
        return {
            "source": key,
            "commercial": {"module": source.module, "state": commercial_state, "basis": commercial["source"]},
            "integration": integration,
            "data": {"availability": "observed" if observed else "unknown" if not evidence or any(
                row["availability"] == "unknown" for row in evidence) else "not_observed",
                "quality": "unknown", "sufficiency": "depends_on_use_case", "datasets": evidence},
            "permissions": {"view": True, "module_edit": edit},
            "capabilities": {
                "consult": {"state": "available", "reason": "effective_read_scope"},
                "recommend": {"state": "candidate" if observed else "unknown",
                              "reason": "evaluate_signal_requirements" if observed else "no_verified_data_evidence"},
                "execute": {"state": "requires_operation_check" if source.action and edit else
                            "not_permitted" if source.action else "not_assessed", "operation_family": source.action},
            },
        }

    sources = await asyncio.gather(*(describe(key, source) for key, source in visible.items()))
    return {"contract_version": 1, "client_id": cid, "period": {"start": start, "end": end}, "sources": sources}
