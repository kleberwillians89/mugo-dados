"""Bounded evidence for the media analysis. Account and source identities stay explicit."""
import asyncio
import os
import re
from datetime import date, datetime, timedelta, timezone

from .business_context import load_business_context
from .google_ads import resolve_google_ads_context
from .google_oauth import _google_ads_search_rows, get_google_access_token
from .ig_supabase import sb_select
from .intelligence import _read_model_executive_context
from .media_live_read import google_campaigns
from .studio_calendar import list_items
from .studio_client import client_items


async def google_evidence(client_id: str, start: date, end: date) -> dict:
    context = await resolve_google_ads_context(client_id)
    rows = await sb_select("google_ads_daily_stats", filters={
        "client_id": f"eq.{client_id}", "connection_id": f"eq.{context.connection_id}",
        "customer_id": f"eq.{context.customer_id}",
        "and": f"(stat_date.gte.{start.isoformat()},stat_date.lte.{end.isoformat()})",
    }, limit=5000, order="stat_date.desc")
    source = {
        "account_id": context.customer_id,
        "status": "available" if rows else "no_data",
        "through": rows[0]["stat_date"] if rows else None,
        "period": {"since": start.isoformat(), "until": end.isoformat()},
        "campaigns": [
            {"id": item["id"], "name": item["campanha"][:200],
             "metrics": item["desde_o_inicio"], "last_7_days": item["ultimos_7_dias"]}
            for item in google_campaigns(rows, end)[:30]
        ],
        "rows_truncated": len(rows) == 5000,
        "attribution": "Google Ads",
    }
    developer_token = os.getenv("GOOGLE_ADS_DEVELOPER_TOKEN", "").strip()
    version = os.getenv("GOOGLE_ADS_API_VERSION", "v25").strip()
    source["native_status"] = "unavailable"
    source["native_recommendations"] = []
    if not re.fullmatch(r"v[0-9]+", version):
        return source
    try:
        token = await get_google_access_token(client_id, context.connection_id)
        recommendations, error = await asyncio.wait_for(_google_ads_search_rows(
            customer_id=context.customer_id, login_customer_id=context.login_customer_id,
            query="SELECT recommendation.resource_name, recommendation.type, recommendation.campaign "
                  "FROM recommendation WHERE recommendation.dismissed = FALSE LIMIT 30",
            token=token, developer_token=developer_token, api_version=version,
        ), timeout=12)
        if error:
            return source
        source["native_status"] = "available"
        source["native_read_at"] = datetime.now(timezone.utc).isoformat()
        source["native_recommendations"] = [
            {"id": item["resourceName"], "type": item["type"], "campaign": item.get("campaign")}
            for row in recommendations if isinstance((item := row.get("recommendation")), dict)
            and str(item.get("resourceName", "")).startswith(f"customers/{context.customer_id}/recommendations/")
            and isinstance(item.get("type"), str)
        ]
    except Exception:
        pass
    return source


async def strategic_evidence(client_id: str, start: date, end: date) -> dict:
    duration = end - start + timedelta(days=1)
    results = await asyncio.gather(
        _read_model_executive_context(client_id, start, end, start - duration, start - timedelta(days=1), include_media=False),
        load_business_context(client_id),
        _client_calendar(client_id, end.replace(day=1)),
        _wake_sales(client_id, start, end),
        _crm_sales(client_id, start, end),
        _ga4_attribution(client_id, start, end),
        return_exceptions=True,
    )
    projections, brand, calendar, wake, crm, ga4 = results
    return {
        "shopify_sales": projections.get("shopify") if isinstance(projections, dict) else None,
        "ga4_analytics": projections.get("ga4") if isinstance(projections, dict) else None,
        "brand": brand if isinstance(brand, dict) else None,
        "calendar": [
            {key: item.get(key) for key in ("scheduled_at", "format", "status", "title")}
            for item in calendar[:12]
        ] if isinstance(calendar, list) else None,
        "wake_sales": wake if isinstance(wake, dict) else None,
        "crm_sales": crm if isinstance(crm, dict) else None,
        "ga4_attribution": ga4 if isinstance(ga4, dict) else None,
    }


async def _wake_sales(client_id: str, start: date, end: date) -> dict:
    from .fbits_reporting import build_fbits_summary, resolve_fbits_period
    connections = await sb_select(
        "integration_connections", select="id", limit=1,
        filters={"client_id": f"eq.{client_id}", "provider": "eq.fbits", "status": "in.(connected,updated,stale)"},
    )
    if not connections:
        return {"status": "unavailable"}
    period = resolve_fbits_period(start=start.isoformat(), end=end.isoformat())
    result = await build_fbits_summary(client_id=client_id, period=period)
    summary = result.get("summary") or {}
    return {
        "status": result.get("data_status"),
        "source": result.get("kpi_source"),
        "synced_at": result.get("last_sync_at"),
        "net_revenue": summary.get("receita_oficial") if result.get("data_available") else None,
        "orders": summary.get("pedidos") if result.get("data_available") else None,
    }


async def _crm_sales(client_id: str, start: date, end: date) -> dict:
    from .customer_journey import EVENTS, RUNS
    runs = await sb_select(RUNS, select="built_at", filters={"client_id": f"eq.{client_id}"}, limit=1)
    if not runs:
        return {"status": "unavailable"}
    rows = await sb_select(EVENTS, select="value", filters={
        "client_id": f"eq.{client_id}", "source": "eq.crm",
        "and": f"(at.gte.{start.isoformat()},at.lt.{(end + timedelta(days=1)).isoformat()})",
    }, limit=2000)
    return {
        "status": "partial" if rows else "unknown",
        "tracked_sales": len(rows) or None,
        "truncated": len(rows) == 2000,
        "synced_at": runs[0].get("built_at"),
    }


async def _ga4_attribution(client_id: str, start: date, end: date) -> dict:
    from .ga4_connections import resolve_ga4_connection_context
    from .ga4_reporting import build_ga4_campaigns_report, resolve_ga4_report_period
    connection = await resolve_ga4_connection_context(client_id)
    period = resolve_ga4_report_period(start=start.isoformat(), end=end.isoformat())
    result = await build_ga4_campaigns_report(client_id=client_id, property_id=connection.property_id, period=period, include_meta=False)
    rows = result.get("items") or []
    return {"status": "available" if rows else "unknown", "campaigns": rows[:16], "property_id": connection.property_id}


async def meta_native_evidence(client_id: str, account_id: str | None) -> dict:
    from .meta_ad_publisher import _ad_account, _graph
    result = {"native_status": "unavailable", "native_recommendations": []}
    if not account_id:
        return result
    try:
        account = await _ad_account(client_id)
        if account["act"] != account_id:
            return result
        response = await asyncio.wait_for(_graph(
            "GET", f"/{account_id}/recommendations", token=account["token"],
            params={"fields": "recommendations", "limit": 10},
        ), timeout=12)
        data = response.get("data")
        if not isinstance(data, list):
            return result
        collected = []
        for record in data:
            if not isinstance(record, dict):
                continue
            items = record.get("recommendations") or []
            if not isinstance(items, list):
                continue
            for item in items[:30]:
                if not isinstance(item, dict):
                    continue
                values = {
                    field: str(item[field])[:250] for field in (
                        "id", "name", "recommendation_name", "recommendation_type",
                        "campaign_id", "title", "description",
                    ) if isinstance(item.get(field), (str, int))
                }
                if values:
                    collected.append(values)
                if len(collected) >= 30:
                    break
            if len(collected) >= 30:
                break
        return {
            "native_status": "available" if not data or collected else "unsupported_payload",
            "native_read_at": datetime.now(timezone.utc).isoformat(),
            "native_recommendations": collected,
        }
    except Exception:
        return result


async def _client_calendar(client_id: str, month: date) -> list:
    items = await list_items(client_id, month)
    return await client_items(client_id, items)
