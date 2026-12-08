"""E-mail marketing (Resend) e recuperação de carrinho. Ler: membros da empresa. Alterar/enviar: equipe Mugô e
admin do cliente. Descadastro e webhook do Resend são públicos (token assinado / assinatura Svix)."""
from __future__ import annotations

import base64
import binascii
import json
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Body, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from services import cart_recovery, commercial_flows, email_approval, email_marketing, email_resend, relationship_lists
from services.tenant import is_agency_user, require_client_read, require_client_role, require_user_id

router = APIRouter(tags=["email"])
WRITERS = ("agency_admin", "client_admin")


def _fail(exc: Exception) -> HTTPException:
    if isinstance(exc, (email_marketing.EmailError, cart_recovery.CartError, commercial_flows.FlowError)):
        return HTTPException(status_code=exc.status, detail=exc.message)
    if isinstance(exc, relationship_lists.ListError):
        return HTTPException(status_code=exc.status, detail=exc.message)
    if isinstance(exc, email_resend.ResendError):
        return HTTPException(status_code=502 if exc.retryable else 400, detail=exc.message)
    from services.whatsapp_native import WhatsAppNativeError
    if isinstance(exc, WhatsAppNativeError):
        return HTTPException(status_code=400, detail=exc.message)
    print(f"[email_routes] unexpected {type(exc).__name__}")
    return HTTPException(status_code=502, detail="Não foi possível concluir agora. Tente de novo.")


# ---------------------------------------------------------------- listas de relacionamento

@router.get("/api/email/lists")
async def email_lists(client_id: str | None = Query(default=None),
                      x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                      authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id or x_client_id, authorization)
    try:
        return {"ok": True, "lists": await relationship_lists.list_lists(cid)}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/lists")
async def email_create_list(payload: Dict[str, Any] = Body(...), client_id: str | None = Query(default=None),
                            x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                            authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        item = await relationship_lists.create_list(cid, name=str(payload.get("name") or ""),
                description=str(payload.get("description") or ""), user_id=await require_user_id(authorization))
        return {"ok": True, "list": item}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/lists/{list_id}/members")
async def email_add_list_members(list_id: str, payload: Dict[str, Any] = Body(...),
                                 client_id: str | None = Query(default=None),
                                 x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                                 authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        return {"ok": True, **await relationship_lists.add_members(cid, list_id, payload.get("emails"))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/lists/{list_id}/remove-members")
async def email_remove_list_members(list_id: str, payload: Dict[str, Any] = Body(...),
                                    client_id: str | None = Query(default=None),
                                    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                                    authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        return {"ok": True, **await relationship_lists.remove_members(cid, list_id, payload.get("emails"))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/history")
async def email_contact_history(payload: Dict[str, Any] = Body(...), client_id: str | None = Query(default=None),
                                x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                                authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        return {"ok": True, "entries": await relationship_lists.contact_email_history(cid, payload.get("email"))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.delete("/api/email/lists/{list_id}")
async def email_delete_list(list_id: str, client_id: str | None = Query(default=None),
                            x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                            authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        await relationship_lists.delete_list(cid, list_id)
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/import-consents")
async def email_import_consents(payload: Dict[str, Any] = Body(...),
                                x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                                authorization: str | None = Header(default=None)):
    from services.relationship_contacts import ContactSyncError

    cid = await require_client_role(x_client_id, authorization, allowed_roles=WRITERS)
    if payload.get("consent_confirmed") is not True:
        raise HTTPException(422, "Confirme que a coluna é específica para marketing por e-mail.")
    encoded = payload.get("content_base64")
    if not isinstance(encoded, str) or len(encoded) > 12_000_000:
        raise HTTPException(422, "Arquivo ausente ou grande demais.")
    try:
        raw = base64.b64decode(encoded, validate=True)
        user_id = await require_user_id(authorization)
        return await email_marketing.import_email_consents(cid, str(payload.get("filename") or ""), raw, user_id)
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(422, "Arquivo inválido.") from exc
    except ContactSyncError as exc:
        raise HTTPException(exc.status, exc.message) from exc
    except email_marketing.EmailError as exc:
        raise _fail(exc) from exc


# ---------------------------------------------------------------- remetente

@router.get("/api/email/settings")
async def email_settings(client_id: str | None = Query(default=None), x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                         authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id or x_client_id, authorization)
    try:
        return {"ok": True, "settings": await email_marketing.get_settings(cid), "status": await email_marketing.sender_status(cid)}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.put("/api/email/settings")
async def email_save_settings(payload: Dict[str, Any] = Body(...), client_id: str | None = Query(default=None),
                              x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                              authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    user_id = await require_user_id(authorization)
    try:
        settings = await email_marketing.save_settings(cid, payload, user_id=user_id)
        return {"ok": True, "settings": settings, "status": await email_marketing.sender_status(cid)}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/audience")
async def email_audience(payload: Dict[str, Any] = Body(default={}), client_id: str | None = Query(default=None),
                         x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                         authorization: str | None = Header(default=None)):
    """Quantas pessoas recebem com esse público (só números, nenhum e-mail sai daqui)."""
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        return {"ok": True, **(await email_marketing.audience_preview(cid, payload.get("audience")))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/preview")
async def email_preview(payload: Dict[str, Any] = Body(...), client_id: str | None = Query(default=None),
                        x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                        authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        return {"ok": True, **(await email_marketing.preview(cid, payload))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


# ---------------------------------------------------------------- campanhas

@router.post("/api/email/images")
async def email_upload_image(request: Request, client_id: str | None = Query(default=None),
                             x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                             authorization: str | None = Header(default=None)):
    from services import email_images

    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > email_images.MAX_BYTES:
            raise HTTPException(status_code=413, detail="A imagem deve ter até 5 MB.")
        data.extend(chunk)
    try:
        return {"url": await email_images.upload_image(cid, bytes(data))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


class EmailReviewSubmission(BaseModel):
    expected_updated_at: str = Field(min_length=1, max_length=64)


class EmailReviewDecision(BaseModel):
    version: int = Field(ge=1)
    decision: Literal["approved", "changes_requested"]
    comment: str = Field(default="", max_length=1000)


async def _require_internal_review(client_id: str | None, authorization: str | None) -> tuple[str, str]:
    cid = await require_client_read(client_id, authorization)
    if not await is_agency_user(authorization, cid):
        raise HTTPException(status_code=403, detail="Aprovação Interna é restrita à equipe Mugô.")
    return cid, await require_user_id(authorization)


async def _review_actor_name(authorization: str | None) -> str:
    from services.auth import get_user_from_bearer

    user = await get_user_from_bearer(authorization) or {}
    metadata = user.get("user_metadata") or {}
    return str(metadata.get("full_name") or metadata.get("name")
               or str(user.get("email") or "").split("@")[0] or "Equipe Mugô")[:120]


async def _campaign_response(cid: str, authorization: str | None, campaign: dict) -> dict:
    public = email_marketing.public_campaign(campaign)
    review = email_approval.review_summary(campaign)
    agency = await is_agency_user(authorization, cid)
    valid = False
    if campaign["status"] == "rascunho" and (review["status"] == "approved" or (agency and review["status"] == "pending")):
        settings = await email_marketing.get_settings(cid)
        snapshot = campaign["internal_review"]["versions"][-1]["snapshot"]
        if snapshot != email_marketing.review_snapshot(campaign, settings):
            review["status"] = "draft"
        else:
            valid = email_marketing.approval_valid(campaign, settings)
    public["can_dispatch"] = valid
    if agency:
        public["review"] = review
    return public


@router.get("/api/email/internal-approval")
async def email_approval_queue(client_id: str | None = Query(default=None),
                               x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                               authorization: str | None = Header(default=None)):
    cid, _ = await _require_internal_review(client_id or x_client_id, authorization)
    try:
        return {"campaigns": await email_approval.queue(cid)}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/campaigns/{campaign_id}/internal-approval")
async def email_submit_approval(campaign_id: str, payload: EmailReviewSubmission,
                                client_id: str | None = Query(default=None),
                                x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                                authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    _, uid = await _require_internal_review(cid, authorization)
    try:
        return {"review": await email_approval.submit(cid, campaign_id, uid, payload.expected_updated_at,
                                                        actor_name=await _review_actor_name(authorization))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/campaigns/{campaign_id}/internal-approval/decision")
async def email_decide_approval(campaign_id: str, payload: EmailReviewDecision,
                                client_id: str | None = Query(default=None),
                                x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                                authorization: str | None = Header(default=None)):
    cid, uid = await _require_internal_review(client_id or x_client_id, authorization)
    try:
        return {"review": await email_approval.decide(cid, campaign_id, uid, payload.version,
                                                       payload.decision, payload.comment.strip(),
                                                       actor_name=await _review_actor_name(authorization))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.get("/api/email/campaigns")
async def email_campaigns(client_id: str | None = Query(default=None), x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                          authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id or x_client_id, authorization)
    try:
        return {"ok": True, "campaigns": await email_marketing.list_campaigns(cid)}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/campaigns")
async def email_create_campaign(payload: Dict[str, Any] = Body(default={}), client_id: str | None = Query(default=None),
                                x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                                authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    user_id = await require_user_id(authorization)
    try:
        campaign = await email_marketing.save_campaign(cid, payload, user_id=user_id)
        return {"ok": True, "campaign": await _campaign_response(cid, authorization, campaign)}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.get("/api/email/campaigns/{campaign_id}")
async def email_campaign(campaign_id: str, client_id: str | None = Query(default=None),
                         x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                         authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id or x_client_id, authorization)
    try:
        campaign = await email_marketing.get_campaign(cid, campaign_id)
        live = campaign["status"] in ("enviando", "enviada")
        return {"ok": True, "campaign": await _campaign_response(cid, authorization, campaign), "stats": await email_marketing.campaign_stats(cid, campaign_id) if live else None}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.put("/api/email/campaigns/{campaign_id}")
async def email_update_campaign(campaign_id: str, payload: Dict[str, Any] = Body(...), client_id: str | None = Query(default=None),
                                x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                                authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    user_id = await require_user_id(authorization)
    try:
        campaign = await email_marketing.save_campaign(cid, payload, user_id=user_id, campaign_id=campaign_id)
        return {"ok": True, "campaign": await _campaign_response(cid, authorization, campaign)}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.delete("/api/email/campaigns/{campaign_id}")
async def email_delete_campaign(campaign_id: str, client_id: str | None = Query(default=None),
                                x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                                authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        await email_marketing.delete_campaign(cid, campaign_id)
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/campaigns/{campaign_id}/test")
async def email_test(campaign_id: str, payload: Dict[str, Any] = Body(...), client_id: str | None = Query(default=None),
                     x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                     authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        campaign = await email_marketing.get_campaign(cid, campaign_id)
        if isinstance(payload.get("draft"), dict):
            campaign = {**campaign, **email_marketing.clean_campaign(payload["draft"])}
        return {"ok": True, **(await email_marketing.send_test(cid, campaign, str(payload.get("to") or "")))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.get("/api/email/campaigns/{campaign_id}/preflight")
async def email_campaign_preflight(campaign_id: str, client_id: str | None = Query(default=None),
                                   x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                                   authorization: str | None = Header(default=None)):
    """Confere público e remetente antes de confirmar; não dispara nem agenda nada."""
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        return {"ok": True, **(await email_marketing.campaign_preflight(cid, campaign_id))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/campaigns/{campaign_id}/schedule")
async def email_schedule(campaign_id: str, payload: Dict[str, Any] = Body(default={}), client_id: str | None = Query(default=None),
                         x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                         authorization: str | None = Header(default=None)):
    """Agenda (ou envia já, sem data). O envio sai pelo job a cada 5 minutos."""
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        campaign = await email_marketing.schedule(cid, campaign_id, payload.get("at"), payload.get("expected_updated_at"))
        return {"ok": True, "campaign": await _campaign_response(cid, authorization, campaign)}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/email/campaigns/{campaign_id}/cancel")
async def email_cancel(campaign_id: str, client_id: str | None = Query(default=None),
                       x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                       authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        campaign = await email_marketing.cancel(cid, campaign_id)
        return {"ok": True, "campaign": await _campaign_response(cid, authorization, campaign)}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


# ---------------------------------------------------------------- público: descadastro e webhook

_PAGE = ('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
         '<title>E-mails</title></head><body style="margin:0;background:#f4f2ee;font-family:Helvetica,Arial,sans-serif">'
         '<div style="max-width:440px;margin:12vh auto;background:#fff;border-radius:16px;padding:32px;text-align:center">'
         '<h1 style="font-size:20px;margin:0 0 8px">{title}</h1><p style="color:#4d565d;line-height:1.5;margin:0">{text}</p></div></body></html>')


@router.get("/api/email/unsubscribe", response_class=HTMLResponse)
async def email_unsubscribe_page(t: str = Query(default="")):
    parsed = email_marketing.parse_unsubscribe_token(t)
    if not parsed:
        return HTMLResponse(_PAGE.format(title="Link inválido", text="Este link de descadastro não é válido."), status_code=400)
    await email_marketing.suppress(parsed[0], parsed[1], "descadastro")
    return HTMLResponse(_PAGE.format(title="Pronto", text="Você não vai mais receber e-mails desta marca."))


@router.post("/api/email/unsubscribe")
async def email_unsubscribe_one_click(t: str = Query(default="")):
    """Descadastro em 1 clique (RFC 8058): o provedor de e-mail faz POST no mesmo link."""
    parsed = email_marketing.parse_unsubscribe_token(t)
    if not parsed:
        return Response(status_code=400)
    await email_marketing.suppress(parsed[0], parsed[1], "descadastro")
    return Response(status_code=200)


@router.post("/api/webhooks/resend")
async def resend_webhook(request: Request):
    body = await request.body()
    if not email_resend.verify_webhook(body, {k.lower(): v for k, v in request.headers.items()}):
        raise HTTPException(status_code=401, detail="Assinatura inválida.")
    try:
        event = json.loads(body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Corpo inválido.") from exc
    result = await email_marketing.handle_event(event if isinstance(event, dict) else {})
    return {"ok": True, **result}


# ---------------------------------------------------------------- recuperação de carrinho

@router.get("/api/cart-recovery")
async def cart_overview(response: Response, include_contact: bool = Query(default=False), days: int = Query(default=30, ge=1, le=180), client_id: str | None = Query(default=None),
                        x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                        authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id or x_client_id, authorization)
    if include_contact:
        await require_client_role(cid, authorization, allowed_roles=WRITERS)
    try:
        if include_contact:
            response.headers["Cache-Control"] = "private, no-store"
            return {"ok": True, **(await cart_recovery.overview(cid, days, include_contact=True))}
        return {"ok": True, **(await cart_recovery.overview(cid, days))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.put("/api/cart-recovery/settings")
async def cart_save_settings(payload: Dict[str, Any] = Body(...), client_id: str | None = Query(default=None),
                             x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                             authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    user_id = await require_user_id(authorization)
    try:
        return {"ok": True, "settings": await cart_recovery.save_settings(cid, payload, user_id=user_id)}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/cart-recovery/inbound/{client_id}/{token}")
async def cart_inbound(client_id: str, token: str, payload: Dict[str, Any] = Body(...)):
    """Carrinho abandonado de qualquer plataforma (Wake/FBITS, Nuvemshop, VTEX, Tray, Woo, Zapier/Make).
    Sem login: autenticado pelo código assinado da empresa no próprio endereço."""
    if not cart_recovery.inbound_valid(client_id, token):
        raise HTTPException(status_code=404, detail="Endereço inválido.")
    try:
        return await cart_recovery.ingest_generic(client_id, payload)
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/cart-recovery/webhooks")
async def cart_register_webhooks(client_id: str | None = Query(default=None), x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                                 authorization: str | None = Header(default=None)):
    """Liga o aviso de checkout da Shopify nesta loja (lojas conectadas antes da recuperação de carrinho)."""
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        return {"ok": True, **(await cart_recovery.register_webhooks(cid))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/cart-recovery/recover-now")
async def cart_recover_now(payload: Dict[str, Any] = Body(...), client_id: str | None = Query(default=None),
                           x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                           authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        return {"ok": True, **await cart_recovery.recover_now(cid, str(payload.get("checkout_id") or ""))}
    except Exception as exc:
        raise _fail(exc) from exc


@router.post("/api/cart-recovery/activate")
async def cart_activate(payload: Dict[str, Any] = Body(default={}), client_id: str | None = Query(default=None),
                        x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                        authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        checkout_id = payload.get("checkout_id")
        return {"ok": True, **await cart_recovery.activate_imported(cid, str(checkout_id) if checkout_id is not None else None)}
    except Exception as exc:
        raise _fail(exc) from exc


@router.post("/api/cart-recovery/shopify/import")
async def cart_import_shopify(client_id: str | None = Query(default=None), x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                              authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        return {"ok": True, **await cart_recovery.import_shopify_checkouts(cid)}
    except Exception as exc:
        raise _fail(exc) from exc


@router.get("/api/cart-recovery/whatsapp-templates")
async def cart_templates(client_id: str | None = Query(default=None), x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                         authorization: str | None = Header(default=None)):
    from services import whatsapp_native, brand_whatsapp_templates, crm_whatsapp_templates
    from services.whatsapp_sources import bridge_for
    cid = await require_client_read(client_id or x_client_id, authorization)
    try:
        numbers = await whatsapp_native.list_numbers(cid)
        has_native = any(n.get("status") == "active" for n in numbers)
        from services import whatsapp_transport
        transport = await whatsapp_transport.select(cid)
        # Keep the catalog available even when sending is disabled.
        if has_native:
            templates = await whatsapp_native.list_templates(cid)
            provider = "native"
        elif bridge_for(cid):
            templates = await brand_whatsapp_templates.list_templates(cid)
            provider = "crm_bridge"
        else:
            try:
                templates = await crm_whatsapp_templates.list_templates(cid)
                provider = "mugozap_crm"
            except Exception as exc:
                from services.studio_calendar import StudioError
                if isinstance(exc, StudioError) and exc.code in {
                    "CRM_TEMPLATES_NOT_LINKED", "CRM_TEMPLATES_NOT_CONNECTED", "CRM_TEMPLATES_NOT_CONFIGURED",
                }:
                    templates, provider = [], "none"
                else:
                    raise
        return {"ok": True, "numbers": numbers, "templates": templates,
                "provider": provider, "send_supported": transport is not None}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/cart-recovery/preview")
async def cart_preview(payload: Dict[str, Any] = Body(default={}), client_id: str | None = Query(default=None),
                       x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                       authorization: str | None = Header(default=None)):
    """Prévia do e-mail de carrinho com um carrinho de exemplo."""
    from services import email_builder
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        sender = await email_marketing.get_settings(cid)
        design = email_builder.normalize_design(payload.get("email_design")) if payload.get("email_design") else (await cart_recovery.get_settings(cid))["email_design"]
        items = [{"title": "Produto de exemplo A", "quantity": 1, "price": 189.9}, {"title": "Produto de exemplo B", "quantity": 2, "price": 99.9}]
        variables = {"nome": "Ana", "primeiro_nome": "Ana", "marca": sender.get("from_name") or "", "link_carrinho": "https://loja.exemplo.com/carrinho",
                     "valor_carrinho": "R$ 389,70", "link_loja": sender.get("store_url") or "", "descadastro": "https://exemplo.com/descadastro"}
        custom = str(payload.get("email_custom_html") or "") or None
        html, _ = email_builder.render(design, sender, variables, items=items, custom_html=custom)
        subject = email_builder.fill(str(payload.get("email_subject") or "Você esqueceu alguns itens no carrinho"), variables)
        return {"ok": True, "subject": subject, "html": html, "report": email_builder.html_report(custom) if custom else None}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


# ---------------------------------------------------------------- fluxos comerciais

@router.get("/api/flows")
async def flows_overview(days: int = Query(default=30, ge=1, le=180), client_id: str | None = Query(default=None),
                         x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                         authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id or x_client_id, authorization)
    try:
        return {"ok": True, **(await commercial_flows.overview(cid, days))}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.put("/api/flows/{kind}")
async def flows_save(kind: str, payload: Dict[str, Any] = Body(...), client_id: str | None = Query(default=None),
                     x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                     authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    user_id = await require_user_id(authorization)
    try:
        return {"ok": True, "flow": await commercial_flows.save_flow(cid, kind, payload, user_id=user_id)}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc


@router.post("/api/flows/{kind}/preview")
async def flows_preview(kind: str, payload: Dict[str, Any] = Body(default={}), client_id: str | None = Query(default=None),
                        x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
                        authorization: str | None = Header(default=None)):
    from services import email_builder
    cid = await require_client_role(client_id or x_client_id, authorization, allowed_roles=WRITERS)
    try:
        sender = await email_marketing.get_settings(cid)
        variables = {"nome": "Ana Ribeiro", "primeiro_nome": "Ana", "marca": sender.get("from_name") or "", "link_loja": sender.get("store_url") or "",
                     "descadastro": "https://exemplo.com/descadastro", "pedido": "#1001",
                     "link_rastreio": "https://exemplo.com/rastreio/1001"}
        custom = str(payload.get("custom_html") or "") or None
        html, _ = email_builder.render(payload.get("design"), sender, variables, preheader=str(payload.get("preheader") or ""), custom_html=custom)
        return {"ok": True, "subject": email_builder.fill(str(payload.get("subject") or ""), variables), "html": html,
                "report": email_builder.html_report(custom) if custom else None}
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc
