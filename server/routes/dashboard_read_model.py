"""Compatibility bridge: browser dashboard reads through the authenticated API.

The caller's bearer is forwarded to PostgREST, not the service-role bearer.
The existing RLS (including 000204) remains the final authority on every page.
This route is deliberately NOT admitted to the independent commercial pilot.
"""
from __future__ import annotations

from datetime import date

import httpx
from fastapi import APIRouter, Header, HTTPException, Query, Response

from services import auth, ig_supabase
from services.tenant import require_client_read

router = APIRouter(tags=["dashboard-read-model"])

# A fixed projection: do not silently expose future database columns.
DAILY = (
    "client_id,metric_date,updated_at,shopify_net_revenue,shopify_gross_revenue,"
    "shopify_orders,shopify_paid_orders,shopify_customers,shopify_customer_keys,shopify_refunds,"
    "shopify_orders_created,shopify_orders_non_cancelled,shopify_pending_orders,shopify_sales_revenue,"
    "meta_spend,meta_attributed_revenue,meta_purchases,meta_impressions,meta_reach,meta_clicks,"
    "meta_link_clicks,meta_video_views,google_ads_spend,google_ads_conversion_value,"
    "google_ads_conversions,google_ads_impressions,google_ads_clicks,ga4_sessions,ga4_users,"
    "ga4_revenue,ga4_purchases,ga4_events,instagram_reach,instagram_impressions,"
    "instagram_interactions,instagram_profile_views,instagram_website_clicks,instagram_followers"
)
RESOURCES = {
    "daily": ("dashboard_daily_metrics", DAILY, "metric_date.asc"),
    "sources": ("dashboard_source_snapshots",
                "client_id,provider,last_success_at,data_max_available,data_min_available,updated_at", "provider.asc"),
    "campaigns": ("dashboard_campaign_metrics",
                  "client_id,metric_date,provider,campaign_id,campaign_name,status,spend,revenue,"
                  "conversion_value,conversions,impressions,reach,clicks,link_clicks,updated_at",
                  "metric_date.asc,provider.asc,campaign_id.asc"),
    "products": ("dashboard_product_metrics",
                 "client_id,metric_date,product_id,product_title,variant,quantity,orders,net_revenue,updated_at",
                 "metric_date.asc,product_id.asc,variant.asc"),
}


@router.get("/api/clients/{client_id}/dashboard/read-model/{resource}")
async def dashboard_read_model(
    client_id: str, resource: str, response: Response,
    start: date = Query(...), end: date = Query(...),
    offset: int = Query(0, ge=0, le=199999),
    limit: int = Query(1000, ge=1, le=1000),
    authorization: str | None = Header(default=None),
):
    # Claim inspection is only a restriction. Auth and PostgREST separately
    # verify the actual token. Never pass through a privileged role or fall
    # back to a service bearer when the caller's JWT is missing.
    token = auth._bearer_token(authorization)
    claims = auth._decode_jwt_claims_no_verify(token) if token else None
    if not claims or claims.get("role") != "authenticated":
        raise HTTPException(401, "Autenticação obrigatória.")
    cid = await require_client_read(client_id, authorization)
    if cid != client_id:
        raise HTTPException(403, "Empresa não autorizada.")
    if resource not in RESOURCES:
        raise HTTPException(404, "Recurso de indicadores desconhecido.")
    if end < start or (end - start).days > 3660:
        raise HTTPException(400, "Período inválido.")
    table, columns, order = RESOURCES[resource]
    params = {"client_id": f"eq.{cid}", "select": columns, "order": order,
              "limit": str(limit), "offset": str(offset)}
    if resource != "sources":
        params["and"] = f"(metric_date.gte.{start.isoformat()},metric_date.lte.{end.isoformat()})"
    anon_key = ig_supabase._env("SUPABASE_ANON_KEY")
    if not anon_key:
        raise HTTPException(503, "A leitura autenticada dos indicadores ainda não está configurada.")
    # Use the existing connection pool, replacing BOTH privileged headers.
    headers = {"Authorization": f"Bearer {token}", "apikey": anon_key}
    safe = ig_supabase.mcp_safe_errors.set(True)
    try:
        rows = await ig_supabase._request("GET", f"/{table}", params=params, headers=headers, timeout=20)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (401, 403):
            raise HTTPException(exc.response.status_code, "Acesso aos indicadores não autorizado.") from exc
        raise HTTPException(502, "Não foi possível ler os indicadores.") from exc
    except Exception as exc:
        raise HTTPException(503, "Não foi possível ler os indicadores.") from exc
    finally:
        ig_supabase.mcp_safe_errors.reset(safe)
    if not isinstance(rows, list) or len(rows) > limit or any(
        not isinstance(row, dict) or row.get("client_id") != cid for row in rows
    ):
        raise HTTPException(502, "Resposta inválida dos indicadores.")
    keys = set(columns.split(","))
    response.headers["Cache-Control"] = "private, no-store"
    return {"rows": [{k: v for k, v in row.items() if k in keys} for row in rows]}
