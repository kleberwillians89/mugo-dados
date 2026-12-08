"""Recuperação de carrinho abandonado: checkout da Shopify → sequência por e-mail e WhatsApp → compra medida.

Fluxo:
1. A Shopify avisa ``checkouts/create`` / ``checkouts/update``. Antes de gravar o evento, ``minimize`` tira o que é
   pessoal: e-mail, telefone e nome vão criptografados (``contact_enc``), mais o hash e a ``phone_key``.
2. ``process_due`` (cron a cada 5 min) envia o próximo passo da sequência quando vence o prazo, sempre conferindo
   antes se a pessoa já comprou (pelo checkout e pelo e-mail na loja) — quem comprou não recebe nada.
3. Pedido novo com o mesmo checkout (``orders/create``): se houve contato até N dias antes (padrão 7), o carrinho é
   "recuperado" com o valor do pedido; se não houve contato, "comprou sem contato". Cada checkout conta uma vez só.
4. Recuperou, comprou, expirou (7 dias sem compra depois do último passo) → o contato criptografado é apagado.

Consentimento:
- e-mail: "todos que deixaram o e-mail" (lembrete de carrinho, com descadastro em 1 clique) ou só quem aceitou
  marketing — escolha da marca;
- WhatsApp: só quem aceitou marketing no checkout, ou também quem já conversou com a marca no WhatsApp.
- ``WHATSAPP_MARKETING_SEND_ENABLED`` diferente de ``true`` = WhatsApp simulado (registra o passo, não envia).
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from . import email_builder, email_marketing, email_resend
from .ig_supabase import sb_insert, sb_select, sb_update, sb_upsert

SETTINGS = "cart_recovery_settings"
CARTS = "abandoned_carts"
TOUCHES = "cart_recovery_touches"
CHECKOUT_TOPICS = ("checkouts/create", "checkouts/update")
EXPIRE_DAYS = 7
MAX_STEPS = 5
DUE_LIMIT = 200
WA_VARIABLES = ("nome", "produto", "valor", "link")
SETTING_FIELDS = ("enabled", "steps", "email_subject", "email_design", "email_custom_html", "email_consent", "whatsapp_number_id", "whatsapp_template",
                  "whatsapp_language", "whatsapp_variables", "whatsapp_consent", "attribution_days", "webhooks_registered_at")
DEFAULTS: Dict[str, Any] = {
    "enabled": False, "steps": [{"channel": "email", "delay_minutes": 60}, {"channel": "whatsapp", "delay_minutes": 1440}],
    "email_subject": "Você esqueceu alguns itens no carrinho", "email_design": None, "email_custom_html": None, "email_consent": "todos",
    "whatsapp_number_id": None, "whatsapp_template": None, "whatsapp_language": "pt_BR", "whatsapp_variables": ["nome", "link"],
    "whatsapp_consent": "consentimento", "attribution_days": 7, "webhooks_registered_at": None,
}


class CartError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(code)
        self.code = code
        self.message = message
        self.status = status


def _text(value: Any, limit: int = 500) -> str:
    return str(value or "").strip()[:limit]


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _dt(value: Any) -> Optional[datetime]:
    raw = _text(value, 40)
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def whatsapp_to(phone: Any) -> Optional[str]:
    raw = _text(phone, 40)
    digits = re.sub(r"\D", "", raw)
    if not raw.startswith("+") and len(digits) in (10, 11):
        digits = f"55{digits}"
    return digits if 12 <= len(digits) <= 15 else None


# ---------------------------------------------------------------- webhook → carrinho

def minimize(payload: Dict[str, Any]) -> Dict[str, Any]:
    """O que fica gravado do checkout: sem e-mail/telefone/nome em claro."""
    from .crypto import encrypt_secret
    from .whatsapp_insights import phone_key
    customer = payload.get("customer") if isinstance(payload.get("customer"), dict) else {}
    shipping = payload.get("shipping_address") if isinstance(payload.get("shipping_address"), dict) else {}
    billing = payload.get("billing_address") if isinstance(payload.get("billing_address"), dict) else {}
    email = email_marketing.valid_email(payload.get("email") or customer.get("email"))
    phone = _text(payload.get("phone") or shipping.get("phone") or billing.get("phone") or customer.get("phone"), 40)
    first = _text(customer.get("first_name") or shipping.get("first_name") or billing.get("first_name"), 80)
    contact = {k: v for k, v in (("email", email), ("phone", phone), ("first_name", first)) if v}
    items = []
    for line in (payload.get("line_items") or [])[:20]:
        if isinstance(line, dict):
            items.append({"title": _text(line.get("title"), 160), "variant": _text(line.get("variant_title"), 120) or None,
                          "quantity": int(_num(line.get("quantity")) or 1), "price": round(_num(line.get("price")), 2),
                          "product_id": _text(line.get("product_id"), 40) or None})
    return {
        "minimized": True, "id": _text(payload.get("id"), 80), "token": _text(payload.get("token"), 80) or None,
        "cart_token": _text(payload.get("cart_token"), 80) or None, "created_at": payload.get("created_at"),
        "updated_at": payload.get("updated_at"), "completed_at": payload.get("completed_at"),
        "total_price": round(_num(payload.get("total_price")), 2), "currency": _text(payload.get("currency") or payload.get("presentment_currency"), 8) or None,
        "abandoned_checkout_url": _text(payload.get("abandoned_checkout_url"), 1000) or None, "line_items": items,
        "email_hash": email_marketing.email_hash(email) if email else None, "phone_key": phone_key(phone) if phone else None,
        "contact_enc": encrypt_secret(json.dumps(contact)) if contact else None,
        "accepts_marketing": bool(payload.get("buyer_accepts_marketing")),
    }


def _contact(cart: Dict[str, Any]) -> Dict[str, str]:
    from .crypto import decrypt_secret
    if not cart.get("contact_enc"):
        return {}
    try:
        return json.loads(decrypt_secret(cart["contact_enc"]))
    except (RuntimeError, ValueError):
        return {}


async def get_settings(client_id: str) -> Dict[str, Any]:
    rows = await sb_select(SETTINGS, select=",".join(SETTING_FIELDS), filters={"client_id": f"eq.{client_id}"}, limit=1)
    settings = {**DEFAULTS, **(rows[0] if rows else {})}
    settings["email_design"] = settings.get("email_design") if (settings.get("email_design") or {}).get("blocks") else email_builder.default_cart_design()
    return settings


def clean_settings(patch: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if "enabled" in patch:
        out["enabled"] = bool(patch["enabled"])
    if "steps" in patch:
        steps = []
        for step in (patch.get("steps") or [])[:MAX_STEPS]:
            channel = (step or {}).get("channel")
            if channel not in ("email", "whatsapp"):
                raise CartError("INVALID_STEP", "Cada passo precisa ser e-mail ou WhatsApp.")
            delay = int(_num((step or {}).get("delay_minutes")))
            if not 15 <= delay <= 60 * 24 * 7:
                raise CartError("INVALID_DELAY", "O tempo de cada passo vai de 15 minutos a 7 dias.")
            steps.append({"channel": channel, "delay_minutes": delay})
        if [s["delay_minutes"] for s in steps] != sorted(s["delay_minutes"] for s in steps):
            raise CartError("INVALID_ORDER", "Os passos precisam estar em ordem de tempo.")
        out["steps"] = steps
    if "email_subject" in patch:
        out["email_subject"] = _text(patch.get("email_subject"), 200) or DEFAULTS["email_subject"]
    if "email_design" in patch:
        out["email_design"] = email_builder.normalize_design(patch.get("email_design"))
    if "email_custom_html" in patch:
        out["email_custom_html"] = email_builder.sanitize_html(str(patch.get("email_custom_html") or "")) or None
    if "email_consent" in patch:
        out["email_consent"] = patch["email_consent"] if patch["email_consent"] in ("todos", "consentimento") else "todos"
    if "whatsapp_consent" in patch:
        out["whatsapp_consent"] = patch["whatsapp_consent"] if patch["whatsapp_consent"] in ("consentimento", "consentimento_ou_conversa", "todos") else "consentimento"
    if "whatsapp_number_id" in patch:
        out["whatsapp_number_id"] = _text(patch.get("whatsapp_number_id"), 40) or None
    if "whatsapp_template" in patch:
        out["whatsapp_template"] = _text(patch.get("whatsapp_template"), 512) or None
    if "whatsapp_language" in patch:
        out["whatsapp_language"] = _text(patch.get("whatsapp_language"), 12) or "pt_BR"
    if "whatsapp_variables" in patch:
        variables = [v for v in (patch.get("whatsapp_variables") or []) if v in WA_VARIABLES][:4]
        out["whatsapp_variables"] = variables
    if "attribution_days" in patch:
        out["attribution_days"] = max(1, min(int(_num(patch.get("attribution_days")) or 7), 30))
    return out


async def save_settings(client_id: str, patch: Dict[str, Any], *, user_id: Optional[str]) -> Dict[str, Any]:
    clean = clean_settings(patch)
    current = await get_settings(client_id)
    merged = {**current, **clean}
    if merged["enabled"]:
        channels = {s["channel"] for s in merged["steps"]}
        if not merged["steps"]:
            raise CartError("NO_STEPS", "Inclua pelo menos um passo na sequência.")
        if "whatsapp" in channels and not merged.get("whatsapp_template"):
            raise CartError("NO_TEMPLATE", "Escolha o template aprovado do WhatsApp para o passo de WhatsApp.")
        if "email" in channels:
            email_marketing.sender(await email_marketing.get_settings(client_id))
    await sb_upsert(SETTINGS, [{"client_id": client_id, **clean, "updated_by": user_id, "updated_at": _now().isoformat()}],
                    on_conflict="client_id")
    return await get_settings(client_id)


def first_due(created: Optional[datetime], steps: List[Dict[str, Any]], done: int) -> Optional[str]:
    if not created or done >= len(steps):
        return None
    return (created + timedelta(minutes=int(steps[done]["delay_minutes"]))).isoformat()


async def upsert_checkout(client_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
    """Grava/atualiza o carrinho a partir do checkout minimizado. Nunca mexe no andamento da sequência."""
    if not data.get("minimized"):
        data = minimize(data)
    checkout_id = _text(data.get("id"), 80)
    if not checkout_id:
        return {"ignored": "sem_id"}
    rows = await sb_select(CARTS, select="checkout_id,status,steps_done,contact_enc",
                           filters={"client_id": f"eq.{client_id}", "checkout_id": f"eq.{checkout_id}"}, limit=1)
    content = {"checkout_token": data.get("token"), "cart_token": data.get("cart_token"), "created_at_shop": data.get("created_at"),
               "updated_at_shop": data.get("updated_at"), "completed_at": data.get("completed_at"), "value": data.get("total_price") or 0,
               "currency": data.get("currency"), "items": data.get("line_items") or [], "recovery_url": data.get("abandoned_checkout_url"),
               "accepts_marketing": bool(data.get("accepts_marketing")), "updated_at": _now().isoformat()}
    for key in ("email_hash", "phone_key", "contact_enc"):
        if data.get(key):
            content[key] = data[key]
    if rows:
        current = rows[0]
        filters = {"client_id": f"eq.{client_id}", "checkout_id": f"eq.{checkout_id}",
                   "status": f"eq.{current['status']}"}
        if current["status"] == "sem_contato" and data.get("completed_at"):
            content.update(status="comprou_sem_contato", contact_enc=None, next_step_at=None)
        elif current["status"] == "sem_contato" and data.get("contact_enc"):
            settings = await get_settings(client_id)
            created = _dt(data.get("created_at")) or _now()
            if _now() - created <= timedelta(days=EXPIRE_DAYS):
                content.update(status="aberto", next_step_at=first_due(created, settings["steps"], 0))
            else:
                content.update(status="expirado", contact_enc=None, next_step_at=None)
        elif current["status"] != "aberto":
            content.pop("contact_enc", None)
        await sb_update(CARTS, filters=filters, patch=content, returning="minimal")
        return {"updated": True}
    has_contact = bool(data.get("email_hash") or data.get("phone_key"))
    if data.get("completed_at"):
        status = "comprou_sem_contato"
    else:
        status = "aberto" if has_contact else "sem_contato"
    settings = await get_settings(client_id)
    row = {"client_id": client_id, "checkout_id": checkout_id, **content, "status": status, "steps_done": 0,
           "next_step_at": first_due(_dt(data.get("created_at")) or _now(), settings["steps"], 0) if status == "aberto" else None}
    if status != "aberto":
        row["contact_enc"] = None
    await sb_upsert(CARTS, [row], on_conflict="client_id,checkout_id")
    return {"created": True, "status": status}


async def on_order(client_id: str, order: Dict[str, Any]) -> Dict[str, Any]:
    """Pedido novo: fecha o carrinho do mesmo checkout (recuperado se houve contato dentro da janela)."""
    token = _text(order.get("checkout_token"), 80)
    checkout_id = _text(order.get("checkout_id"), 80)
    if not token and not checkout_id:
        return {"ignored": True}
    filters = {"client_id": f"eq.{client_id}"}
    filters["or"] = f"(checkout_id.eq.{checkout_id or '-'},checkout_token.eq.{token or '-'})"
    rows = await sb_select(CARTS, select="checkout_id,status,steps_done,last_touch_at", filters=filters, limit=1)
    if not rows or rows[0]["status"] not in ("aberto", "expirado"):
        return {"ignored": True}
    settings = await get_settings(client_id)
    return await _close(client_id, rows[0], order_id=_text(order.get("id"), 40), value=_num(order.get("total_price")),
                        at=_dt(order.get("created_at")) or _now(), attribution_days=int(settings["attribution_days"]))


def outcome(cart: Dict[str, Any], *, at: datetime, attribution_days: int) -> str:
    last = _dt(cart.get("last_touch_at"))
    if int(cart.get("steps_done") or 0) > 0 and last and last <= at <= last + timedelta(days=attribution_days):
        return "recuperado"
    return "comprou_sem_contato"


async def _close(client_id: str, cart: Dict[str, Any], *, order_id: str, value: float, at: datetime, attribution_days: int) -> Dict[str, Any]:
    status = outcome(cart, at=at, attribution_days=attribution_days)
    patch = {"status": status, "next_step_at": None, "contact_enc": None, "updated_at": _now().isoformat(), "recovered_order_id": order_id or None}
    if status == "recuperado":
        patch.update({"recovered_value": round(value, 2), "recovered_at": at.isoformat()})
    await sb_update(CARTS, filters={"client_id": f"eq.{client_id}", "checkout_id": f"eq.{cart['checkout_id']}"}, patch=patch, returning="minimal")
    return {"status": status}


# ---------------------------------------------------------------- envio

async def _bought_since(client_id: str, email: Optional[str], since: str) -> Optional[Dict[str, Any]]:
    """Confere na loja se a pessoa comprou depois do abandono (mesmo sem o checkout ligado ao pedido).
    Shopify e Wake/FBITS (pedidos sincronizados); as duas leituras são independentes."""
    if not email:
        return None
    try:
        rows = await sb_select("shopify_orders", select="shopify_order_id,total_price,created_at_shopify",
                               filters={"client_id": f"eq.{client_id}", "email": f"ilike.{email}", "created_at_shopify": f"gte.{since}",
                                        "cancelled_at": "is.null"}, order="created_at_shopify.asc", limit=1)
    except Exception:  # noqa: BLE001
        rows = []
    if rows:
        return rows[0]
    try:
        rows = await sb_select("fbits_orders", select="order_id,total_value,order_date",
                               filters={"client_id": f"eq.{client_id}", "customer_email": f"ilike.{email}", "order_date": f"gte.{since}",
                                        "is_valid": "is.true"}, order="order_date.asc", limit=1)
    except Exception:  # noqa: BLE001
        rows = []
    if rows:
        r = rows[0]
        return {"shopify_order_id": r.get("order_id"), "total_price": r.get("total_value"), "created_at_shopify": r.get("order_date")}
    return None


async def _talked_on_whatsapp(client_id: str, pkey: Optional[str]) -> bool:
    if not pkey:
        return False
    rows = await sb_select("whatsapp_threads", select="id", filters={"client_id": f"eq.{client_id}", "phone_key": f"eq.{pkey}"}, limit=1)
    return bool(rows)


def _money(value: Any) -> str:
    return f"R$ {_num(value):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def wa_params(names: List[str], *, first_name: str, cart: Dict[str, Any]) -> List[str]:
    items = cart.get("items") or []
    first_item = _text((items[0] or {}).get("title"), 60) if items else "seus itens"
    values = {"nome": first_name or "tudo bem", "produto": first_item + (f" e mais {len(items) - 1}" if len(items) > 1 else ""),
              "valor": _money(cart.get("value")), "link": _text(cart.get("recovery_url"), 1000)}
    return [values[n] for n in names]


async def _send_email(client_id: str, cart: Dict[str, Any], contact: Dict[str, str], settings: Dict[str, Any], step: int) -> Tuple[str, str, Optional[str]]:
    email = contact.get("email")
    if not email:
        return "pulado", "sem e-mail", None
    if settings["email_consent"] == "consentimento" and not cart.get("accepts_marketing"):
        return "pulado", "sem consentimento de marketing", None
    ehash = email_marketing.email_hash(email)
    if ehash in await email_marketing.suppressed(client_id):
        return "pulado", "descadastrado", None
    from . import saas
    if (await saas.remaining(client_id, "email_sends_month")) == 0:
        return "pulado", "limite do plano", None
    sender_settings = await email_marketing.get_settings(client_id)
    first = contact.get("first_name") or ""
    variables = {"nome": first or "Olá", "primeiro_nome": first or "Olá", "marca": _text(sender_settings.get("from_name"), 80),
                 "link_carrinho": _text(cart.get("recovery_url"), 1000), "valor_carrinho": _money(cart.get("value")),
                 "link_loja": _text(sender_settings.get("store_url"), 300), "descadastro": email_marketing.unsubscribe_url(client_id, ehash)}
    html, text = email_builder.render(settings["email_design"], sender_settings, variables, items=cart.get("items") or [],
                                      custom_html=settings.get("email_custom_html"))
    subject = email_builder.fill(_text(settings["email_subject"], 200), variables)
    msg = email_marketing._message(sender_settings, email, subject, html, text, variables["descadastro"],
                                   [{"name": "kind", "value": "carrinho"}])
    idem = f"carrinho/{client_id}/{cart['checkout_id']}/{step}"
    ids = await email_resend.send_batch([msg], idem=idem)
    await email_marketing._insert_ignore([{"client_id": client_id, "kind": "carrinho", "checkout_id": cart["checkout_id"],
                                           "email_hash": ehash, "idem_key": idem, "resend_id": ids[0],
                                           "status": "enviado" if ids[0] else "simulado"}])
    return ("enviado" if ids[0] else "simulado"), "", ids[0]


async def _send_whatsapp(client_id: str, cart: Dict[str, Any], contact: Dict[str, str], settings: Dict[str, Any]) -> Tuple[str, str, Optional[str]]:
    if not valid_recovery_url(cart.get("recovery_url")) or "link" not in settings.get("whatsapp_variables", []):
        return "pulado", "link de recuperação inválido ou não configurado", None
    from . import whatsapp_transport
    to = whatsapp_to(contact.get("phone"))
    if not to:
        return "pulado", "sem telefone", None
    # "todos": a marca escolheu falar com todo carrinho com telefone (responsabilidade dela pelo opt-in).
    allowed = bool(cart.get("accepts_marketing")) or settings.get("whatsapp_consent") == "todos"
    if not allowed and settings["whatsapp_consent"] == "consentimento_ou_conversa":
        allowed = await _talked_on_whatsapp(client_id, cart.get("phone_key"))
    if not allowed:
        return "pulado", "sem consentimento de marketing", None
    if not settings.get("whatsapp_template"):
        return "pulado", "template não escolhido", None
    from . import saas
    if (await saas.remaining(client_id, "whatsapp_month")) == 0:
        return "pulado", "limite do plano", None
    params = wa_params(list(settings.get("whatsapp_variables") or []), first_name=contact.get("first_name") or "", cart=cart)
    if (os.getenv("WHATSAPP_MARKETING_SEND_ENABLED") or "").strip().lower() != "true":
        return "simulado", "", None
    if not await whatsapp_transport.select(client_id, settings.get("whatsapp_number_id")):
        return "pulado", "transmissor indisponível", None
    message_id = await whatsapp_transport.send_template(client_id, number_id=settings.get("whatsapp_number_id"), to=to,
                                                     template=settings["whatsapp_template"], language=settings["whatsapp_language"], params=params)
    return "enviado", "", message_id or None


async def _advance(client_id: str, cart: Dict[str, Any], settings: Dict[str, Any]) -> str:
    created = _dt(cart.get("created_at_shop")) or _now()
    steps = settings["steps"]
    done = int(cart.get("steps_done") or 0)
    filters = {"client_id": f"eq.{client_id}", "checkout_id": f"eq.{cart['checkout_id']}"}
    if done >= len(steps):
        # Sequência terminou e a janela de atribuição passou sem compra.
        await sb_update(CARTS, filters=filters, patch={"status": "expirado", "next_step_at": None, "contact_enc": None,
                                                        "updated_at": _now().isoformat()}, returning="minimal")
        return "expirado"
    if _now() - created > timedelta(days=EXPIRE_DAYS):
        await sb_update(CARTS, filters=filters, patch={"status": "expirado", "next_step_at": None, "contact_enc": None,
                                                        "updated_at": _now().isoformat()}, returning="minimal")
        return "expirado"
    contact = _contact(cart)
    bought = await _bought_since(client_id, contact.get("email"), created.isoformat())
    if bought:
        result = await _close(client_id, cart, order_id=_text(bought.get("shopify_order_id"), 40), value=_num(bought.get("total_price")),
                              at=_dt(bought.get("created_at_shopify")) or _now(), attribution_days=int(settings["attribution_days"]))
        return result["status"]
    step = steps[done]
    try:
        if step["channel"] == "email":
            status, reason, provider_id = await _send_email(client_id, cart, contact, settings, done)
        else:
            status, reason, provider_id = await _send_whatsapp(client_id, cart, contact, settings)
    except Exception as exc:  # noqa: BLE001 — o passo fica registrado como falha e a sequência segue
        status, reason, provider_id = "falhou", getattr(exc, "code", type(exc).__name__), None
    if status == "pulado" and reason == "transmissor indisponível":
        await sb_update(CARTS, filters={**filters, "steps_done": f"eq.{done}"},
                        patch={"next_step_at": (_now() + timedelta(minutes=15)).isoformat(),
                               "updated_at": _now().isoformat()}, returning="minimal")
        return status
    await sb_upsert(TOUCHES, [{"client_id": client_id, "checkout_id": cart["checkout_id"], "step": done, "channel": step["channel"],
                               "status": status, "reason": reason or None, "provider_id": provider_id, "at": _now().isoformat()}],
                    on_conflict="client_id,checkout_id,step")
    touched = status == "enviado"
    next_at = first_due(created, steps, done + 1)
    if next_at is None:
        last = _now() if touched else (_dt(cart.get("last_touch_at")) or _now())
        next_at = (last + timedelta(days=int(settings["attribution_days"]))).isoformat()
    patch = {"steps_done": done + 1, "next_step_at": next_at, "updated_at": _now().isoformat()}
    if touched:
        patch["last_touch_at"] = _now().isoformat()
    await sb_update(CARTS, filters=filters, patch=patch, returning="minimal")
    return status


def valid_recovery_url(value: Any) -> bool:
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        return False
    try:
        url = urlsplit(value)
        return bool(url.scheme == "https" and url.hostname and not url.username and not url.password and (url.path not in ("", "/") or url.query))
    except ValueError:
        return False


async def recover_now(client_id: str, checkout_id: str) -> Dict[str, Any]:
    """One manual WhatsApp attempt, independent of the automatic sequence."""
    if not checkout_id.isdecimal():
        raise CartError("INVALID_CHECKOUT", "Checkout inválido.")
    settings = await get_settings(client_id)
    rows = await sb_select(CARTS, select="*", filters={"client_id": f"eq.{client_id}", "checkout_id": f"eq.{checkout_id}", "status": "eq.pausado"}, limit=1)
    if not rows:
        raise CartError("INVALID_CHECKOUT", "Carrinho não está pausado.")
    cart = rows[0]
    created = _dt(cart.get("created_at_shop"))
    contact = _contact(cart)
    if not created or _now() - created > timedelta(days=EXPIRE_DAYS) or cart.get("steps_done") or not valid_recovery_url(cart.get("recovery_url")):
        raise CartError("INVALID_CHECKOUT", "Carrinho expirado, já processado ou sem link válido.")
    if not contact.get("email") or not whatsapp_to(contact.get("phone")):
        raise CartError("INVALID_CHECKOUT", "Contato incompleto para verificar compra e enviar WhatsApp.")
    if await _bought_since(client_id, contact.get("email"), created.isoformat()):
        raise CartError("INVALID_CHECKOUT", "Cliente já comprou.")
    from . import whatsapp_transport
    if not await whatsapp_transport.select(client_id, settings.get("whatsapp_number_id")):
        raise CartError("RECOVERY_DISABLED", "Envio real de WhatsApp indisponível.")
    templates = await whatsapp_transport.list_templates(client_id, settings.get("whatsapp_number_id"))
    if not any(t.get("name") == settings.get("whatsapp_template") and t.get("status") == "APPROVED" and t.get("language") == settings.get("whatsapp_language") for t in templates):
        raise CartError("RECOVERY_DISABLED", "Configure um template aprovado para recuperação.")
    # Atomic conditional claim prevents concurrent manual/automatic activation.
    filters = {"client_id": f"eq.{client_id}", "checkout_id": f"eq.{checkout_id}", "status": "eq.pausado", "steps_done": "eq.0"}
    claimed = await sb_update(CARTS, filters=filters, patch={"steps_done": 1, "updated_at": _now().isoformat()}, returning="representation")
    if not claimed:
        raise CartError("INVALID_CHECKOUT", "Carrinho já processado.")
    try:
        status, reason, provider_id = await _send_whatsapp(client_id, cart, contact, settings)
    except Exception as exc:
        status, reason, provider_id = "falhou", getattr(exc, "code", type(exc).__name__), None
    await sb_upsert(TOUCHES, [{"client_id": client_id, "checkout_id": checkout_id, "step": 0, "channel": "whatsapp", "status": status, "reason": reason or None, "provider_id": provider_id, "at": _now().isoformat()}], on_conflict="client_id,checkout_id,step")
    if status == "enviado":
        await sb_update(CARTS, filters={"client_id": f"eq.{client_id}", "checkout_id": f"eq.{checkout_id}"}, patch={"last_touch_at": _now().isoformat()}, returning="minimal")
    elif status == "pulado":
        # No provider request was made: allow a corrected manual attempt.
        await sb_update(CARTS, filters={"client_id": f"eq.{client_id}", "checkout_id": f"eq.{checkout_id}", "status": "eq.pausado", "steps_done": "eq.1"}, patch={"steps_done": 0, "updated_at": _now().isoformat()}, returning="minimal")
    return {"status": status, "reason": reason}


async def activate_imported(client_id: str, checkout_id: Optional[str] = None) -> Dict[str, int]:
    settings = await get_settings(client_id)
    if not settings["enabled"] or not settings["steps"]:
        raise CartError("RECOVERY_DISABLED", "Configure e ative a recuperação antes de liberar carrinhos.")
    filters = {"client_id": f"eq.{client_id}", "status": "eq.pausado"}
    if checkout_id is not None:
        if not checkout_id.isdecimal():
            raise CartError("INVALID_CHECKOUT", "Checkout inválido.")
        filters["checkout_id"] = f"eq.{checkout_id}"
    rows = await sb_select(CARTS, select="checkout_id,created_at_shop,recovery_url,contact_enc,accepts_marketing,phone_key,steps_done", filters=filters, limit=200)
    result = {"queued": 0, "blocked": 0}
    for cart in rows:
        created = _dt(cart.get("created_at_shop"))
        contact = _contact(cart)
        if not created or _now() - created > timedelta(days=EXPIRE_DAYS) or not valid_recovery_url(cart.get("recovery_url")) or not (contact.get("email") or contact.get("phone")) or cart.get("steps_done"):
            result["blocked"] += 1
            continue
        await sb_update(CARTS, filters={"client_id": f"eq.{client_id}", "checkout_id": f"eq.{cart['checkout_id']}", "status": "eq.pausado"}, patch={"status": "aberto", "next_step_at": first_due(created, settings["steps"], 0), "updated_at": _now().isoformat()}, returning="minimal")
        result["queued"] += 1
    return result


async def process_due() -> Dict[str, Any]:
    rows = await sb_select(CARTS, select="client_id,checkout_id,created_at_shop,value,items,recovery_url,email_hash,phone_key,contact_enc,"
                                         "accepts_marketing,steps_done,last_touch_at",
                           filters={"status": "eq.aberto", "next_step_at": f"lte.{_now().isoformat()}"}, order="next_step_at.asc", limit=DUE_LIMIT)
    cache: Dict[str, Dict[str, Any]] = {}
    total: Dict[str, int] = {"carts": 0, "errors": 0, "paused": 0}
    for cart in rows:
        cid = cart["client_id"]
        try:
            if cid not in cache:
                cache[cid] = await get_settings(cid)
            if not cache[cid]["enabled"]:
                total["paused"] += 1
                continue
            status = await _advance(cid, cart, cache[cid])
            total["carts"] += 1
            total[status] = total.get(status, 0) + 1
        except Exception as exc:  # noqa: BLE001
            total["errors"] += 1
            print(f"[cart_recovery] cart_failed client_id={cid} {type(exc).__name__}")
    return total


# ---------------------------------------------------------------- leitura

def summarize(carts: List[Dict[str, Any]], touches: List[Dict[str, Any]]) -> Dict[str, Any]:
    abandoned = [c for c in carts if c["status"] not in ("comprou_sem_contato",) or int(c.get("steps_done") or 0) > 0]
    recovered = [c for c in carts if c["status"] == "recuperado"]
    contacted = [c for c in carts if int(c.get("steps_done") or 0) > 0]
    by_channel: Dict[str, Dict[str, int]] = {}
    for t in touches:
        slot = by_channel.setdefault(t["channel"], {"enviado": 0, "simulado": 0, "pulado": 0, "falhou": 0})
        slot[t["status"]] = slot.get(t["status"], 0) + 1
    recovered_value = round(sum(_num(c.get("recovered_value")) for c in recovered), 2)
    return {"carts": len(abandoned), "abandoned_value": round(sum(_num(c.get("value")) for c in abandoned), 2),
            "contacted": len(contacted), "recovered": len(recovered), "recovered_value": recovered_value,
            "recovery_rate": round(len(recovered) / len(contacted) * 100, 1) if contacted else None,
            "bought_without_contact": sum(1 for c in carts if c["status"] == "comprou_sem_contato"),
            "open": sum(1 for c in carts if c["status"] == "aberto"), "by_channel": by_channel}


async def overview(client_id: str, days: int = 30, *, include_contact: bool = False) -> Dict[str, Any]:
    from .sales_by_origin import _paged
    since = (_now() - timedelta(days=max(1, min(days, 180)))).isoformat()
    carts, _ = await _paged(CARTS, select="checkout_id,created_at_shop,value,items,status,steps_done,last_touch_at,recovered_value,recovered_at" + (",contact_enc,recovery_url,accepts_marketing" if include_contact else ""),
                            filters={"client_id": f"eq.{client_id}", "created_at_shop": f"gte.{since}"}, order="created_at_shop.desc")
    touches, _ = await _paged(TOUCHES, select="checkout_id,step,channel,status,reason,at,provider_id",
                              filters={"client_id": f"eq.{client_id}", "at": f"gte.{since}"}, order="at.desc")
    last_touch: Dict[str, Dict[str, Any]] = {}
    history: Dict[str, List[Dict[str, Any]]] = {}
    for t in touches:
        last_touch.setdefault(t["checkout_id"], t)
        history.setdefault(t["checkout_id"], []).append({k: t.get(k) for k in ("step", "channel", "status", "reason", "at", "provider_id")})
    recent = []
    for c in carts[:50]:
        items = c.get("items") or []
        touch = last_touch.get(c["checkout_id"])
        contact = _contact(c) if include_contact else {}
        recent.append({"checkout_id": c["checkout_id"], "created_at": c.get("created_at_shop"), "value": _num(c.get("value")),
                       "items": len(items), "first_item": _text((items[0] or {}).get("title"), 80) if items else None,
                       "status": c["status"], "steps_done": int(c.get("steps_done") or 0),
                       "last_touch": {"channel": touch["channel"], "status": touch["status"], "reason": touch.get("reason"), "at": touch["at"]} if touch else None,
                       "recovered_value": _num(c.get("recovered_value")) or None,
                       **({"customer_name": contact.get("first_name"), "phone": contact.get("phone"), "email": contact.get("email"),
                           "recovery_url": c.get("recovery_url") if valid_recovery_url(c.get("recovery_url")) else None,
                           "history": history.get(c["checkout_id"], []),
                           "products": [{"title": _text(item.get("title"), 160), "quantity": int(_num(item.get("quantity")) or 1)} for item in items if isinstance(item, dict)],
                           "accepts_marketing": bool(c.get("accepts_marketing"))} if include_contact else {})})
    settings = await get_settings(client_id)
    from .commerce_context import resolve_commerce_provider
    provider = _text((await resolve_commerce_provider(client_id)).get("provider"), 20).lower() or None
    return {"days": days, "provider": provider, "summary": summarize(carts, touches), "recent": recent, "settings": settings,
            "inbound_url": inbound_url(client_id) if provider != "shopify" else None,
            "simulated": {"email": not email_resend.send_enabled(),
                          "whatsapp": (os.getenv("WHATSAPP_MARKETING_SEND_ENABLED") or "").strip().lower() != "true"}}


# ---------------------------------------------------------------- qualquer plataforma (webhook genérico)
# Wake/FBITS, Nuvemshop, VTEX, Tray, WooCommerce, Loja Integrada ou um Zapier/Make: a loja (ou a automação) manda
# o carrinho para o endereço da empresa. O endereço leva um código assinado (HMAC) da empresa: sem login, sem
# tabela nova, e um código não abre outra empresa.

def inbound_token(client_id: str) -> str:
    import hashlib
    import hmac
    from .crypto import _resolve_secret_material
    secret = (os.getenv("CART_INBOUND_SECRET") or "").strip() or _resolve_secret_material()
    return hmac.new(secret.encode(), f"cart-inbound:{client_id}".encode(), hashlib.sha256).hexdigest()[:40]


def inbound_valid(client_id: str, token: str) -> bool:
    import hmac
    try:
        return hmac.compare_digest(inbound_token(client_id), str(token or ""))
    except RuntimeError:
        return False


def inbound_url(client_id: str) -> Optional[str]:
    base = email_resend.public_api_url() or _text(os.getenv("RENDER_EXTERNAL_URL"), 300).rstrip("/")
    try:
        token = inbound_token(client_id)
    except RuntimeError:
        return None
    path = f"/api/cart-recovery/inbound/{client_id}/{token}"
    return f"{base}{path}" if base.startswith("https://") else path


def _first(payload: Dict[str, Any], *keys: str) -> Any:
    for key in keys:
        node: Any = payload
        for part in key.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        if node not in (None, "", []):
            return node
    return None


def from_generic(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Formato livre → checkout no formato que minimize entende. Aceita os nomes mais comuns em português e inglês."""
    name = _text(_first(payload, "first_name", "nome", "customer.first_name", "customer.name", "cliente.nome", "name"), 120)
    items = []
    for line in (_first(payload, "items", "itens", "line_items", "produtos", "products") or [])[:20]:
        if isinstance(line, dict):
            items.append({"title": _first(line, "title", "name", "nome", "produto", "product_name"),
                          "variant_title": _first(line, "variant", "variant_title", "variacao", "sku"),
                          "quantity": _first(line, "quantity", "quantidade", "qty") or 1,
                          "price": _first(line, "price", "preco", "valor", "unit_price") or 0,
                          "product_id": _first(line, "product_id", "produto_id", "id")})
    completed = _first(payload, "completed_at", "order_id", "pedido_id", "converted_at", "comprado_em")
    return {
        "id": _first(payload, "id", "cart_id", "checkout_id", "carrinho_id", "token"),
        "token": _first(payload, "token", "cart_token", "checkout_token"),
        "email": _first(payload, "email", "customer.email", "cliente.email"),
        "phone": _first(payload, "phone", "telefone", "celular", "customer.phone", "cliente.telefone"),
        "customer": {"first_name": name.split(" ")[0] if name else ""},
        "line_items": items,
        "total_price": _first(payload, "total", "total_price", "valor_total", "value", "valor", "subtotal") or 0,
        "currency": _first(payload, "currency", "moeda") or "BRL",
        "abandoned_checkout_url": _first(payload, "recovery_url", "checkout_url", "cart_url", "url", "link", "link_recuperacao"),
        "created_at": _first(payload, "created_at", "criado_em", "abandoned_at", "data") or _now().isoformat(),
        "updated_at": _first(payload, "updated_at", "atualizado_em"),
        "completed_at": (_first(payload, "completed_at", "converted_at", "comprado_em") or (_now().isoformat() if completed else None)),
        "buyer_accepts_marketing": bool(_first(payload, "accepts_marketing", "aceita_marketing", "optin", "newsletter")),
        "_order_id": _first(payload, "order_id", "pedido_id"),
    }


async def ingest_generic(client_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Carrinho de qualquer plataforma. Com pedido (order_id/completed_at) fecha o carrinho; sem, abre/atualiza."""
    data = from_generic(payload if isinstance(payload, dict) else {})
    if not _text(data.get("id"), 80):
        raise CartError("CART_ID_REQUIRED", "Envie o id do carrinho (id, cart_id ou checkout_id).")
    safe = re.sub(r"[^A-Za-z0-9_-]", "", _text(data["id"], 120))[:74]
    if not safe:
        raise CartError("CART_ID_REQUIRED", "Envie o id do carrinho (id, cart_id ou checkout_id).")
    data["id"] = f"ext-{safe}"  # não colide com o id de checkout da Shopify
    order_id = _text(data.pop("_order_id", None), 40)
    if data.get("completed_at"):
        closed = await on_order(client_id, {"checkout_id": data["id"], "id": order_id or data["id"], "total_price": data.get("total_price"),
                                            "created_at": data.get("completed_at")})
        if not closed.get("ignored"):
            return {"ok": True, "closed": closed.get("status")}
    result = await upsert_checkout(client_id, data)
    return {"ok": True, **result}


async def register_webhooks(client_id: str) -> Dict[str, Any]:
    """Assina checkouts/create e checkouts/update na loja Shopify da empresa (lojas conectadas antes disto)."""
    import httpx
    from .shopify_config import shopify_admin_url
    from .shopify_oauth import resolve_shopify_connection_context
    ctx = await resolve_shopify_connection_context(client_id)
    callback = _text(os.getenv("SHOPIFY_WEBHOOK_URL"), 500)
    if not callback.startswith("https://"):
        raise CartError("NO_WEBHOOK_URL", "SHOPIFY_WEBHOOK_URL não está configurada no servidor.", 500)
    result: Dict[str, Any] = {"registered": [], "existing": [], "failed": []}
    async with httpx.AsyncClient(timeout=20) as client:
        for topic in CHECKOUT_TOPICS:
            resp = await client.post(shopify_admin_url(ctx.shop_domain, "webhooks.json"), headers={"X-Shopify-Access-Token": ctx.access_token},
                                     json={"webhook": {"topic": topic, "address": callback, "format": "json"}})
            if resp.status_code in (200, 201):
                result["registered"].append(topic)
            elif resp.status_code == 422:
                result["existing"].append(topic)
            else:
                result["failed"].append({"topic": topic, "status": resp.status_code})
    if not result["failed"]:
        await sb_upsert(SETTINGS, [{"client_id": client_id, "webhooks_registered_at": _now().isoformat()}], on_conflict="client_id")
    return result


async def import_shopify_checkouts(client_id: str) -> Dict[str, int]:
    """Importa checkouts recentes para revisão, sem enfileirar mensagens."""
    import httpx
    from .shopify_config import shopify_admin_url
    from .shopify_oauth import resolve_shopify_connection_context

    context = await resolve_shopify_connection_context(client_id, required_scopes=("read_orders",))
    cutoff = _now() - timedelta(days=30)
    query = """
      query CartRecoveryImport($after: String, $filter: String!) {
        abandonedCheckouts(first: 50, after: $after, sortKey: CREATED_AT, reverse: true, query: $filter) {
          pageInfo { hasNextPage endCursor }
          nodes {
            id createdAt updatedAt completedAt abandonedCheckoutUrl
            shippingAddress { phone firstName }
            billingAddress { phone firstName }
            totalPriceSet { shopMoney { amount currencyCode } }
            lineItems(first: 20) {
              nodes { title variantTitle quantity originalUnitPriceSet { shopMoney { amount } } }
            }
            customer { firstName defaultEmailAddress { emailAddress } defaultPhoneNumber { phoneNumber } defaultAddress { phone } }
          }
        }
      }
    """
    result = {"imported": 0, "existing": 0, "skipped": 0}
    cursor = None
    async with httpx.AsyncClient(timeout=20) as http:
        for _ in range(3):
            try:
                response = await http.post(
                    shopify_admin_url(context.shop_domain, "graphql.json"),
                    headers={"X-Shopify-Access-Token": context.access_token},
                    json={"query": query, "variables": {"after": cursor, "filter": f"created_at:>='{cutoff.isoformat()}'"}},
                )
                response.raise_for_status()
                payload = response.json()
                page = (payload.get("data") or {}).get("abandonedCheckouts")
            except (httpx.HTTPError, ValueError, AttributeError) as exc:
                raise CartError("SHOPIFY_CART_IMPORT_FAILED", "A Shopify recusou a consulta de carrinhos.", 502) from exc
            if payload.get("errors") or not isinstance(page, dict):
                raise CartError("SHOPIFY_CART_IMPORT_FAILED", "A Shopify não retornou os carrinhos. Confira o acesso a pedidos e dados de clientes.", 502)
            for checkout in page["nodes"]:
                checkout_id = str(checkout.get("id") or "").rsplit("/", 1)[-1]
                created = _dt(checkout.get("createdAt"))
                if not checkout_id.isdecimal() or checkout.get("completedAt") or not created or created < cutoff:
                    result["skipped"] += 1
                    continue
                customer = checkout.get("customer") or {}
                money = (checkout.get("totalPriceSet") or {}).get("shopMoney") or {}
                data = minimize({
                    "id": checkout_id,
                    "email": (customer.get("defaultEmailAddress") or {}).get("emailAddress"),
                    "phone": next((p for p in (
                        (checkout.get("shippingAddress") or {}).get("phone"),
                        (checkout.get("billingAddress") or {}).get("phone"),
                        (customer.get("defaultPhoneNumber") or {}).get("phoneNumber"),
                        (customer.get("defaultAddress") or {}).get("phone"),
                    ) if p and str(p).strip()), None),
                    "customer": {"first_name": customer.get("firstName")},
                    "line_items": [{"title": item.get("title"), "variant_title": item.get("variantTitle"),
                                    "quantity": item.get("quantity"),
                                    "price": ((item.get("originalUnitPriceSet") or {}).get("shopMoney") or {}).get("amount")}
                                   for item in (checkout.get("lineItems") or {}).get("nodes", [])],
                    "total_price": money.get("amount"),
                    "currency": money.get("currencyCode"),
                    "abandoned_checkout_url": checkout.get("abandonedCheckoutUrl"),
                })
                try:
                    await sb_insert(CARTS, {
                        "client_id": client_id, "checkout_id": checkout_id, "status": "pausado",
                        "created_at_shop": created.isoformat(), "updated_at_shop": checkout.get("updatedAt"),
                        "value": data["total_price"], "currency": data["currency"], "items": data["line_items"],
                        "recovery_url": data["abandoned_checkout_url"], "contact_enc": data["contact_enc"],
                        "email_hash": data["email_hash"], "phone_key": data["phone_key"],
                    }, returning="minimal")
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code != 409 or exc.response.json().get("code") != "23505":
                        raise
                    result["existing"] += 1
                    if _now() - created > timedelta(days=EXPIRE_DAYS):
                        continue
                    filters = {"client_id": f"eq.{client_id}", "checkout_id": f"eq.{checkout_id}",
                               "status": "eq.pausado", "steps_done": "eq.0"}
                    if data.get("contact_enc"):
                        rows = await sb_select(CARTS, select="contact_enc,email_hash,phone_key",
                                               filters=filters, limit=1)
                        if rows:
                            current = rows[0]
                            existing_contact = _contact(current)
                            incoming_contact = _contact(data)
                            # Never replace an encrypted contact that could not be decoded.
                            if not current.get("contact_enc") or existing_contact:
                                merged = {**incoming_contact, **{k: v for k, v in existing_contact.items() if v}}
                                if merged != existing_contact:
                                    from .crypto import encrypt_secret
                                    patch = {"contact_enc": encrypt_secret(json.dumps(merged))}
                                    if not existing_contact.get("email") and incoming_contact.get("email"):
                                        patch["email_hash"] = data["email_hash"]
                                    if not existing_contact.get("phone") and incoming_contact.get("phone"):
                                        patch["phone_key"] = data["phone_key"]
                                    previous = current.get("contact_enc")
                                    await sb_update(CARTS, filters={**filters, "contact_enc": f"eq.{previous}" if previous else "is.null"},
                                                    patch=patch, returning="minimal")
                    if data["line_items"]:
                        await sb_update(CARTS, filters={**filters, "items": "eq.[]"},
                                        patch={"items": data["line_items"]}, returning="minimal")
                    if valid_recovery_url(data.get("abandoned_checkout_url")):
                        await sb_update(CARTS, filters={**filters, "recovery_url": "is.null"},
                                        patch={"recovery_url": data["abandoned_checkout_url"]},
                                        returning="minimal")
                else:
                    result["imported"] += 1
            info = page["pageInfo"]
            if not info["hasNextPage"]:
                break
            cursor = info["endCursor"]
    return result
