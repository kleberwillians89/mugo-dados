"""Busca comercial e oportunidades salvas na empresa ativa."""
import hashlib
import os
import re
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from services.ig_supabase import sb_select, sb_upsert
from services.tenant import require_client_read, require_client_role

router = APIRouter(prefix="/api/clients/{client_id}/prospecting", tags=["prospecting"])
TABLE = "prospecting_companies"
WRITERS = ("agency_admin", "client_admin")


class Search(BaseModel):
    category: str = Field(min_length=2, max_length=100, pattern=r".*\S.*")
    location: str = Field(min_length=2, max_length=100, pattern=r".*\S.*")


class Company(BaseModel):
    name: str = Field(min_length=1, max_length=250, pattern=r".*\S.*")
    location: str = Field(max_length=150)
    category: str = Field(max_length=150)
    website: str = Field(default="", max_length=500)
    email: str = Field(default="", max_length=254)
    phone: str = Field(default="", max_length=30)


def company_record(company: Company) -> dict:
    data = {key: value.strip() for key, value in company.model_dump().items()}
    data["email"] = data["email"].lower()
    if not re.fullmatch(r"[a-z0-9._%+\-]+@[a-z0-9.-]+\.[a-z]{2,}", data["email"]):
        data["email"] = ""
    data["phone"] = re.sub(r"[^0-9+]", "", data["phone"])
    if not re.fullmatch(r"\+?[0-9]{8,15}", data["phone"]):
        data["phone"] = ""
    try:
        url = urlsplit(data["website"])
        if url.scheme not in ("http", "https") or not url.hostname or url.username:
            data["website"] = ""
    except ValueError:
        data["website"] = ""
    # Mesma chave da prospecção pela inteligência externa (nome + cidade), para a empresa não duplicar.
    from services.intel_modules import prospect_key
    return {**data, "external_key": prospect_key(data["name"], data["location"])}


@router.post("/search")
async def search_companies(client_id: str, query: Search, authorization: str | None = Header(None)):
    await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    token = os.getenv("APIFY_TOKEN", "").strip()
    actor = os.getenv("APIFY_PROSPECTING_ACTOR", "").strip()
    if not token or not re.fullmatch(r"[\w~-]+", actor):
        raise HTTPException(503, "A busca de empresas ainda precisa ser configurada.")
    try:
        async with httpx.AsyncClient(timeout=45) as http:
            response = await http.post(
                f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items",
                headers={"Authorization": f"Bearer {token}"},
                params={"timeout": 40, "limit": 15, "maxTotalChargeUsd": 1},
                json={
                    "searchTerms": [query.category.strip()],
                    "location": query.location.strip(),
                    "maxResults": 15,
                    "extractEmails": True,
                    "proxyConfiguration": {"useApifyProxy": True},
                },
            )
            response.raise_for_status()
            items = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "A busca não foi concluída. Tente novamente em instantes.") from exc
    if not isinstance(items, list):
        raise HTTPException(502, "O provedor devolveu um resultado inválido.")
    companies = {}
    for item in items[:15]:
        if not isinstance(item, dict) or not str(item.get("title") or "").strip():
            continue
        company = company_record(Company(
            name=str(item["title"])[:250],
            category=str(item.get("category") or query.category)[:150],
            location=str(item.get("location") or query.location)[:150],
            website=str(item.get("website") or "")[:500],
            email=str(item.get("email") or "")[:254],
            phone=str(item.get("phone") or "")[:30],
        ))
        companies.setdefault(company["external_key"], company)
    return {"companies": list(companies.values())}


@router.get("")
async def list_companies(client_id: str, authorization: str | None = Header(None)):
    cid = await require_client_read(client_id, authorization)
    return {"companies": await sb_select(
        TABLE, filters={"client_id": f"eq.{cid}"}, order="created_at.desc", limit=100,
    )}


@router.post("")
async def save_company(client_id: str, company: Company, authorization: str | None = Header(None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    record = company_record(company)
    await sb_upsert(TABLE, [{"client_id": cid, **record}], "client_id,external_key")
    return {"company": record}
