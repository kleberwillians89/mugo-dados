"""E-mail marketing da marca: remetente, públicos, campanhas, fila de envio (Resend) e descadastro.

Regras:
- O destinatário nunca é gravado em claro: ``email_sends`` guarda o hash (o mesmo da jornada). O e-mail vem da base
  de clientes da loja na hora do envio.
- Quem se descadastrou, deu bounce ou marcou spam entra em ``email_suppressions`` e não recebe mais nada da marca.
- Público "Com consentimento" (padrão) = quem aceitou receber marketing na Shopify. A FBITS não informa
  consentimento: lá só existe o público geral, e a tela avisa.
- Fila idempotente: cada destinatário tem a chave ``campanha/<id>/<hash>``; rodar o job de novo nunca duplica.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html as html_lib
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import email_builder, email_resend
from .ig_supabase import _request, sb_delete, sb_insert, sb_rpc, sb_select, sb_update, sb_upsert

SETTINGS = "email_settings"
SUPPRESSIONS = "email_suppressions"
CAMPAIGNS = "email_campaigns"
SENDS = "email_sends"
LEAD_ORIGINS = ("planilha", "capture", "whatsapp")
SHARED_ORIGINS = (*LEAD_ORIGINS, "leads_unificados")
SEGMENTS = ("consentimento", "todos", "compraram", "sem_compra", "recompra", "primeira_compra", "lista", *SHARED_ORIGINS)
SEND_PER_RUN = 1000
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,24}$", re.I)
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


class EmailError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(code)
        self.code = code
        self.message = message
        self.status = status


def _text(value: Any, limit: int = 500) -> str:
    return str(value or "").strip()[:limit]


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


def valid_email(value: Any) -> Optional[str]:
    email = _text(value, 254).lower()
    return email if _EMAIL.match(email) else None


def email_hash(value: Any) -> Optional[str]:
    from .customer_journey import email_hash as journey_hash
    return journey_hash(value)


# ---------------------------------------------------------------- remetente

SETTING_FIELDS = ("from_name", "from_email", "reply_to", "brand_color", "logo_url", "footer_text", "store_url")


async def get_settings(client_id: str) -> Dict[str, Any]:
    rows = await sb_select(SETTINGS, select=",".join(SETTING_FIELDS) + ",updated_at", filters={"client_id": f"eq.{client_id}"}, limit=1)
    return rows[0] if rows else {field: None for field in SETTING_FIELDS}


def clean_settings(patch: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for field in SETTING_FIELDS:
        if field not in patch:
            continue
        value = _text(patch.get(field), 600) or None
        if value and field in ("from_email", "reply_to") and not valid_email(value):
            raise EmailError("INVALID_EMAIL", "Confira o e-mail do remetente e o de resposta.")
        if value and field == "brand_color" and not _COLOR.match(value):
            raise EmailError("INVALID_COLOR", "A cor precisa ser no formato #RRGGBB.")
        if value and field in ("logo_url", "store_url") and not value.lower().startswith("https://"):
            raise EmailError("INVALID_URL", "Os links precisam começar com https://.")
        out[field] = value.lower() if value and field in ("from_email", "reply_to") else value
    return out


def _require_owned_links(client_id: str, values: Iterable[Any]) -> None:
    """Check literal managed URLs in structured fields or emitted HTML.

    External URLs remain supported. Not a general HTML sanitizer or a
    proof of ownership for arbitrary external hosts.
    """
    from .storage_identity import media_reference_allowed
    for value in values:
        text = html_lib.unescape(str(value or ""))
        for match in re.finditer(r"""(?:https?://|(?<!:)//)[^\s<>"'()]+""", text, flags=re.I):
            url = match.group(0)
            if url.startswith("//"):
                url = "https:" + url
            if not media_reference_allowed(url, client_id):
                raise EmailError("INVALID_MEDIA", "Arquivo fora do armazenamento autorizado desta empresa.")


def _check_campaign_media(client_id: str, campaign: Dict[str, Any], settings: Dict[str, Any]) -> None:
    urls = [settings.get("logo_url"), settings.get("store_url"), campaign.get("custom_html")]
    for block in email_builder.normalize_design(campaign.get("design"))["blocks"]:
        urls.extend((block.get("url"), block.get("href")))
    _require_owned_links(client_id, urls)


async def save_settings(client_id: str, patch: Dict[str, Any], *, user_id: Optional[str]) -> Dict[str, Any]:
    row = {"client_id": client_id, **clean_settings(patch), "updated_by": user_id, "updated_at": _now().isoformat()}
    _check_campaign_media(client_id, {}, row)
    await sb_upsert(SETTINGS, [row], on_conflict="client_id")
    return await get_settings(client_id)


async def sender_status(client_id: str) -> Dict[str, Any]:
    """Diz se a marca já pode enviar: chave do Resend, remetente e domínio verificado."""
    settings = await get_settings(client_id)
    from_email = _text(settings.get("from_email"), 160)
    status: Dict[str, Any] = {"configured": email_resend.configured(), "send_enabled": email_resend.send_enabled(),
                              "from_email": from_email or None, "domain": email_resend.domain_of(from_email) if from_email else None,
                              "domain_status": None, "ready": False}
    if status["configured"] and from_email:
        try:
            domains = await email_resend.list_domains()
            match = next((d for d in domains if d.get("name") == status["domain"]), None)
            status["domain_status"] = (match or {}).get("status") or "nao_cadastrado"
        except email_resend.ResendError as exc:
            status["domain_status"] = "indisponivel"
            print(f"[email_marketing] domains_failed client_id={client_id} code={exc.code}")
    status["ready"] = bool(status["configured"] and from_email and status["domain_status"] == "verified")
    return status


def sender(settings: Dict[str, Any]) -> str:
    name = re.sub(r"[<>\"\r\n]", "", _text(settings.get("from_name"), 80))
    email = _text(settings.get("from_email"), 160)
    if not valid_email(email):
        raise EmailError("NO_SENDER", "Configure o e-mail do remetente da marca antes de enviar.")
    return f"{name} <{email}>" if name else email


# ---------------------------------------------------------------- descadastro

def _unsub_key() -> bytes:
    for name in ("EMAIL_UNSUBSCRIBE_SECRET", "TOKEN_ENCRYPTION_KEY", "SUPABASE_SERVICE_ROLE_KEY"):
        value = (os.getenv(name) or "").strip()
        if value:
            return hashlib.sha256(f"mugo-unsub:{value}".encode()).digest()
    raise RuntimeError("Sem segredo para o link de descadastro")


def unsubscribe_token(client_id: str, ehash: str) -> str:
    payload = f"{client_id}|{ehash}"
    sig = hmac.new(_unsub_key(), payload.encode(), hashlib.sha256).hexdigest()[:24]
    return base64.urlsafe_b64encode(f"{payload}|{sig}".encode()).decode().rstrip("=")


def parse_unsubscribe_token(token: str) -> Optional[Tuple[str, str]]:
    try:
        raw = base64.urlsafe_b64decode(_text(token, 400) + "=" * (-len(_text(token, 400)) % 4)).decode()
        client_id, ehash, sig = raw.split("|")
    except (ValueError, UnicodeDecodeError):
        return None
    expected = hmac.new(_unsub_key(), f"{client_id}|{ehash}".encode(), hashlib.sha256).hexdigest()[:24]
    return (client_id, ehash) if hmac.compare_digest(sig, expected) and len(ehash) == 32 else None


def unsubscribe_url(client_id: str, ehash: str) -> str:
    base = email_resend.public_api_url()
    return f"{base}/api/email/unsubscribe?t={unsubscribe_token(client_id, ehash)}" if base else ""


async def suppress(client_id: str, ehash: str, reason: str) -> None:
    await sb_upsert(SUPPRESSIONS, [{"client_id": client_id, "email_hash": ehash, "reason": reason, "at": _now().isoformat()}],
                    on_conflict="client_id,email_hash")


async def suppressed(client_id: str) -> set:
    from .sales_by_origin import _paged
    rows, _ = await _paged(SUPPRESSIONS, select="email_hash", filters={"client_id": f"eq.{client_id}"}, order="email_hash.asc")
    return {r["email_hash"] for r in rows}


# ---------------------------------------------------------------- públicos

async def import_email_consents(client_id: str, filename: str, raw: bytes, user_id: str) -> dict:
    from .crypto import encrypt_secret
    from .relationship_contacts import _EMAIL_HEADERS, _NAME_HEADERS, _norm, _pick, read_sheet

    header, *rows = read_sheet(filename, raw) or [[]]
    email_col, name_col = _pick(header, _EMAIL_HEADERS), _pick(header, _NAME_HEADERS)
    headers = [_norm(cell) for cell in header]
    consent_col = next((i for i, cell in enumerate(headers)
                        if cell in ("aceita novidades", "aceite email", "consentimento email")), None)
    if email_col is None or consent_col is None:
        raise EmailError("INVALID_SHEET", "Inclua as colunas E-mail e Aceita Novidades ou Consentimento E-mail.")
    entries = {}
    for row in rows:
        def cell(index):
            return row[index] if index is not None and index < len(row) else ""
        address = valid_email(cell(email_col))
        answer = _norm(cell(consent_col))
        if not address or answer not in ("sim", "nao"):
            continue
        previous = entries.get(address)
        consent = answer == "sim" and (previous is None or previous["consent"])
        name = _text(cell(name_col), 160)
        entries[address] = {
            "client_id": client_id, "email_hash": email_hash(address),
            "email_ciphertext": encrypt_secret(address), "name_ciphertext": encrypt_secret(name) if name else None,
            "consent": consent, "source_file": _text(filename, 200), "confirmed_by": user_id,
            "recorded_at": _now().isoformat(),
        }
    records = list(entries.values())
    for offset in range(0, len(records), 500):
        await sb_upsert("email_imported_consents", records[offset:offset + 500], on_conflict="client_id,email_hash")
    return {"with_consent": sum(item["consent"] for item in records), "recorded": len(records)}


async def _imported_email_consents(client_id: str) -> list[dict]:
    from .sales_by_origin import _paged

    rows, _ = await _paged("email_imported_consents", select="email_hash,email_ciphertext,name_ciphertext,consent",
                           filters={"client_id": f"eq.{client_id}"}, order="email_hash.asc", max_rows=120_000)
    return rows


async def load_contacts(client_id: str) -> Tuple[str, List[Dict[str, Any]]]:
    """Clientes da loja com e-mail: {email, hash, first_name, name, consent, orders, last_order_at}."""
    from .commerce_context import FBITS, SHOPIFY, resolve_commerce_provider
    from .sales_by_origin import _paged
    provider = _text((await resolve_commerce_provider(client_id)).get("provider"), 20).lower()
    since = (_now() - timedelta(days=730)).isoformat()
    contacts: Dict[str, Dict[str, Any]] = {}
    if provider == SHOPIFY:
        people, _ = await _paged("shopify_customers", select=("shopify_customer_id,email,phone,first_name,last_name,orders_count,"
                                                              "consent:raw_payload->email_marketing_consent->>state,"
                                                              "accepts:raw_payload->>accepts_marketing"),
                                 filters={"client_id": f"eq.{client_id}", "email": "not.is.null"}, order="shopify_customer_id.asc", max_rows=120_000)
        orders, _ = await _paged("shopify_orders", select="customer_id,created_at_shopify,cancelled_at",
                                 filters={"client_id": f"eq.{client_id}", "created_at_shopify": f"gte.{since}"}, order="created_at_shopify.asc",
                                 max_rows=200_000)
        by_customer: Dict[str, List[str]] = {}
        for o in orders:
            if _text(o.get("customer_id")) and not o.get("cancelled_at"):
                by_customer.setdefault(_text(o["customer_id"]), []).append(o["created_at_shopify"])
        for p in people:
            email = valid_email(p.get("email"))
            if not email:
                continue
            dates = by_customer.get(_text(p.get("shopify_customer_id")), [])
            # Estado atual explícito do Shopify prevalece sobre o legado
            # accepts_marketing (pode continuar true após revogação).
            consent_state = _text(p.get("consent"), 30).lower()
            consent = (consent_state == "subscribed" if consent_state
                       else _text(p.get("accepts"), 10).lower() == "true")
            _merge(contacts, email, first=_text(p.get("first_name"), 80), name=f"{_text(p.get('first_name'), 80)} {_text(p.get('last_name'), 80)}".strip(),
                   consent=consent, orders=max(int(p.get("orders_count") or 0), len(dates)), last=max(dates) if dates else None,
                   first_order=min(dates) if dates else None, phone=_text(p.get("phone"), 40) or None)
    elif provider == FBITS:
        people, _ = await _paged("fbits_customers", select="fbits_customer_id,name,email,phone",
                                 filters={"client_id": f"eq.{client_id}", "email": "not.is.null"}, order="fbits_customer_id.asc", max_rows=120_000)
        orders, _ = await _paged("fbits_orders", select="customer_id,order_date,is_valid",
                                 filters={"client_id": f"eq.{client_id}", "order_date": f"gte.{since}"}, order="order_date.asc", max_rows=200_000)
        by_customer = {}
        for o in orders:
            if _text(o.get("customer_id")) and o.get("is_valid") is not False:
                by_customer.setdefault(_text(o["customer_id"]), []).append(o["order_date"])
        for p in people:
            email = valid_email(p.get("email"))
            if not email:
                continue
            dates = by_customer.get(_text(p.get("fbits_customer_id")), [])
            name = _text(p.get("name"), 160)
            _merge(contacts, email, first=name.split(" ")[0] if name else "", name=name, consent=None,
                   orders=len(dates), last=max(dates) if dates else None, first_order=min(dates) if dates else None,
                   phone=_text(p.get("phone"), 40) or None)
    from .crypto import decrypt_secret
    for row in await _imported_email_consents(client_id):
        if row["consent"] is not True:
            continue
        if row["email_hash"] in contacts:
            contacts[row["email_hash"]]["imported_email"] = True
            continue
        address = valid_email(decrypt_secret(row["email_ciphertext"]))
        if address:
            name = _text(decrypt_secret(row["name_ciphertext"]), 160) if row.get("name_ciphertext") else ""
            _merge(contacts, address, first=name.split()[0] if name else "", name=name,
                   consent=True, orders=0, last=None)
            contacts[email_hash(address)].update(imported_email=True, imported_email_only=True)
    return provider, list(contacts.values())


def _merge(contacts: Dict[str, Dict[str, Any]], email: str, *, first: str, name: str, consent: Optional[bool],
           orders: int, last: Optional[str], first_order: Optional[str] = None, phone: Optional[str] = None) -> None:
    """Contato em memória (o telefone só existe aqui, na hora do envio; nunca é gravado)."""
    ehash = email_hash(email)
    if not ehash:
        return
    current = contacts.get(ehash)
    if current is None:
        contacts[ehash] = {"email": email, "hash": ehash, "first_name": first, "name": name, "consent": consent,
                           "orders": orders, "last_order_at": last, "first_order_at": first_order, "phone": phone}
        return
    if first_order and (not current.get("first_order_at") or first_order < current["first_order_at"]):
        current["first_order_at"] = first_order
    current["phone"] = current.get("phone") or phone
    # Mesma pessoa em múltiplos registros: uma negativa explícita impede
    # que outro registro com aceite antigo reative o marketing por acidente.
    if consent is not None:
        current["consent"] = consent if current["consent"] is None else bool(current["consent"]) and bool(consent)
    current["orders"] += orders
    if last and (not current["last_order_at"] or last > current["last_order_at"]):
        current["last_order_at"] = last
    current["first_name"] = current["first_name"] or first


def clean_audience(audience: Any) -> Dict[str, Any]:
    raw = audience if isinstance(audience, dict) else {}
    segment = raw.get("segment") if raw.get("segment") in SEGMENTS else "consentimento"
    try:
        days = max(1, min(int(raw.get("days") or 90), 730))
    except (TypeError, ValueError):
        days = 90
    # Política opt-in conservadora: campanhas promocionais só a contatos com
    # aceite verificável na fonte; listas importadas não substituem o aceite.
    result = {"segment": segment, "days": days, "only_consent": True}
    if segment == "lista":
        from .relationship_lists import valid_id
        result["list_id"] = valid_id(raw.get("list_id"))
    return result


def select_audience(contacts: Iterable[Dict[str, Any]], audience: Dict[str, Any], *, blocked: set,
                    now: Optional[datetime] = None, list_hashes: Optional[set] = None) -> List[Dict[str, Any]]:
    """Função pura: quem recebe. Bloqueados (descadastro/bounce/spam) nunca entram."""
    audience = clean_audience(audience)
    now = now or _now()
    cutoff = now - timedelta(days=audience["days"])
    out = []
    for c in contacts:
        if c["hash"] in blocked:
            continue
        if c.get("consent") is not True:
            continue
        if c.get("imported_email_only") and audience["segment"] not in ("planilha", "leads_unificados"):
            continue
        last = _dt(c.get("last_order_at"))
        segment = audience["segment"]
        if (segment == "lista" or segment in SHARED_ORIGINS) and (list_hashes is None or c["hash"] not in list_hashes):
            continue
        if segment == "primeira_compra" and int(c.get("orders") or 0) != 1:
            continue
        if segment == "compraram" and not (last and last >= cutoff):
            continue
        if segment == "sem_compra" and not (last and last < cutoff):
            continue
        if segment == "recompra" and int(c.get("orders") or 0) < 2:
            continue
        out.append(c)
    return out


async def _audience_members(client_id: str, audience: Dict[str, Any], contacts: List[Dict[str, Any]]) -> Optional[set]:
    from .sales_by_origin import _paged

    segment = audience["segment"]
    if segment == "lista":
        from .relationship_lists import member_hashes
        return await member_hashes(client_id, audience["list_id"])
    if segment == "leads_unificados":
        members = set()
        for origin in LEAD_ORIGINS:
            members.update(await _audience_members(client_id, {"segment": origin}, contacts) or set())
        return members
    filters = {"client_id": f"eq.{client_id}"}
    if segment == "planilha":
        rows, _ = await _paged("relationship_contacts", select="email_hash",
                               filters={**filters, "provider": "eq.planilha", "email_hash": "not.is.null"},
                               order="identity_hash.asc", max_rows=120_000)
        return {row["email_hash"] for row in rows if row.get("email_hash")} | {
            contact["hash"] for contact in contacts if contact.get("imported_email")
        }
    if segment == "capture":
        from .crypto import decrypt_secret
        rows, _ = await _paged("lead_capture_events", select="email_ciphertext",
                               filters={**filters, "email_ciphertext": "not.is.null"}, order="id.asc", max_rows=120_000)
        members = set()
        for row in rows:
            try:
                address = valid_email(decrypt_secret(row["email_ciphertext"]))
            except (RuntimeError, ValueError):
                continue
            if address:
                members.add(email_hash(address))
        return members
    if segment == "whatsapp":
        from .whatsapp_insights import phone_key
        rows, _ = await _paged("whatsapp_threads", select="phone_key",
                               filters={**filters, "last_inbound_at": "not.is.null"}, order="id.asc", max_rows=120_000)
        keys = {row["phone_key"] for row in rows if row.get("phone_key")}
        return {contact["hash"] for contact in contacts if phone_key(contact.get("phone")) in keys}
    return None


async def audience_preview(client_id: str, audience: Any) -> Dict[str, Any]:
    provider, contacts = await load_contacts(client_id)
    blocked = await suppressed(client_id)
    cleaned = clean_audience(audience)
    members = await _audience_members(client_id, cleaned, contacts)
    chosen = select_audience(contacts, cleaned, blocked=blocked, list_hashes=members)
    return {"provider": provider or None, "count": len(chosen), "base": len(contacts),
            "with_consent": sum(1 for c in contacts if c.get("consent") is True), "blocked": len(blocked),
            "consent_known": provider != "fbits" or any(c.get("imported_email_only") for c in chosen), "audience": cleaned,
            "source_count": len(members) if cleaned["segment"] in SHARED_ORIGINS and members is not None else None}


# ---------------------------------------------------------------- campanhas

CAMPAIGN_FIELDS = "internal_review,legacy_dispatch,id,name,subject,preheader,design,custom_html,audience,status,scheduled_at,started_at,finished_at,stats,created_at,updated_at"
EDITABLE = ("rascunho", "agendada")


async def list_campaigns(client_id: str) -> List[Dict[str, Any]]:
    return await sb_select(CAMPAIGNS, select="id,name,subject,status,scheduled_at,started_at,finished_at,stats,created_at,updated_at",
                           filters={"client_id": f"eq.{client_id}"}, order="created_at.desc", limit=100)


async def get_campaign(client_id: str, campaign_id: str) -> Dict[str, Any]:
    if not re.fullmatch(r"[0-9a-f-]{36}", _text(campaign_id, 40)):
        raise EmailError("NOT_FOUND", "Campanha não encontrada.", 404)
    rows = await sb_select(CAMPAIGNS, select=CAMPAIGN_FIELDS, filters={"client_id": f"eq.{client_id}", "id": f"eq.{campaign_id}"}, limit=1)
    if not rows:
        raise EmailError("NOT_FOUND", "Campanha não encontrada.", 404)
    return rows[0]


def clean_campaign(body: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if "name" in body:
        out["name"] = _text(body.get("name"), 120) or "Campanha sem nome"
    for field in ("subject", "preheader"):
        if field in body:
            out[field] = _text(body.get(field), 200)
    if "design" in body:
        out["design"] = email_builder.normalize_design(body.get("design"))
    if "custom_html" in body:
        out["custom_html"] = email_builder.sanitize_html(str(body.get("custom_html") or "")) or None
    if "audience" in body:
        out["audience"] = clean_audience(body.get("audience"))
    return out


REVIEW_FIELDS = ("name", "subject", "preheader", "custom_html", "design", "audience")


def review_snapshot(campaign: Dict[str, Any], settings: Dict[str, Any]) -> Dict[str, Any]:
    return {"campaign": {key: campaign.get(key) for key in REVIEW_FIELDS},
            "settings": {key: settings.get(key) for key in (
                *SETTING_FIELDS, "updated_at",
            )}}


def approval_valid(campaign: Dict[str, Any], settings: Dict[str, Any]) -> bool:
    state = campaign.get("internal_review") or {}
    versions = state.get("versions") or []
    return bool(state.get("status") == "approved" and versions
                and versions[-1].get("decision") == "approved"
                and versions[-1]["snapshot"] == review_snapshot(campaign, settings))


async def campaign_transition(client_id: str, campaign: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    rows = await sb_update(CAMPAIGNS, filters={
        "client_id": f"eq.{client_id}", "id": f"eq.{campaign['id']}",
        "updated_at": f"eq.{campaign['updated_at']}", "status": f"eq.{campaign['status']}",
    }, patch={**patch, "updated_at": _now().isoformat()})
    if not rows:
        raise EmailError("STALE_CAMPAIGN", "A campanha mudou. Atualize a página e tente novamente.", 409)
    return rows[0]


def public_campaign(campaign: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in campaign.items() if key not in ("internal_review", "legacy_dispatch")}


async def save_campaign(client_id: str, body: Dict[str, Any], *, user_id: Optional[str], campaign_id: Optional[str] = None) -> Dict[str, Any]:
    patch = clean_campaign(body)
    _check_campaign_media(client_id, patch, {})
    stamp = _now().isoformat()
    if campaign_id:
        current = await get_campaign(client_id, campaign_id)
        if current["status"] not in EDITABLE:
            raise EmailError("LOCKED", "Esta campanha já foi enviada e não pode mais ser editada.", 409)
        if body.get("expected_updated_at") and body["expected_updated_at"] != current["updated_at"]:
            raise EmailError("STALE_CAMPAIGN", "A campanha mudou. Atualize a página antes de salvar.", 409)
        patch = {key: value for key, value in patch.items() if current.get(key) != value}
        if not patch:
            return current
        if current["status"] == "agendada":
            raise EmailError("LOCKED", "Campanhas agendadas têm o conteúdo bloqueado.", 409)
        state = current["internal_review"]
        if state["status"] in ("pending", "approved"):
            patch["internal_review"] = {**state, "status": "draft"}
        return await campaign_transition(client_id, current, patch)
    row = {"client_id": client_id, "name": "Nova campanha", "design": email_builder.default_campaign_design(),
           "audience": clean_audience({}), **patch, "created_by": user_id, "created_at": stamp, "updated_at": stamp}
    created = await sb_insert(CAMPAIGNS, row)
    return await get_campaign(client_id, created["id"])


async def delete_campaign(client_id: str, campaign_id: str) -> None:
    current = await get_campaign(client_id, campaign_id)
    if current["status"] != "rascunho" or current["internal_review"]["versions"]:
        raise EmailError("LOCKED", "Só rascunhos sem histórico de aprovação podem ser apagados.", 409)
    deleted = await sb_delete(CAMPAIGNS, filters={"client_id": f"eq.{client_id}", "id": f"eq.{campaign_id}",
                                                 "updated_at": f"eq.{current['updated_at']}"}, returning="representation")
    if not deleted:
        raise EmailError("STALE_CAMPAIGN", "A campanha mudou antes da exclusão.", 409)


def _variables(contact: Dict[str, Any], settings: Dict[str, Any], client_id: str) -> Dict[str, str]:
    first = _text(contact.get("first_name"), 80) or "Olá"
    return {"nome": _text(contact.get("name"), 160) or first, "primeiro_nome": first,
            "marca": _text(settings.get("from_name"), 80), "link_loja": _text(settings.get("store_url"), 300),
            "descadastro": unsubscribe_url(client_id, contact["hash"]) if contact.get("hash") else ""}


def render_campaign(campaign: Dict[str, Any], settings: Dict[str, Any], contact: Dict[str, Any], client_id: str) -> Tuple[str, str, str]:
    variables = _variables(contact, settings, client_id)
    html, text = email_builder.render(campaign.get("design"), settings, variables, preheader=campaign.get("preheader") or "",
                                      custom_html=campaign.get("custom_html"))
    subject = email_builder.fill(_text(campaign.get("subject"), 200), variables) or _text(campaign.get("name"), 120)
    _require_owned_links(client_id, (html,))
    return subject, html, text


SAMPLE = {"email": "cliente@exemplo.com", "hash": "0" * 32, "first_name": "Ana", "name": "Ana Ribeiro"}


async def preview(client_id: str, campaign: Dict[str, Any]) -> Dict[str, Any]:
    settings = await get_settings(client_id)
    clean = clean_campaign(campaign) | {"preheader": campaign.get("preheader")}
    subject, html, _ = render_campaign(clean, settings, SAMPLE, client_id)
    report = email_builder.html_report(campaign.get("custom_html") or "") if campaign.get("custom_html") else None
    return {"subject": subject, "html": html, "report": report}


def _message(settings: Dict[str, Any], to: str, subject: str, html: str, text: str, unsub: str, tags: List[Dict[str, str]]) -> Dict[str, Any]:
    msg: Dict[str, Any] = {"from": sender(settings), "to": [to], "subject": subject[:200] or "(sem assunto)", "html": html, "text": text,
                           "tags": tags}
    if settings.get("reply_to"):
        msg["reply_to"] = settings["reply_to"]
    if unsub:
        msg["headers"] = {"List-Unsubscribe": f"<{unsub}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    return msg


async def send_test(client_id: str, campaign: Dict[str, Any], to: str) -> Dict[str, Any]:
    email = valid_email(to)
    if not email:
        raise EmailError("INVALID_EMAIL", "Informe um e-mail válido para o teste.")
    settings = await get_settings(client_id)
    contact = {**SAMPLE, "email": email, "hash": email_hash(email)}
    subject, html, text = render_campaign(clean_campaign(campaign) | {"preheader": campaign.get("preheader")}, settings, contact, client_id)
    msg = _message(settings, email, f"[TESTE] {subject}", html, text, "", [{"name": "kind", "value": "teste"}])
    ids = await email_resend.send_batch([msg])
    await _insert_ignore([{"client_id": client_id, "kind": "teste", "email_hash": contact["hash"],
                           "idem_key": f"teste/{_now().timestamp()}/{contact['hash']}", "resend_id": ids[0],
                           "status": "enviado" if ids[0] else "simulado"}])
    return {"status": "enviado" if ids[0] else "simulado"}


async def campaign_preflight(client_id: str, campaign_id: str) -> Dict[str, Any]:
    """Pré-envio sem efeitos: público real após consentimento/supressão, remetente e avisos."""
    campaign = await get_campaign(client_id, campaign_id)
    if campaign["status"] not in EDITABLE:
        raise EmailError("LOCKED", "Esta campanha não pode mais ser agendada.", 409)
    audience = await audience_preview(client_id, campaign.get("audience") or {})
    settings = await get_settings(client_id)
    blockers: List[str] = []
    warnings: List[str] = []
    try:
        _check_campaign_media(client_id, campaign, settings)
    except EmailError as exc:
        blockers.append(exc.message)
    if not approval_valid(campaign, settings):
        blockers.append("A versão atual precisa de Aprovação Interna.")
    if not _text(campaign.get("subject")):
        blockers.append("Escreva o assunto da campanha.")
    try:
        sender(settings)
    except EmailError as exc:
        blockers.append(exc.message)
    if not audience["count"]:
        blockers.append("Nenhum destinatário elegível após filtros e descadastros.")
    # O filtro é sempre opt-in, inclusive nas listas personalizadas.
    if not audience["consent_known"]:
        warnings.append("A loja não informa consentimento; nenhum contato não verificado será incluído.")
    return {"ready": not blockers, "blockers": blockers, "warnings": warnings, "audience": audience,
            "updated_at": campaign["updated_at"], "subject": _text(campaign.get("subject"), 200), "name": _text(campaign.get("name"), 120)}


async def schedule(client_id: str, campaign_id: str, when: Optional[str], expected: Optional[str] = None) -> Dict[str, Any]:
    campaign = await get_campaign(client_id, campaign_id)
    if campaign["status"] not in EDITABLE:
        raise EmailError("LOCKED", "Esta campanha já foi enviada.", 409)
    if not _text(campaign.get("subject")):
        raise EmailError("NO_SUBJECT", "Escreva o assunto antes de enviar.")
    if expected and expected != campaign["updated_at"]:
        raise EmailError("STALE_CAMPAIGN", "A campanha mudou após a conferência de envio.", 409)
    settings = await get_settings(client_id)
    if not approval_valid(campaign, settings):
        raise EmailError("APPROVAL_REQUIRED", "A versão atual precisa de Aprovação Interna.", 409)
    _check_campaign_media(client_id, campaign, settings)
    sender(settings)
    # Não agenda uma campanha vazia; a lista é reavaliada no job de envio.
    size = (await audience_preview(client_id, campaign.get("audience") or {}))["count"]
    if size == 0:
        raise EmailError("EMPTY_AUDIENCE", "Nenhum destinatário elegível. Confira a lista e o consentimento.", 422)
    from . import saas
    if await saas.remaining(client_id, "email_sends_month") is not None:
        try:
            await saas.require(client_id, "email_sends_month", size)
        except saas.QuotaError as exc:
            raise EmailError(exc.code, exc.message, 402) from None
    at = _dt(when) if when else _now()
    if not at:
        raise EmailError("INVALID_DATE", "Data de envio inválida.")
    return await campaign_transition(client_id, campaign, {
        "status": "agendada", "scheduled_at": at.isoformat(), "legacy_dispatch": False,
    })


async def cancel(client_id: str, campaign_id: str) -> Dict[str, Any]:
    campaign = await get_campaign(client_id, campaign_id)
    if campaign["status"] not in ("agendada", "enviando"):
        raise EmailError("LOCKED", "Só dá para cancelar campanha agendada ou em envio.", 409)
    updated = await campaign_transition(client_id, campaign, {
        "status": "rascunho" if campaign["status"] == "agendada" and not campaign.get("legacy_dispatch")
                  else "cancelada" if campaign["status"] == "agendada" else "enviada",
        "scheduled_at": None, "legacy_dispatch": False, "finished_at": _now().isoformat(),
    })
    if campaign["status"] == "enviando":
        await sb_delete(SENDS, filters={"campaign_id": f"eq.{campaign_id}", "status": "eq.na_fila"}, returning="minimal")
    return updated


async def _insert_ignore(rows: List[Dict[str, Any]]) -> None:
    for offset in range(0, len(rows), 500):
        await _request("POST", f"/{SENDS}", params={"on_conflict": "client_id,idem_key"}, json=rows[offset:offset + 500],
                       headers={"Prefer": "resolution=ignore-duplicates,return=minimal"})


async def campaign_stats(client_id: str, campaign_id: str) -> Dict[str, Any]:
    from .sales_by_origin import _paged
    rows, _ = await _paged(SENDS, select="id,status,opened_at,clicked_at",
                           filters={"client_id": f"eq.{client_id}", "campaign_id": f"eq.{campaign_id}"}, order="id.asc")
    return summarize_sends(rows)


def summarize_sends(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    sent = sum(counts.get(k, 0) for k in ("enviado", "entregue", "bounce", "spam", "simulado"))
    delivered = counts.get("entregue", 0)
    opened = sum(1 for r in rows if r.get("opened_at"))
    clicked = sum(1 for r in rows if r.get("clicked_at"))
    base = delivered or sent
    return {"total": len(rows), "queued": counts.get("na_fila", 0), "sent": sent, "delivered": delivered,
            "bounced": counts.get("bounce", 0), "spam": counts.get("spam", 0), "failed": counts.get("falhou", 0),
            "simulated": counts.get("simulado", 0), "opened": opened, "clicked": clicked,
            "open_rate": round(opened / base * 100, 1) if base else None, "click_rate": round(clicked / base * 100, 1) if base else None}


async def invalidate_dispatch(client_id: str, campaign: Dict[str, Any]) -> None:
    state = campaign["internal_review"]
    started = campaign["status"] == "enviando"
    await campaign_transition(client_id, campaign, {
        "status": "falhou" if started else "rascunho",
        "scheduled_at": None, "finished_at": _now().isoformat() if started else None,
        "internal_review": {**state, "status": "draft"},
    })
    if started:
        await sb_update(SENDS, filters={"client_id": f"eq.{client_id}", "campaign_id": f"eq.{campaign['id']}",
                                        "status": "eq.na_fila"},
                        patch={"status": "bloqueado", "error": "Revisão interna desatualizada",
                               "updated_at": _now().isoformat()}, returning="minimal")


async def _process_campaign(campaign: Dict[str, Any], client_id: str) -> Dict[str, Any]:
    cid, campaign_id = client_id, campaign["id"]
    settings = await get_settings(cid)
    _check_campaign_media(cid, campaign, settings)
    if not campaign.get("legacy_dispatch") and not approval_valid(campaign, settings):
        await invalidate_dispatch(cid, campaign)
        return {"sent": 0}
    _, contacts = await load_contacts(cid)
    by_hash = {c["hash"]: c for c in contacts}
    if campaign["status"] == "agendada":
        audience = clean_audience(campaign.get("audience") or {})
        members = await _audience_members(cid, audience, contacts)
        chosen = select_audience(contacts, audience, blocked=await suppressed(cid), list_hashes=members)
        claimed = await sb_rpc("claim_email_campaign", {
            "p_client_id": cid, "p_campaign_id": campaign_id, "p_expected": campaign["updated_at"],
            "p_started": _now().isoformat(), "p_hashes": [c["hash"] for c in chosen],
        })
        if not claimed:
            return {"sent": 0}
        campaign = claimed[0]
    pending = await sb_select(SENDS, select="id,client_id,kind,campaign_id,email_hash,idem_key",
                              filters={"campaign_id": f"eq.{campaign_id}", "status": "eq.na_fila"}, order="id.asc", limit=SEND_PER_RUN)
    blocked = await suppressed(cid)
    from . import saas
    left = await saas.remaining(cid, "email_sends_month")
    if left is not None:
        pending = pending[:left]  # o resto fica na fila até o plano permitir (mês novo ou plano maior)
    sent = 0
    for offset in range(0, len(pending), email_resend.BATCH_MAX):
        latest = await get_campaign(cid, campaign_id)
        if latest["status"] != "enviando" or latest["updated_at"] != campaign["updated_at"]:
            return {"sent": sent}
        if not latest.get("legacy_dispatch") and not approval_valid(latest, await get_settings(cid)):
            await invalidate_dispatch(cid, latest)
            return {"sent": sent}
        chunk = pending[offset:offset + email_resend.BATCH_MAX]
        messages, rows, skipped = [], [], []
        for row in chunk:
            contact = by_hash.get(row["email_hash"])
            if not contact or contact.get("consent") is not True or row["email_hash"] in blocked:
                skipped.append({**row, "status": "bloqueado", "error": "sem opt-in válido, fora da base ou descadastrado", "updated_at": _now().isoformat()})
                continue
            subject, html, text = render_campaign(campaign, settings, contact, cid)
            unsub = unsubscribe_url(cid, contact["hash"])
            messages.append(_message(settings, contact["email"], subject, html, text, unsub,
                                     [{"name": "kind", "value": "campanha"}, {"name": "campaign", "value": campaign_id}]))
            rows.append(row)
        try:
            ids = await email_resend.send_batch(messages, idem=f"campanha/{campaign_id}/{rows[0]['id']}" if rows else None)
        except email_resend.ResendError as exc:
            if exc.retryable:
                print(f"[email_marketing] batch_retry campaign={campaign_id} code={exc.code}")
                break
            ids = None
            for row in rows:
                skipped.append({**row, "status": "falhou", "error": exc.code, "updated_at": _now().isoformat()})
            rows = []
        stamp = _now().isoformat()
        done = [{**row, "status": "enviado" if rid else "simulado", "resend_id": rid, "updated_at": stamp}
                for row, rid in zip(rows, ids or [])]
        if done or skipped:
            await sb_upsert(SENDS, done + skipped, on_conflict="id")
        sent += len(done)
    still_queued = await sb_select(SENDS, select="id", filters={"campaign_id": f"eq.{campaign_id}", "status": "eq.na_fila"}, limit=1)
    if not still_queued:
        stats = await campaign_stats(cid, campaign_id)
        await campaign_transition(cid, campaign, {"status": "enviada", "finished_at": _now().isoformat(), "stats": stats})
    return {"sent": sent}


async def process_due() -> Dict[str, Any]:
    """Cron: campanhas agendadas que venceram e campanhas em envio. Uma falha não para as outras."""
    rows = await sb_select(CAMPAIGNS, select=CAMPAIGN_FIELDS + ",client_id",
                           filters={"status": "in.(agendada,enviando)", "scheduled_at": f"lte.{_now().isoformat()}"},
                           order="scheduled_at.asc", limit=20)
    total = {"campaigns": 0, "sent": 0, "errors": 0}
    for campaign in rows:
        try:
            result = await _process_campaign(campaign, campaign["client_id"])
            total["campaigns"] += 1
            total["sent"] += result["sent"]
        except Exception as exc:  # noqa: BLE001
            total["errors"] += 1
            print(f"[email_marketing] campaign_failed id={campaign['id']} {type(exc).__name__}")
    return total


# ---------------------------------------------------------------- webhook do Resend

EVENT_STATUS = {"email.delivered": "entregue", "email.bounced": "bounce", "email.complained": "spam"}


async def handle_event(event: Dict[str, Any]) -> Dict[str, Any]:
    kind = _text(event.get("type"), 40)
    data = event.get("data") if isinstance(event.get("data"), dict) else {}
    resend_id = _text(data.get("email_id"), 80)
    if not resend_id:
        return {"ignored": True}
    rows = await sb_select(SENDS, select="id,client_id,email_hash,status,opened_at,clicked_at", filters={"resend_id": f"eq.{resend_id}"}, limit=1)
    if not rows:
        return {"ignored": True}
    row = rows[0]
    stamp = _text(event.get("created_at"), 40) or _now().isoformat()
    patch: Dict[str, Any] = {"updated_at": _now().isoformat()}
    if kind in EVENT_STATUS and not (kind == "email.delivered" and row["status"] in ("bounce", "spam")):
        patch["status"] = EVENT_STATUS[kind]
    if kind == "email.opened" and not row.get("opened_at"):
        patch["opened_at"] = stamp
    if kind == "email.clicked":
        patch.setdefault("opened_at", row.get("opened_at") or stamp)
        if not row.get("clicked_at"):
            patch["clicked_at"] = stamp
    await sb_update(SENDS, filters={"id": f"eq.{row['id']}"}, patch=patch, returning="minimal")
    if kind in ("email.bounced", "email.complained"):
        bounce = (data.get("bounce") or {}) if isinstance(data.get("bounce"), dict) else {}
        if kind == "email.complained" or _text(bounce.get("type"), 20).lower() != "transient":
            await suppress(row["client_id"], row["email_hash"], "spam" if kind == "email.complained" else "bounce")
    return {"updated": True, "status": patch.get("status")}
