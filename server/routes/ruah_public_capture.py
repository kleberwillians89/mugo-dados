"""RUAH campaigns: public, captcha-verified lead collection without Shopify App Proxy.
No Shopify/client credential is ever supplied to the browser.
"""
from __future__ import annotations

import logging
import os
from urllib.parse import parse_qs

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import JSONResponse

from services import lead_capture

router = APIRouter(tags=["public-ruah-capture"])
ALLOWED_ORIGINS = {"https://ruahparfums.com.br", "https://www.ruahparfums.com.br"}
EXPECTED_HOSTS = {"ruahparfums.com.br", "www.ruahparfums.com.br"}
CAMPAIGN = "ruah_black_friday_2026"
MAX_BODY = 8192
WELCOME_TEMPLATE = "ruah_boas_vindas_cadastro"
RUAH_SELECTION_URL = "https://ruahparfums.com.br/collections/all"
QUIZ_PROFILES = {"citrico": "Cítricos", "floral": "Florais", "amadeirado": "Amadeirados", "doce": "Doces"}
logger = logging.getLogger(__name__)


async def _send_quiz_selection(client_id: str, phone: str, name: str, profile: str) -> None:
    from services import whatsapp_transport
    from services.whatsapp_campaign_send import normalize_phone, opted_out, phone_key

    template = os.getenv("RUAH_QUIZ_WHATSAPP_TEMPLATE", "").strip()
    number_id = os.getenv("RUAH_QUIZ_WHATSAPP_NUMBER_ID", "").strip()
    if not template or not number_id:
        return
    to = normalize_phone(phone)
    if not to:
        return
    try:
        key = phone_key(to, international=True)
        if not key or any(phone_key(blocked, international=True) == key for blocked in await opted_out(client_id)):
            return
        await whatsapp_transport.send_template(
            client_id, number_id=number_id, to=to, template=template, language="pt_BR",
            params=[name.split()[0], RUAH_SELECTION_URL if template == WELCOME_TEMPLATE else profile],
        )
    except Exception as exc:
        # Capture is already committed. Do not repeat an unconfirmed provider send.
        logger.warning("Ruah quiz WhatsApp send failed: %s", type(exc).__name__)


async def _turnstile_valid(token: str, secret: str, remote_ip: str | None, *, action: str = "ruah_bf_signup") -> bool:
    if not token or len(token) > 2048:
        return False
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.post(
                "https://challenges.cloudflare.com/turnstile/v0/siteverify",
                data={"secret": secret, "response": token, "remoteip": remote_ip or ""},
            )
            response.raise_for_status()
            verification = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "Proteção do cadastro temporariamente indisponível.") from None
    return (
        verification.get("success") is True
        and str(verification.get("hostname") or "").lower() in EXPECTED_HOSTS
        and verification.get("action") == action
    )


@router.post("/api/public/ruah-bf/leads")
async def ruah_bf_leads(request: Request):
    return await _receive(request, env_prefix="RUAH_BF", campaign=CAMPAIGN,
                          origin="ruah_bf_public_landing", consent_version="ruah_bf_2026_v1")


@router.post("/api/public/ruah-quiz/leads")
async def ruah_quiz_leads(request: Request, background_tasks: BackgroundTasks):
    return await _receive(request, env_prefix="RUAH_QUIZ", campaign="ruah_quiz_perfume",
                          origin="ruah_quiz", consent_version="ruah_quiz_v8",
                          background_tasks=background_tasks)


async def _receive(request: Request, *, env_prefix: str, campaign: str, origin: str, consent_version: str,
                   background_tasks: BackgroundTasks | None = None):
    # Origin is a browser cross-site request guard, not authentication; CAPTCHA is mandatory.
    if request.headers.get("origin", "").rstrip("/").lower() not in ALLOWED_ORIGINS:
        raise HTTPException(403, "Origem não autorizada.")
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Formato de formulário inválido.")
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        raise HTTPException(413, "Cadastro excede o limite.")
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise HTTPException(413, "Cadastro excede o limite.")
    try:
        fields = parse_qs(raw.decode("utf-8"), keep_blank_values=True, max_num_fields=24)
    except (UnicodeDecodeError, ValueError):
        raise HTTPException(422, "Formulário inválido.") from None
    if any(len(values) != 1 for values in fields.values()):
        raise HTTPException(422, "Campos repetidos não são permitidos.")
    form = {key: items[0] for key, items in fields.items()}
    if form.get("website"):
        return JSONResponse({"ok": True, "accepted": False})
    client_id = os.getenv(f"{env_prefix}_CLIENT_ID", "").strip()
    source_id = os.getenv(f"{env_prefix}_SOURCE_ID", "").strip()
    source_key = os.getenv(f"{env_prefix}_INGEST_KEY", "").strip()
    turnstile_secret = os.getenv(f"{env_prefix}_TURNSTILE_SECRET", "").strip()
    if not all((client_id, source_id, source_key, turnstile_secret)):
        raise HTTPException(503, "Captação RUAH ainda não configurada.")
    if form.get("campaign") != campaign:
        raise HTTPException(422, "Campanha inválida.")
    name = " ".join(form.get("name", "").split())
    email = form.get("email", "").strip()
    phone = form.get("phone", "").strip()
    if not (2 <= len(name) <= 100 and 3 <= len(email) <= 254 and 10 <= len(phone) <= 20):
        raise HTTPException(422, "Preencha nome, e-mail e WhatsApp com DDD.")
    verification = (form.get("cf-turnstile-response", ""), turnstile_secret, request.client.host if request.client else None)
    captcha_valid = await _turnstile_valid(*verification, action="ruah_quiz_signup") if env_prefix == "RUAH_QUIZ" else await _turnstile_valid(*verification)
    if not captcha_valid:
        raise HTTPException(422, "Confirme a verificação de segurança e tente novamente.")
    profile = QUIZ_PROFILES.get(form.get("quiz_profile", "")) if background_tasks is not None else None
    requested_selection = bool(profile and form.get("whatsapp_selection") == "sim")
    try:
        source = await lead_capture._authenticate(source_id, source_key)
        if str(source.get("client_id")) != client_id:
            raise HTTPException(503, "Fonte não corresponde à empresa configurada.")
        result = await lead_capture._ingest_authenticated(source, {
            "event_id": form.get("event_id", ""),
            "name": name, "email": email, "phone": phone,
            "campaign": campaign, "origin": origin,
            "utm_source": form.get("utm_source", "")[:100],
            "utm_medium": form.get("utm_medium", "")[:100],
            "utm_campaign": form.get("utm_campaign", "")[:100],
            "consent_version": consent_version + ("_whatsapp_selection" if requested_selection else ""),
            "consent": {
                "email": form.get("consent_email") == "sim",
                "whatsapp": form.get("consent_whatsapp") == "sim",
            },
        })
    except lead_capture.LeadCaptureError as exc:
        raise HTTPException(exc.status, exc.message) from None
    duplicate = bool(result.get("duplicate"))
    template = os.getenv("RUAH_QUIZ_WHATSAPP_TEMPLATE", "").strip()
    can_send_selection = requested_selection and (
        template != WELCOME_TEMPLATE or form.get("consent_whatsapp") == "sim"
    )
    if can_send_selection and not duplicate and background_tasks is not None and profile is not None:
        background_tasks.add_task(_send_quiz_selection, client_id, phone, name, profile)
    return {"ok": True, "accepted": True, "duplicate": duplicate}
