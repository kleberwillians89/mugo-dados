"""Read and manage campaigns on the company's selected Google Ads account."""
import re

import httpx
from fastapi import HTTPException

from .google_ad_publisher import _headers, _version
from .google_ads import resolve_google_ads_context
from .google_oauth import get_google_access_token
from .ig_supabase import sb_select

FIELDS = (
    "campaign.id, campaign.name, campaign.status, campaign.campaign_budget, "
    "campaign.advertising_channel_type, campaign_budget.amount_micros, "
    "campaign_budget.explicitly_shared, customer.currency_code"
)


async def _session(client_id: str) -> tuple[str, str, dict]:
    context = await resolve_google_ads_context(client_id)
    token = await get_google_access_token(client_id, context.connection_id)
    return context.customer_id, (
        f"https://googleads.googleapis.com/{_version()}/customers/{context.customer_id}/googleAds"
    ), _headers(token, context.login_customer_id)


async def _search(client_id: str, campaign_id: str | None = None) -> tuple[str, list[dict]]:
    if campaign_id is not None and not re.fullmatch(r"[0-9]{1,32}", campaign_id):
        raise HTTPException(404, "Campanha Google Ads não encontrada.")
    account_id, url, headers = await _session(client_id)
    condition = f"campaign.id = {campaign_id}" if campaign_id else "campaign.status IN ('ENABLED', 'PAUSED')"
    query = f"SELECT {FIELDS} FROM campaign WHERE {condition} LIMIT {1 if campaign_id else 200}"
    async with httpx.AsyncClient(timeout=20) as http:
        response = await http.post(url + ":search", headers=headers, json={"query": query})
    response.raise_for_status()
    original = response.json().get("results") or []
    campaigns = []
    for row in original:
        campaign = row["campaign"]
        campaign_id_value = str(campaign["id"])
        if not re.fullmatch(r"[0-9]{1,32}", campaign_id_value):
            continue
        budget = row.get("campaignBudget") or {}
        reference = str(campaign.get("campaignBudget") or "")
        match = re.fullmatch(rf"customers/{account_id}/campaignBudgets/[0-9]+", reference)
        campaigns.append({
            "id": campaign_id_value, "name": campaign.get("name") or campaign_id_value, "status": campaign.get("status"),
            "type": campaign.get("advertisingChannelType"),
            "currency": (row.get("customer") or {}).get("currencyCode"),
            "budget_resource": reference if match else None,
            "budget_micros": str(budget["amountMicros"]) if budget.get("amountMicros") else None,
            "budget_shared": budget.get("explicitlyShared") is not False,
        })
    return account_id, campaigns


async def list_campaigns(client_id: str) -> dict:
    try:
        account_id, campaigns = await _search(client_id)
    except Exception:
        raise HTTPException(502, "Não foi possível consultar as campanhas no Google Ads.") from None
    decisions = await sb_select(
        "media_recommendations", select="id,campaign_id,status",
        filters={"client_id": f"eq.{client_id}", "account_id": f"eq.{account_id}",
                 "platform": "eq.google_ads", "status": "in.(incerta,aprovada,executando)"},
        limit=200,
    )
    return {"account_id": account_id, "campaigns": campaigns, "decisions": decisions, "limit": 200}


async def get_campaign(client_id: str, campaign_id: str) -> tuple[str, dict]:
    account_id, campaigns = await _search(client_id, campaign_id)
    if len(campaigns) != 1 or campaigns[0]["id"] != campaign_id:
        raise HTTPException(404, "Campanha Google Ads não encontrada nesta conta.")
    return account_id, campaigns[0]


class GooglePreflightError(HTTPException):
    pass


async def apply(client_id: str, account_id: str, campaign_id: str, expected: dict, proposed: dict) -> None:
    selected_id, url, headers = await _session(client_id)
    if selected_id != account_id:
        raise GooglePreflightError(409, "A conta Google Ads selecionada mudou.")
    if "status" in proposed:
        operation = {"campaignOperation": {
            "update": {"resourceName": f"customers/{account_id}/campaigns/{campaign_id}", "status": proposed["status"]},
            "updateMask": "status",
        }}
    else:
        operation = {"campaignBudgetOperation": {
            "update": {"resourceName": expected["budget_resource"], "amountMicros": proposed["budget_micros"]},
            "updateMask": "amount_micros",
        }}
    request = {"mutateOperations": [operation], "partialFailure": False, "responseContentType": "RESOURCE_NAME_ONLY"}
    async with httpx.AsyncClient(timeout=20) as http:
        validation = await http.post(url + ":mutate", headers=headers, json={**request, "validateOnly": True})
        if not validation.is_success:
            raise GooglePreflightError(422, "O Google Ads recusou a validação do ajuste.")
        selected_id, current = await get_campaign(client_id, campaign_id)
        if selected_id != account_id or any(current.get(field) != value for field, value in expected.items()):
            raise GooglePreflightError(409, "O estado no Google Ads mudou. Revise o ajuste.")
        response = await http.post(url + ":mutate", headers=headers, json={**request, "validateOnly": False})
        response.raise_for_status()
