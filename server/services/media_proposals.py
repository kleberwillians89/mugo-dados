"""Versioned reviews on top of the existing Meta and Google draft records."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .ig_supabase import sb_update
from .studio_calendar import StudioError

TABLE = "studio_ad_drafts"
EDITABLE = {"rascunho", "erro"}


class ProposalContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rationale: str = Field(default="", max_length=3000)
    sources: list[str] = Field(default_factory=list, max_length=15)
    measurement: str = Field(default="", max_length=2000)
    success_metrics: list[str] = Field(default_factory=list, max_length=15)
    assumptions: list[str] = Field(default_factory=list, max_length=15)
    brand_context_version: str | None = Field(default=None, max_length=120)


class ApprovalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    context: ProposalContext = Field(default_factory=ProposalContext)


def _revision(value: Any) -> str | None:
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).isoformat()


def draft_filters(client_id: str, draft_id: str, row: dict) -> dict[str, str]:
    filters = {"client_id": f"eq.{client_id}", "id": f"eq.{draft_id}",
               "status": f"eq.{row.get('status', 'rascunho')}"}
    if row.get("updated_at"):
        filters["updated_at"] = f"eq.{row['updated_at']}"
    return filters



def budget_terms(payload: dict) -> dict:
    meta = payload.get("meta") or {}
    kind = meta.get("budget_type") or "daily"
    amount = meta.get("budget", payload.get("daily_budget"))
    start, end = payload.get("start_date"), payload.get("end_date")
    days = None
    if start and end and meta.get("has_end_date", True):
        days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    return {"amount": amount, "type": kind, "days": days,
            "level": meta.get("budget_level", "campaign"),
            "planned_total": amount if kind == "lifetime" else round(amount * days, 2) if amount is not None and days else None}

def _content(row: dict, payload: dict, account: dict | None, platform: str) -> dict:
    ids = row.get("meta_ids") or {}
    return {"client_id": row["client_id"], "draft_id": str(row["id"]), "platform": platform,
            "account": account, "operation": "create_paused", "campaign": payload, "budget": budget_terms(payload),
            "existing_target": {key: ids.get(key) for key in ("campaign_id", "adset_id")} if ids.get("joined") else None}


def review(row: dict, payload: dict, account: dict | None, platform: str,
           context: ProposalContext, inventory: dict) -> dict:
    sources = {item["source"]: item for item in inventory["sources"]}
    used = list(dict.fromkeys(context.sources))
    if any(key not in sources for key in used):
        raise StudioError("PROPOSAL_CHANGED")
    info = context.model_dump()
    info["sources"] = used
    info["source_campaign"] = row.get("source_campaign")
    if any(len(entry) > 250 for key in ("success_metrics", "assumptions") for entry in info[key]):
        raise StudioError("PROPOSAL_CHANGED")
    content = _content(row, payload, account, platform)
    snapshot = {**content, "context": info}
    serialized = json.dumps([_revision(row.get("updated_at")), snapshot], sort_keys=True,
                            ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    media = sources.get("paid_media")
    return {"version": hashlib.sha256(serialized.encode()).hexdigest(), "snapshot": snapshot,
            "can_approve": bool(account and account.get("currency") == "BRL" and media and media["commercial"]["state"] != "not_in_plan"
                                and row.get("status") in EDITABLE)}


async def approve(row: dict, candidate: dict, requested_version: str, user_id: str) -> dict:
    if candidate["version"] != requested_version:
        raise StudioError("PROPOSAL_CHANGED")
    if not candidate["can_approve"]:
        raise StudioError("PROPOSAL_NOT_READY")
    now = datetime.now(timezone.utc).isoformat()
    record = {"version": requested_version, "approved_by": user_id, "approved_at": now,
              "revision": now, "snapshot": candidate["snapshot"]}
    history = row.get("proposal_reviews") or []
    updated = await sb_update(TABLE, filters=draft_filters(row["client_id"], str(row["id"]), row),
                              patch={"proposal_reviews": [*history, record], "updated_at": now})
    if not updated:
        raise StudioError("PROPOSAL_CHANGED")
    return record


def verify(row: dict, payload: dict, account: dict, platform: str, version: str | None) -> None:
    history = row.get("proposal_reviews") or []
    if row.get("proposal_reviews") is None and not version:
        return  # Existing manual drafts keep their own route and safeguards.
    if not history or not version:
        raise StudioError("PROPOSAL_APPROVAL_REQUIRED")
    if account.get("currency") != "BRL":
        raise StudioError("PROPOSAL_CURRENCY_UNSUPPORTED")
    current = history[-1]
    content = _content(row, payload, account, platform)
    if (current["version"] != version or _revision(row.get("updated_at")) != _revision(current["revision"])
            or any(current["snapshot"].get(key) != item for key, item in content.items())):
        raise StudioError("PROPOSAL_CHANGED")


def completed(row: dict, version: str | None) -> bool:
    history = row.get("proposal_reviews") or []
    if not (version and history and history[-1]["version"] == version and row.get("status") == "publicada"):
        return False
    if not (row.get("meta_ids") or {}).get("campaign_id"):
        raise StudioError("AD_PUBLICATION_UNCERTAIN")
    return True


def confirm_publication(rows: list[dict], draft: dict, expected_ids: dict) -> dict:
    """Only a persisted matching row can confirm a versioned publication."""
    if len(rows) != 1:
        raise StudioError("AD_PUBLICATION_UNCERTAIN")
    row = rows[0]
    if (str(row.get("id")) != str(draft["id"]) or row.get("client_id") != draft["client_id"]
            or row.get("status") != "publicada" or not expected_ids.get("campaign_id")
            or row.get("meta_ids") != expected_ids):
        raise StudioError("AD_PUBLICATION_UNCERTAIN")
    return row


class PublicationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=r"^[a-f0-9]{64}$")


async def evidence(client_id: str, authorization: str | None) -> dict:
    from .source_capabilities import inventory

    today = datetime.now(timezone.utc).date()
    return await inventory(client_id, authorization, start=today.replace(day=1).isoformat(), end=today.isoformat())


async def prepare(row: dict) -> dict:
    """Enroll a draft in the versioned flow before presenting it to a reviewer."""
    if "proposal_reviews" not in row:
        raise StudioError("PROPOSAL_MIGRATION_PENDING")
    if row["proposal_reviews"] is not None:
        return row
    if row.get("status") not in EDITABLE or (row.get("meta_ids") or {}).get("campaign_id"):
        raise StudioError("PROPOSAL_NOT_READY")
    rows = await sb_update(TABLE, filters=draft_filters(row["client_id"], str(row["id"]), row),
                           patch={"proposal_reviews": [], "updated_at": datetime.now(timezone.utc).isoformat()})
    if not rows:
        raise StudioError("PROPOSAL_CHANGED")
    return rows[0]


async def current_review(client_id: str, draft_id: str, platform: str, authorization: str | None,
                         context: ProposalContext, *, enroll: bool = False) -> tuple[dict, dict]:
    from . import google_ad_drafts, google_ad_publisher, meta_ad_publisher
    from .integration_errors import IntegrationError

    if platform == "meta":
        row = await meta_ad_publisher._draft(client_id, draft_id)
        payload = meta_ad_publisher.clean_payload(row.get("payload") or {})
        missing = meta_ad_publisher.readiness(payload)
    else:
        row = await google_ad_drafts.owned(client_id, draft_id)
        payload = google_ad_drafts.clean_payload(row.get("payload") or {})
        missing = google_ad_publisher.readiness(payload)
    if enroll:
        row = await prepare(row)
    account = None
    try:
        if platform == "meta":
            connection = await meta_ad_publisher._context(client_id)
            account = {key: connection.get(key) for key in ("act", "page_id", "ig_id", "connection_id")}
            account["currency"] = await meta_ad_publisher.proposal_account_currency(connection)
        else:
            connection = await google_ad_publisher.resolve_google_ads_context(client_id)
            account = {"customer_id": connection.customer_id, "connection_id": connection.connection_id,
                       "login_customer_id": connection.login_customer_id,
                       "currency": await google_ad_publisher.proposal_account_currency(client_id, connection)}
    except (StudioError, IntegrationError):
        pass
    candidate = review(row, payload, account, platform, context, await evidence(client_id, authorization))
    if account and account.get("currency") != "BRL":
        missing = [*missing, "Moeda da conta diferente de BRL ou não confirmada"]
    candidate["missing"] = missing
    candidate["can_approve"] = candidate["can_approve"] and not missing
    return row, candidate


async def require_execution_scope(row: dict, version: str, authorization: str | None) -> None:
    history = row.get("proposal_reviews") or []
    if not history or history[-1]["version"] != version:
        raise StudioError("PROPOSAL_APPROVAL_REQUIRED")
    sources = {item["source"]: item for item in (await evidence(row["client_id"], authorization))["sources"]}
    media = sources.get("paid_media")
    used = history[-1]["snapshot"]["context"]["sources"]
    if not media or media["commercial"]["state"] == "not_in_plan" or any(key not in sources for key in used):
        raise StudioError("PROPOSAL_NOT_READY")


ERRORS = {
    "PROPOSAL_CURRENCY_UNSUPPORTED": (409, "A moeda da conta precisa ser confirmada como BRL antes de criar esta campanha."),
    "PROPOSAL_CHANGED": (409, "A proposta mudou. Revise e aprove a versão atual."),
    "PROPOSAL_NOT_READY": (409, "A proposta ainda não está pronta. Confira a conta, os campos e os acessos."),
    "PROPOSAL_APPROVAL_REQUIRED": (409, "Revise e aprove esta proposta antes de criar a campanha."),
    "PROPOSAL_MIGRATION_PENDING": (503, "A aprovação versionada ainda não está disponível neste ambiente."),
    "AD_PUBLICATION_IN_PROGRESS": (409, "A publicação está em andamento ou aguarda conferência no provedor."),
    "AD_PUBLICATION_UNCERTAIN": (409, "O provedor não confirmou o resultado. Confira a conta antes de tentar novamente."),
}
