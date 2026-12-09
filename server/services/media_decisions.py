"""Tenant-bound decisions for persisted recommendations."""
import logging
import re

from fastapi import HTTPException

from . import google_campaign_management as google
from . import meta_ad_publisher as meta
from .ig_supabase import sb_insert, sb_rpc, sb_select

logger = logging.getLogger(__name__)
TABLE = "media_recommendations"
EVENTS = "media_decision_events"


async def list_recommendations(client_id: str, analysis_id: str) -> list:
    return await sb_select(TABLE, filters={
        "client_id": f"eq.{client_id}",
        "or": f"(analysis_id.eq.{analysis_id},and(platform.eq.meta,status.in.(aprovada,executando,incerta)))",
    }, order="created_at.desc,id.asc", limit=20)


async def _get(client_id: str, recommendation_id: str) -> dict:
    rows = await sb_select(TABLE, filters={"client_id": f"eq.{client_id}", "id": f"eq.{recommendation_id}"}, limit=1)
    if not rows:
        raise HTTPException(404, "Recomendação não encontrada.")
    return rows[0]


async def history(client_id: str, recommendation_id: str) -> list:
    await _get(client_id, recommendation_id)
    return await sb_select(EVENTS, filters={"client_id": f"eq.{client_id}", "recommendation_id": f"eq.{recommendation_id}"},
                           order="id.asc", limit=50)


async def _transition(row: dict, actor: str, previous: str, status: str, evidence: dict | None = None) -> None:
    confirmed = await sb_rpc("transition_media_recommendation", {
        "p_client": row["client_id"], "p_id": row["id"], "p_actor": actor,
        "p_from": previous, "p_to": status, "p_evidence": evidence or {},
    })
    if confirmed is not True:
        raise HTTPException(409, "A recomendação mudou ou expirou. Atualize a análise.")


async def _read(row: dict) -> tuple[dict, dict]:
    account = await meta._ad_account(row["client_id"])
    campaign_id = row["campaign_id"]
    if not re.fullmatch(r"[0-9]{1,32}", campaign_id) or account["act"] != row["account_id"]:
        raise HTTPException(409, "A conta de anúncios mudou.")
    fresh = meta._FRESH_PROPOSAL_READS.set(True)
    try:
        remote = await meta._graph("GET", f"/{campaign_id}", token=account["token"],
                                   params={"fields": "id,account_id,status,effective_status,daily_budget,objective"})
    finally:
        meta._FRESH_PROPOSAL_READS.reset(fresh)
    if str(remote.get("id")) != campaign_id or str(remote.get("account_id")).removeprefix("act_") != account["act"].removeprefix("act_"):
        raise HTTPException(409, "A campanha não pertence à conta.")
    return account, remote


async def recent_history(client_id: str) -> list:
    return await sb_select(EVENTS, select="id,recommendation_id,created_at,status", filters={"client_id": f"eq.{client_id}"},
                           order="id.desc", limit=20)


def _expected(row: dict, proposed_budget: float | None) -> tuple[dict, dict]:
    proposal = row["proposal"]
    before = {"status": "ACTIVE"}
    if proposal.get("current_status") == "ACTIVE":
        before["effective_status"] = "ACTIVE"
    if proposal.get("objective"):
        before["objective"] = proposal["objective"]
    if proposal.get("operation") == "pause" and proposed_budget is None:
        return before, {"status": "PAUSED"}
    if proposal.get("operation") != "reduce_budget" or proposal.get("currency") != "BRL":
        raise HTTPException(422, "A ação precisa de revisão manual.")
    current = round(100 * proposal["current_daily_budget"])
    new = round(100 * (proposal["proposed_daily_budget"] if proposed_budget is None else proposed_budget))
    if not max(round(meta.MIN_DAILY_BRL * 100), current * 0.8) <= new < current:
        raise HTTPException(422, "A redução deve respeitar o mínimo diário e o limite de 20%.")
    return {**before, "daily_budget": str(current)}, {"daily_budget": str(new)}


def _matches(actual: dict, expected: dict) -> bool:
    return all(str(actual.get(k)) == str(v) for k, v in expected.items())


async def prepare_google(
    client_id: str, campaign_id: str, action: str, amount_micros: int | None, *,
    expected_account_id: str | None = None,
) -> dict:
    account_id, campaign = await google.get_campaign(client_id, campaign_id)
    if expected_account_id is not None and account_id != expected_account_id:
        raise HTTPException(409, "A conta Google Ads selecionada mudou. Reabra a campanha.")
    current = campaign["status"]
    if current not in {"ENABLED", "PAUSED"}:
        raise HTTPException(409, "A campanha foi removida ou está indisponível.")
    before = {"status": current}
    after = {}
    if action in {"pause", "activate"}:
        desired = "PAUSED" if action == "pause" else "ENABLED"
        if desired == current:
            raise HTTPException(409, "A campanha já está com o status solicitado.")
        after = {"status": desired}
    elif action == "budget":
        if campaign["budget_shared"] or not campaign["budget_resource"] or not campaign["budget_micros"] or not amount_micros:
            raise HTTPException(422, "O ajuste rápido exige orçamento diário exclusivo da campanha.")
        before.update({field: campaign[field] for field in ("budget_resource", "budget_micros", "budget_shared", "currency")})
        after = {"budget_micros": str(amount_micros)}
    else:
        raise HTTPException(422, "Ação indisponível.")

    row = await sb_insert(TABLE, {
        "client_id": client_id, "account_id": account_id, "platform": "google_ads", "campaign_id": campaign_id,
        "proposal": {"origin": "manual", "operation": action, "campaign_name": campaign["name"],
                     "before": before, "after": after},
    })
    if not row or row.get("client_id") != client_id or not row.get("id"):
        raise HTTPException(503, "Não foi possível registrar a proposta.")
    return {"id": row["id"], "before": before, "after": after}


async def _provider_state(row: dict) -> dict:
    if row["platform"] == "meta":
        return (await _read(row))[1]
    account_id, remote = await google.get_campaign(row["client_id"], row["campaign_id"])
    if account_id != row["account_id"]:
        raise HTTPException(409, "A conta de anúncios mudou.")
    return remote


async def decide(client_id: str, recommendation_id: str, actor: str, decision: str, proposed_budget: float | None) -> dict:
    row = await _get(client_id, recommendation_id)
    if decision == "dismiss":
        await _transition(row, actor, "pendente", "dispensada")
        return {"status": "dispensada"}

    if decision == "reconcile":
        if row["status"] != "incerta":
            raise HTTPException(409, "A execução não está aguardando reconciliação.")
        events = await history(client_id, recommendation_id)
        expected = next((event["evidence"]["after"] for event in reversed(events)
                         if event["status"] == "aprovada"), {})
        actual = await _provider_state(row)
        if not expected or not _matches(actual, expected):
            return {"status": "incerta"}
        await _transition(row, actor, "incerta", "executada", {"after": actual, "reconciled": True})
        return {"status": "executada"}

    is_meta = row["platform"] == "meta"
    if is_meta:
        before, after = _expected(row, proposed_budget)
    elif row["proposal"].get("origin") == "manual" and proposed_budget is None:
        before, after = row["proposal"]["before"], row["proposal"]["after"]
    else:
        raise HTTPException(422, "A ação precisa de revisão manual.")
    try:
        await _transition(row, actor, "pendente", "aprovada", {"before": before, "after": after})
    except Exception as exc:
        if getattr(exc, "status_code", None) == 409:
            raise
        logger.warning("Media approval could not be reserved (%s)", type(exc).__name__)
        raise HTTPException(409, "Não foi possível reservar a execução. Consulte o histórico.") from None

    try:
        if is_meta:
            account, actual = await _read(row)
        else:
            actual = await _provider_state(row)
        if is_meta and "daily_budget" in after:
            currency = await meta.proposal_account_currency(account)
            if currency != "BRL":
                raise HTTPException(409, "A moeda da conta mudou.")
        if not _matches(actual, before):
            raise HTTPException(409, "A campanha mudou. Solicite nova análise.")
    except HTTPException as exc:
        await _transition(row, actor, "aprovada", "invalidada", {"status_code": exc.status_code})
        return {"status": "invalidada"}
    except Exception as exc:
        await _transition(row, actor, "aprovada", "falhou", {"error_type": type(exc).__name__})
        return {"status": "falhou"}

    await _transition(row, actor, "aprovada", "executando", {"before": actual})
    try:
        if is_meta:
            await meta._graph("POST", f"/{row['campaign_id']}", token=account["token"], data=after)
        else:
            await google.apply(client_id, row["account_id"], row["campaign_id"], before, after)
        verified = await _provider_state(row)
        status = "executada" if _matches(verified, after) else "incerta"
        result = {"after": verified}
    except google.GooglePreflightError as exc:
        status = "invalidada" if exc.status_code == 409 else "falhou"
        result = {"status_code": exc.status_code}
    except Exception as exc:
        status = "incerta"
        result = {"error_type": type(exc).__name__}
    await _transition(row, actor, "executando", status, result)
    return {"status": status}
