"""Versioned reviews on top of the existing Meta and Google draft records."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any
from uuid import uuid4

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
           context: ProposalContext, inventory: dict, references: dict | None = None) -> dict:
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
    snapshot = {**content, "context": info, "references": references}
    serialized = json.dumps([_revision(row.get("updated_at")), snapshot], sort_keys=True,
                            ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    media = sources.get("paid_media")
    return {"version": hashlib.sha256(serialized.encode()).hexdigest(), "snapshot": snapshot,
            "can_approve": bool(account and account.get("currency") == "BRL" and media and media.get("commercial", {}).get("state") == "available"
                                and media.get("permissions", {}).get("module_edit") is True
                                and references is not None and row.get("status") in EDITABLE)}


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


def verify(row: dict, payload: dict, account: dict, platform: str, version: str | None, references: dict | None = None) -> None:
    history = row.get("proposal_reviews") or []
    if row.get("proposal_reviews") is None and not version:
        return  # Existing manual drafts keep their own route and safeguards.
    if not history or not version:
        raise StudioError("PROPOSAL_APPROVAL_REQUIRED")
    if account.get("currency") != "BRL":
        raise StudioError("PROPOSAL_CURRENCY_UNSUPPORTED")
    current = history[-1]
    content = _content(row, payload, account, platform)
    if (references is None or current["snapshot"].get("references") != references
            or current["version"] != version or _revision(row.get("updated_at")) != _revision(current["revision"])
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


def execution_claim(version: str | None) -> dict:
    return {"version": version, "token": str(uuid4()), "state": "running",
            "started_at": datetime.now(timezone.utc).isoformat()} if version else {}


def complete_ids(row: dict, ids: dict) -> bool:
    history = row.get("proposal_reviews") or []
    if not history or not ids.get("campaign_id"):
        return False
    snapshot = history[-1].get("snapshot") or {}
    account = snapshot.get("account") or {}
    if snapshot.get("platform") == "google_ads":
        resources = ids.get("resources") or {}
        customer = account.get("customer_id")
        return bool(customer and ids.get("customer_id") == customer
                    and ids.get("connection_id") == account.get("connection_id")
                    and all(str(resources.get(key, "")).startswith(f"customers/{customer}/")
                            for key in ("campaignBudgetResult", "campaignResult", "adGroupResult", "adGroupAdResult"))
                    and resources["campaignResult"].rsplit("/", 1)[-1] == ids["campaign_id"])
    if snapshot.get("platform") == "meta":
        from .meta_ad_publisher import ad_units
        campaign = snapshot.get("campaign") or {}
        units = ad_units(campaign.get("ad") or {})
        # All units must have distinct IDs, including multiple creatives.
        ads, creatives = ids.get("ad_ids") or [], ids.get("creative_ids") or []
        return bool(ids.get("ad_account_id") == account.get("act") and ids.get("adset_id")
                    and units and len(ads) == len(creatives) == len(units)
                    and all(ads) and all(creatives) and len(set(ads)) == len(ads)
                    and len(set(creatives)) == len(creatives))
    return False


def recovery_available(row: dict) -> bool:
    execution = row.get("proposal_execution") or {}
    history = row.get("proposal_reviews") or []
    return bool(row.get("status") == "publicando" and history and execution.get("state") == "confirmed"
                and execution.get("version") == history[-1].get("version")
                and execution.get("token") and execution.get("confirmed_at")
                and complete_ids(row, execution.get("ids") or {})
                and row.get("meta_ids") == execution.get("ids"))


async def persist_receipt(update, row: dict, claim: dict, ids: dict) -> dict:
    """Store proof of a completed provider call BEFORE attempting final local state."""
    if not complete_ids(row, ids):
        raise StudioError("AD_PUBLICATION_UNCERTAIN")
    receipt = {**claim, "state": "confirmed", "ids": ids,
               "confirmed_at": datetime.now(timezone.utc).isoformat()}
    filters = {"client_id": f"eq.{row['client_id']}", "id": f"eq.{row['id']}",
               "status": "eq.publicando", "proposal_execution->>token": f"eq.{claim['token']}",
               "proposal_execution->>state": "eq.running"}
    try:
        rows = await update(TABLE, filters=filters, patch={"proposal_execution": receipt, "meta_ids": ids,
                            "updated_at": datetime.now(timezone.utc).isoformat()})
        if (len(rows) != 1 or str(rows[0].get("id")) != str(row["id"])
                or rows[0].get("client_id") != row["client_id"] or rows[0].get("proposal_execution") != receipt
                or not recovery_available(rows[0])):
            raise StudioError("AD_PUBLICATION_UNCERTAIN")
    except Exception as exc:
        raise StudioError("AD_PUBLICATION_UNCERTAIN") from exc
    return rows[0]


async def reconcile(row: dict, authorization: str | None, user_id: str) -> dict:
    """Reconcile a previously confirmed provider result, never create or activate anything."""
    if not recovery_available(row):
        raise StudioError("PROPOSAL_RECOVERY_UNAVAILABLE")
    execution = row["proposal_execution"]
    await require_execution_scope(row, execution["version"], authorization)
    now = datetime.now(timezone.utc).isoformat()
    receipt = {**execution, "reconciled_by": user_id, "reconciled_at": now}
    filters = {**draft_filters(row["client_id"], str(row["id"]), row),
               "proposal_execution->>token": f"eq.{execution['token']}",
               "proposal_execution->>state": "eq.confirmed"}
    rows = await sb_update(TABLE, filters=filters, patch={"status": "publicada", "error": None,
                           "proposal_execution": receipt, "published_at": execution["confirmed_at"], "updated_at": now})
    return confirm_publication(rows, row, execution["ids"])


class PublicationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=r"^[a-f0-9]{64}$")


async def evidence(client_id: str, authorization: str | None) -> dict:
    from .source_capabilities import inventory

    today = datetime.now(timezone.utc).date()
    return await inventory(client_id, authorization, start=today.replace(day=1).isoformat(), end=today.isoformat())


async def prepare(row: dict) -> dict:
    """Enroll a draft in the versioned flow before presenting it to a reviewer."""
    if "proposal_reviews" not in row or "proposal_execution" not in row:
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
    scope = await evidence(client_id, authorization)
    media = next((item for item in scope["sources"] if item["source"] == "paid_media"), {})
    if media.get("permissions", {}).get("module_edit") is not True or media.get("commercial", {}).get("state") != "available":
        raise StudioError("PROPOSAL_NOT_READY")
    account = None
    references = None
    try:
        if platform == "meta":
            connection = await meta_ad_publisher._context(client_id)
            account = {key: connection.get(key) for key in ("act", "page_id", "ig_id", "connection_id")}
            account["currency"] = await meta_ad_publisher.proposal_account_currency(connection)
            if not missing and account["currency"] == "BRL":
                references = await meta_ad_publisher.proposal_reference_snapshot(payload, connection, client_id=client_id)
        else:
            connection = await google_ad_publisher.resolve_google_ads_context(client_id)
            account = {"customer_id": connection.customer_id, "connection_id": connection.connection_id,
                       "login_customer_id": connection.login_customer_id,
                       "currency": await google_ad_publisher.proposal_account_currency(client_id, connection)}
            if not missing and account["currency"] == "BRL":
                references = await google_ad_publisher.proposal_reference_snapshot(client_id, connection, payload)
    except (StudioError, IntegrationError) as exc:
        if getattr(exc, "code", None) == "PROPOSAL_ASSET_UNVERIFIED":
            missing = [*missing, "Use criativos da própria empresa enviados ao Mugoverso, até 32 MB no total"]
    candidate = review(row, payload, account, platform, context, scope, references)
    if account and account.get("currency") != "BRL":
        missing = [*missing, "Moeda da conta diferente de BRL ou não confirmada"]
    if account and account.get("currency") == "BRL" and references is None and not missing:
        missing = [*missing, "Referências externas não verificadas. Confira público, localização e criativos."]
    candidate["missing"] = missing
    candidate["can_approve"] = candidate["can_approve"] and not missing
    if enroll and candidate["can_approve"]:
        row = await prepare(row)
        candidate = review(row, payload, account, platform, context, scope, references)
        candidate["missing"] = missing
    candidate["enrolled"] = row.get("proposal_reviews") is not None
    return row, candidate


async def require_execution_scope(row: dict, version: str, authorization: str | None) -> None:
    history = row.get("proposal_reviews") or []
    if not history or history[-1]["version"] != version:
        raise StudioError("PROPOSAL_APPROVAL_REQUIRED")
    sources = {item["source"]: item for item in (await evidence(row["client_id"], authorization))["sources"]}
    media = sources.get("paid_media")
    used = history[-1]["snapshot"]["context"]["sources"]
    if not media or media.get("commercial", {}).get("state") != "available" or media.get("permissions", {}).get("module_edit") is not True or any(key not in sources for key in used):
        raise StudioError("PROPOSAL_NOT_READY")


ERRORS = {
    "PROPOSAL_ASSET_UNVERIFIED": (409, "Use criativos da própria empresa enviados ao Mugoverso, de até 32 MB no total. Não foi possível verificar os arquivos."),
    "PROPOSAL_RECOVERY_UNAVAILABLE": (409, "Não há confirmação completa do provedor para recuperar esta publicação. Mantenha o bloqueio e solicite conferência."),
    "PROPOSAL_CURRENCY_UNSUPPORTED": (409, "A moeda da conta precisa ser confirmada como BRL antes de criar esta campanha."),
    "PROPOSAL_CHANGED": (409, "A proposta mudou. Revise e aprove a versão atual."),
    "PROPOSAL_NOT_READY": (409, "A proposta ainda não está pronta. Confira a conta, os campos e os acessos."),
    "PROPOSAL_APPROVAL_REQUIRED": (409, "Revise e aprove esta proposta antes de criar a campanha."),
    "PROPOSAL_MIGRATION_PENDING": (503, "A aprovação versionada ainda não está disponível neste ambiente."),
    "AD_PUBLICATION_IN_PROGRESS": (409, "A publicação está em andamento ou aguarda conferência no provedor."),
    "AD_PUBLICATION_UNCERTAIN": (409, "O provedor não confirmou o resultado. Confira a conta antes de tentar novamente."),
}
