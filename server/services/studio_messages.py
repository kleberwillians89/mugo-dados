"""Mensagens de conteúdo e tráfego pelo WhatsApp oficial da Mugô (MugôZap, no CRM).

O envio NÃO é duplicado aqui: o Dados chama o ``mugozap-api`` do CRM pelo
caminho interno já existente (``X-Task-Command-Worker-Key`` + membro da equipe),
e o CRM valida template aprovado, destinatário cadastrado, idempotência e
grava o histórico canônico. O número da Mugô é só API (sem app de WhatsApp): sem essa
configuração o envio é recusado com a lista do que falta. O link wa.me só existe se
MUGOZAP_ALLOW_WA_LINK=true (envio manual por outro número).

Todo conteúdo nasce dos dados: números vêm do read model (nunca da IA) e a IA
só escreve a frase curta de destaque/atenção a partir desses números. A equipe
vê a prévia e pode editar a frase antes de enviar.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from .ig_supabase import sb_delete, sb_insert, sb_select, sb_update
from .studio_calendar import ITEMS_TABLE, StudioError

SAO_PAULO = ZoneInfo("America/Sao_Paulo")
CONTACTS = "studio_client_contacts"
MESSAGES = "studio_messages"
RECEIVES = ("conteudo", "trafego", "resultados")
MONTHS = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
          "outubro", "novembro", "dezembro")

# Os mesmos textos estão em docs/WHATSAPP_TEMPLATES.md, prontos para cadastrar na Meta.
# Corpo: variáveis NOMEADAS ({{nome}}, {{marca}}...), o formato que a Meta exige hoje. Botão URL: sufixo dinâmico {{1}}.
TEMPLATES: Dict[str, Dict[str, Any]] = {
    "mugo_conteudo_aprovacao": {
        "kind": "aprovacao", "header": None,
        "params": ["nome", "quantidade", "mes", "marca", "validade"],
        "body": "Olá, {{nome}}! A equipe Mugô preparou {{quantidade}} conteúdo(s) de {{mes}} para a {{marca}}. "
                "Toque no botão abaixo para ver as artes e aprovar ou pedir ajuste em cada um. O link vale até {{validade}} e não precisa de login.",
        "button": {"text": "Ver e aprovar", "path": "/aprovar/"},
    },
    "mugo_conteudo_aprovacao_arte": {
        "kind": "aprovacao", "header": "image",
        "params": ["nome", "quantidade", "mes", "marca", "validade"],
        "body": "Olá, {{nome}}! A equipe Mugô preparou {{quantidade}} conteúdo(s) de {{mes}} para a {{marca}}. "
                "Esta é uma das artes. Toque no botão abaixo para ver todas e aprovar ou pedir ajuste. O link vale até {{validade}} e não precisa de login.",
        "button": {"text": "Ver e aprovar", "path": "/aprovar/"},
    },
    "mugo_lembrete_aprovacao": {
        "kind": "lembrete", "header": None,
        "params": ["nome", "pendentes", "marca", "validade"],
        "body": "Olá, {{nome}}! Ainda faltam {{pendentes}} conteúdo(s) da {{marca}} esperando sua aprovação. "
                "Para manter o calendário em dia, responda até {{validade}} pelo botão abaixo.",
        "button": {"text": "Ver e aprovar", "path": "/aprovar/"},
    },
    "mugo_agenda_semana": {
        "kind": "agenda", "header": None,
        "params": ["nome", "marca", "semana", "quantidade", "destaque"],
        "body": "Olá, {{nome}}! Agenda de conteúdo da {{marca}} para a semana de {{semana}}: {{quantidade}} publicação(ões) aprovada(s). "
                "Destaque: {{destaque}}. Qualquer ajuste, é só responder esta mensagem.",
        "button": None,
    },
    "mugo_relatorio_trafego": {
        "kind": "trafego", "header": None,
        "params": ["nome", "marca", "periodo", "investimento", "receita", "roas", "destaque"],
        "body": "Olá, {{nome}}! Resumo do tráfego pago da {{marca}} em {{periodo}}: investimento de {{investimento}}, faturamento da loja de {{receita}} "
                "no mesmo período e retorno de {{roas}} para cada R$ 1 investido. Destaque: {{destaque}}. Os detalhes estão no Mugoverso.",
        "button": None,
    },
    "mugo_resumo_semanal": {
        "kind": "semanal", "header": None,
        "params": ["nome", "marca", "periodo", "investimento", "receita", "roas", "destaque", "proximo"],
        "body": "Olá, {{nome}}! Resumo da semana da {{marca}} ({{periodo}}): investimento de {{investimento}} em mídia, faturamento da loja de {{receita}} "
                "e retorno de {{roas}} para cada R$ 1 investido. O que aprendemos: {{destaque}}. Próximo passo: {{proximo}}. "
                "Qualquer dúvida, é só responder esta mensagem.",
        "button": None,
    },
    # Convite com botões de resposta rápida (cadastrados no próprio template na Meta, sem variável):
    # "Sim, quero ver" -> o Dados manda o relatório de tráfego dos últimos 7 dias em texto livre
    # (a resposta do cliente abre a janela de 24h); "Agora não" -> só um "combinado".
    "mugo_convite_resumo": {
        "kind": "convite", "header": None,
        "params": ["nome", "marca", "periodo"],
        "body": "Olá, {{nome}}! O resumo da {{marca}} de {{periodo}} está pronto, com investimento em mídia, vendas da loja e o destaque "
                "da semana. Quer receber aqui no WhatsApp?",
        "button": None,
        "quick_replies": ["Sim, quero ver", "Agora não"],
    },
    "mugo_resultados_mes": {
        "kind": "resultados", "header": None,
        "params": ["nome", "mes", "marca", "faturamento", "variacao", "pedidos", "investimento", "atencao"],
        "body": "Olá, {{nome}}! Fechamos {{mes}} da {{marca}}: faturamento de {{faturamento}} ({{variacao}} em relação ao mês anterior), "
                "{{pedidos}} pedidos e {{investimento}} investidos em mídia. Ponto de atenção: {{atencao}}. Vamos conversar sobre os próximos passos?",
        "button": None,
    },
}
KIND_RECEIVES = {"aprovacao": "conteudo", "lembrete": "conteudo", "agenda": "conteudo",
                 "trafego": "trafego", "resultados": "resultados", "semanal": "trafego", "convite": "trafego"}
EDITABLE_PARAMS = {"destaque", "atencao", "proximo"}


# --------------------------------------------------------------------------
# Formatação
# --------------------------------------------------------------------------

def param(value: Any, limit: int = 160) -> str:
    """A Meta recusa variável vazia, com quebra de linha, tab ou 4+ espaços seguidos."""
    text = re.sub(r"\s+", " ", str(value if value is not None else "")).strip()[:limit]
    return text or "—"


def brl(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    text = f"{number:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {text}"


def pct(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    sign = "+" if number > 0 else ""
    return f"{sign}{number:.1f}%".replace(".", ",")


def ratio(value: Any) -> str:
    try:
        return f"{float(value):.2f}".replace(".", ",")
    except (TypeError, ValueError):
        return "—"


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return f"{digits[:4]}…{digits[-4:]}" if len(digits) >= 8 else "***"


def render(template_name: str, params: Dict[str, str]) -> str:
    template = TEMPLATES[template_name]
    text = template["body"]
    for key in template["params"]:
        text = text.replace("{{%s}}" % key, params.get(key) or "—")
    return text


def first_name(name: Optional[str]) -> str:
    return (name or "").strip().split(" ")[0] or "tudo bem"


def br_date(value: Any) -> str:
    try:
        d = value if isinstance(value, date) else datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(SAO_PAULO).date()
    except ValueError:
        return "—"
    return d.strftime("%d/%m")


# --------------------------------------------------------------------------
# Contatos
# --------------------------------------------------------------------------

def normalize_phone(raw: Optional[str]) -> str:
    from .studio_approvals import normalize_phone as base
    phone = base(raw)
    if not phone:
        raise StudioError("PHONE_INVALID")
    return phone


async def list_contacts(client_id: str) -> List[Dict[str, Any]]:
    rows = await sb_select(CONTACTS, select="id,name,phone,role,receives,is_primary,active,updated_at",
                           filters={"client_id": f"eq.{client_id}", "active": "eq.true"}, order="is_primary.desc,name.asc", limit=100)
    return rows


async def save_contact(client_id: str, data: Dict[str, Any], *, user_id: str, contact_id: Optional[str] = None) -> Dict[str, Any]:
    row = {
        "name": param(data.get("name"), 120), "phone": normalize_phone(data.get("phone")),
        "role": (str(data.get("role") or "").strip()[:80] or None),
        "receives": [r for r in RECEIVES if r in (data.get("receives") or ["conteudo"])] or ["conteudo"],
        "is_primary": bool(data.get("is_primary")),
    }
    if row["name"] == "—":
        raise StudioError("NAME_INVALID")
    if row["is_primary"]:
        await sb_update(CONTACTS, filters={"client_id": f"eq.{client_id}", "is_primary": "eq.true"}, patch={"is_primary": False})
    if contact_id:
        rows = await sb_update(CONTACTS, filters={"client_id": f"eq.{client_id}", "id": f"eq.{contact_id}"}, patch=row)
        if not rows:
            raise StudioError("CONTACT_NOT_FOUND")
        return rows[0]
    created = await sb_insert(CONTACTS, {**row, "client_id": client_id, "created_by": user_id})
    if not created:
        raise StudioError("CREATE_FAILED")
    return created


async def delete_contact(client_id: str, contact_id: str) -> None:
    rows = await sb_delete(CONTACTS, filters={"client_id": f"eq.{client_id}", "id": f"eq.{contact_id}"})
    if not rows:
        raise StudioError("CONTACT_NOT_FOUND")


async def _contact(client_id: str, contact_id: Optional[str], kind: str) -> Dict[str, Any]:
    contacts = await list_contacts(client_id)
    if contact_id:
        found = next((c for c in contacts if str(c["id"]) == str(contact_id)), None)
    else:
        wants = KIND_RECEIVES[kind]
        found = next((c for c in contacts if c.get("is_primary") and wants in (c.get("receives") or [])), None) \
            or next((c for c in contacts if wants in (c.get("receives") or [])), None)
    if not found:
        raise StudioError("CONTACT_REQUIRED")
    return found


MESSAGE_FIELDS = "id,contact_name,phone_masked,kind,template_name,channel,status,error_code,preview,created_at,provider_message_id,request_id"


async def list_messages(client_id: str, *, request_id: Optional[str] = None) -> List[Dict[str, Any]]:
    filters = {"client_id": f"eq.{client_id}", **({"request_id": f"eq.{request_id}"} if request_id else {})}
    try:
        return await sb_select(MESSAGES, select=f"{MESSAGE_FIELDS},delivery_status,delivery_updated_at,delivery_error",
                               filters=filters, order="created_at.desc", limit=100)
    except Exception:  # noqa: BLE001 — antes da migração 000070 não há status de entrega
        return await sb_select(MESSAGES, select=MESSAGE_FIELDS, filters=filters, order="created_at.desc", limit=100)


async def send_approval_to_team(client_id: str, request_id: str, *, user_id: str) -> List[Dict[str, Any]]:
    """Mesma mensagem e mesmo link de aprovação para a equipe Mugô: cliente e time veem a mesma página."""
    try:
        team = await sb_select("automation_team_members", select="name,phone", limit=20,
                               filters={"active": "eq.true", "receives_internal": "eq.true", "phone": "not.is.null"})
    except Exception:  # noqa: BLE001 — sem a Central de Automações migrada não há equipe cadastrada
        return []
    brand = await _client_name(client_id)
    out: List[Dict[str, Any]] = []
    for member in team:
        contact = {"id": None, "name": member["name"], "phone": normalize_phone(member["phone"])}
        if not contact["phone"]:
            continue
        try:
            params, extra = await _approval_params(client_id, "aprovacao", request_id, contact, brand)
            template = params.pop("_template")
            result = await deliver(client_id, contact=contact, template_name=template, params=params,
                                   button_suffix=extra.get("button_suffix"), header_image=None, request_id=request_id,
                                   user_id=user_id, key=idempotency(client_id, "aprovacao_equipe", request_id, contact["phone"]))
            out.append({"name": member["name"], "status": result.get("status"), "provider_message_id": result.get("provider_message_id")})
        except StudioError as exc:
            out.append({"name": member["name"], "status": "falhou", "error": exc.code})
    return out


# --------------------------------------------------------------------------
# MugôZap (CRM)
# --------------------------------------------------------------------------

MUGOZAP_ENV = ("MUGOZAP_FUNCTION_URL", "MUGOZAP_ANON_KEY", "MUGOZAP_WORKER_KEY", "MUGOZAP_TEAM_MEMBER_ID")


def mugozap_missing() -> List[str]:
    """Nomes (nunca valores) das variáveis que faltam para enviar pelo número oficial."""
    missing = [name for name in MUGOZAP_ENV if not (os.getenv(name) or "").strip()]
    url = (os.getenv("MUGOZAP_FUNCTION_URL") or "").strip()
    if url and not url.startswith("https://") and "MUGOZAP_FUNCTION_URL" not in missing:
        missing.append("MUGOZAP_FUNCTION_URL")
    return missing


def wa_link_allowed() -> bool:
    return (os.getenv("MUGOZAP_ALLOW_WA_LINK") or "").strip().lower() == "true"


def whatsapp_channel() -> str:
    return "mugozap" if mugozap_config() else ("wa_link" if wa_link_allowed() else "nao_configurado")


def mugozap_config() -> Optional[Dict[str, str]]:
    cfg = {k: (os.getenv(env) or "").strip() for k, env in (
        ("url", "MUGOZAP_FUNCTION_URL"), ("anon", "MUGOZAP_ANON_KEY"),
        ("worker_key", "MUGOZAP_WORKER_KEY"), ("team_member_id", "MUGOZAP_TEAM_MEMBER_ID"))}
    if not all(cfg.values()) or not cfg["url"].startswith("https://"):
        return None
    return cfg


def components_for(template_name: str, params: Dict[str, str], *, button_suffix: Optional[str],
                   header_image: Optional[str]) -> List[Dict[str, Any]]:
    template = TEMPLATES[template_name]
    components: List[Dict[str, Any]] = []
    if template["header"] == "image":
        if not header_image or not header_image.startswith("https://"):
            raise StudioError("HEADER_IMAGE_REQUIRED")
        components.append({"type": "header", "parameters": [{"type": "image", "image": {"link": header_image}}]})
    # Template com variáveis nomeadas: cada parâmetro leva o nome ("parameter_name") exigido pela Meta.
    components.append({"type": "body", "parameters": [{"type": "text", "parameter_name": k, "text": params[k]} for k in template["params"]]})
    if template["button"]:
        if not button_suffix:
            raise StudioError("BUTTON_PARAM_REQUIRED")
        components.append({"type": "button", "sub_type": "url", "index": "0",
                           "parameters": [{"type": "text", "text": button_suffix}]})
    return components


MUGOZAP_ERRORS = {
    "TEMPLATE_NOT_APPROVED": "TEMPLATE_NOT_APPROVED",
    "TEMPLATE_RECIPIENT_NOT_REGISTERED": "RECIPIENT_NOT_IN_CRM",
    "PHONE_MISMATCH": "RECIPIENT_NOT_IN_CRM",
    "INVALID_PHONE": "PHONE_INVALID",
    "SEND_OUTCOME_UNKNOWN": "SEND_OUTCOME_UNKNOWN",
}


async def mugozap_send(cfg: Dict[str, str], *, phone: str, template_name: str, components: List[Dict[str, Any]],
                       idempotency_key: str) -> Dict[str, Any]:
    body = {"operation": "send_template_message", "payload": {
        "recipient": phone, "template_name": template_name, "language": "pt_BR", "components": components,
        "idempotency_key": idempotency_key, "contract_mode": "media" if components[0]["type"] == "header" else "body_multiple",
        "team_member_id": cfg["team_member_id"],
    }}
    headers = {"Authorization": f"Bearer {cfg['anon']}", "apikey": cfg["anon"], "Content-Type": "application/json",
               "X-Task-Command-Worker-Key": cfg["worker_key"]}
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            response = await client.post(cfg["url"], headers=headers, json=body)
        data = response.json() if response.content else {}
    except (httpx.HTTPError, ValueError):
        return {"ok": False, "code": "MUGOZAP_UNAVAILABLE"}
    if response.status_code < 400 and data.get("ok"):
        inner = data.get("data") or {}
        return {"ok": True, "provider_message_id": str(inner.get("provider_message_id") or inner.get("message_id") or "")[:200] or None}
    code = str(data.get("code") or f"HTTP_{response.status_code}")[:80]
    return {"ok": False, "code": MUGOZAP_ERRORS.get(code, code)}


def idempotency(*parts: Any) -> str:
    raw = "|".join(str(p) for p in parts)
    return "dados-" + hashlib.sha256(raw.encode()).hexdigest()[:40]


async def deliver(client_id: str, *, contact: Dict[str, Any], template_name: str, params: Dict[str, str],
                  button_suffix: Optional[str], header_image: Optional[str], request_id: Optional[str],
                  user_id: str, key: str, automatic: bool = False) -> Dict[str, Any]:
    """Envia pelo MugôZap (ou gera wa.me) e registra no histórico."""
    template = TEMPLATES[template_name]
    params = {k: param(params.get(k), 300 if k in EDITABLE_PARAMS else 160) for k in template["params"]}
    text = render(template_name, params)
    base = {"client_id": client_id, "contact_id": contact.get("id"), "contact_name": param(contact.get("name"), 120),
            "phone_masked": mask_phone(contact["phone"]), "kind": template["kind"], "template_name": template_name,
            "request_id": request_id, "idempotency_key": key, "sent_by": user_id,
            "preview": {"text": text, "params": params, "has_image": bool(header_image)}}
    cfg = mugozap_config()
    if not cfg and automatic:
        # Job sem WhatsApp ligado: registra uma vez por semana e não envia nada. Sai sozinho quando o MugôZap for configurado.
        prior = await sb_select(MESSAGES, select="status", filters={"client_id": f"eq.{client_id}", "idempotency_key": f"eq.{key}"}, limit=1)
        if not prior:
            await _log({**base, "channel": "mugozap", "status": "aguardando", "error_code": "MUGOZAP_NOT_CONFIGURED"})
        return {"status": "aguardando", "channel": "mugozap", "text": text}
    if not cfg and not wa_link_allowed():
        # Número da Mugô é só API: abrir wa.me não envia nada. Melhor recusar e dizer o que falta.
        raise StudioError("MUGOZAP_NOT_CONFIGURED")
    if not cfg:
        link_text = text + (f"\n{button_link(button_suffix)}" if template["button"] and button_suffix else "")
        url = f"https://wa.me/{contact['phone']}?text={quote(link_text)}"
        await _log({**base, "channel": "wa_link", "status": "link_gerado", "idempotency_key": key + "-l" + _stamp()})
        return {"status": "link_gerado", "channel": "wa_link", "whatsapp_url": url, "text": text}
    prior = await sb_select(MESSAGES, select="status,provider_message_id", filters={"client_id": f"eq.{client_id}", "idempotency_key": f"eq.{key}"}, limit=1)
    if prior and prior[0].get("status") == "enviado":
        return {"status": "enviado", "channel": "mugozap", "already_sent": True, "text": text}
    result = await mugozap_send(cfg, phone=contact["phone"], template_name=template_name, idempotency_key=key,
                                components=components_for(template_name, params, button_suffix=button_suffix, header_image=header_image))
    status = "enviado" if result["ok"] else "falhou"
    row = {**base, "channel": "mugozap", "status": status, "error_code": None if result["ok"] else result["code"],
           "provider_message_id": result.get("provider_message_id")}
    if prior:  # falha anterior com a mesma chave: o CRM permite nova tentativa
        await sb_update(MESSAGES, filters={"client_id": f"eq.{client_id}", "idempotency_key": f"eq.{key}"}, patch=row)
    else:
        await _log(row)
    if not result["ok"]:
        raise StudioError(result["code"] if result["code"] in SEND_ERRORS else "SEND_FAILED")
    return {"status": "enviado", "channel": "mugozap", "text": text, "provider_message_id": result.get("provider_message_id")}


SEND_ERRORS = {"TEMPLATE_NOT_APPROVED", "RECIPIENT_NOT_IN_CRM", "PHONE_INVALID", "SEND_OUTCOME_UNKNOWN", "MUGOZAP_UNAVAILABLE"}


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")


async def _log(row: Dict[str, Any]) -> None:
    try:
        await sb_insert(MESSAGES, row)
    except Exception as exc:  # histórico não pode esconder o resultado do envio
        print(f"[studio][messages] log_falhou erro={exc.__class__.__name__}")


def button_link(suffix: Optional[str]) -> str:
    from .studio_approvals import frontend_base_url
    return f"{frontend_base_url()}/aprovar/{suffix}" if suffix else ""


async def _client_name(client_id: str) -> str:
    from .studio_approvals import _client_name as name
    return await name(client_id)


# --------------------------------------------------------------------------
# Mensagens montadas a partir dos dados
# --------------------------------------------------------------------------

async def build_message(client_id: str, kind: str, *, contact_id: Optional[str] = None,
                        request_id: Optional[str] = None, overrides: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Prévia: template, variáveis e texto final. Nada é enviado."""
    if kind not in KIND_RECEIVES:
        raise StudioError("KIND_INVALID")
    contact = await _contact(client_id, contact_id, kind)
    brand = await _client_name(client_id)
    extra: Dict[str, Any] = {"button_suffix": None, "header_image": None, "request_id": None, "key_parts": []}
    if kind in ("aprovacao", "lembrete"):
        params, extra = await _approval_params(client_id, kind, request_id, contact, brand)
    elif kind == "agenda":
        params = await _agenda_params(client_id, contact, brand)
    elif kind == "trafego":
        params = await _traffic_params(client_id, contact, brand, preset=(overrides or {}).get("destaque"))
    elif kind == "semanal":
        params, extra = await _weekly_params(client_id, contact, brand, overrides or {})
    elif kind == "convite":
        params = _invite_params(contact, brand)
    else:
        params = await _results_params(client_id, contact, brand, preset=(overrides or {}).get("atencao"))
    for key, value in (overrides or {}).items():
        if key in EDITABLE_PARAMS and key in params and str(value or "").strip():
            params[key] = param(value, 300)
    template_name = params.pop("_template")
    clean = {k: param(params.get(k), 300 if k in EDITABLE_PARAMS else 160) for k in TEMPLATES[template_name]["params"]}
    if any(value == "—" for value in clean.values()):
        # "—" é o marcador de dado vazio: melhor não mandar do que mandar número faltando para o cliente.
        raise StudioError("DATA_MISSING")
    for key, value in clean.items():
        # Sem travessão em nenhuma variável (título de pauta incluído); frases editáveis também sem ponto final.
        clean[key] = (clean_sentence(value) if key in EDITABLE_PARAMS else re.sub(r"\s*[—–]\s*", ", ", value)) or value
    return {"kind": kind, "template_name": template_name, "params": clean, "text": render(template_name, clean),
            "editable": [k for k in clean if k in EDITABLE_PARAMS], "contact": {k: contact.get(k) for k in ("id", "name", "role")},
            "phone_masked": mask_phone(contact["phone"]), "header_image": extra.get("header_image"),
            "channel": whatsapp_channel(), "_contact": contact, "_extra": extra}


async def send_message(client_id: str, kind: str, *, user_id: str, contact_id: Optional[str] = None,
                       request_id: Optional[str] = None, overrides: Optional[Dict[str, str]] = None,
                       automatic: bool = False) -> Dict[str, Any]:
    if kind == "convite":
        return await send_invite(client_id, contact_id=contact_id, user_id=user_id)
    built = await build_message(client_id, kind, contact_id=contact_id, request_id=request_id, overrides=overrides)
    extra, contact = built["_extra"], built["_contact"]
    today = datetime.now(SAO_PAULO).date().isoformat()
    # Resumo semanal: uma mensagem por contato e semana, mesmo que as frases da IA mudem entre execuções.
    content = "" if kind == "semanal" else json.dumps(built["params"], sort_keys=True, ensure_ascii=False)
    key = idempotency(client_id, kind, built["template_name"], contact["phone"], *(extra.get("key_parts") or [today]), content)
    result = await deliver(client_id, contact=contact, template_name=built["template_name"], params=built["params"],
                           button_suffix=extra.get("button_suffix"), header_image=extra.get("header_image"),
                           request_id=extra.get("request_id"), user_id=user_id, key=key, automatic=automatic)
    if kind == "lembrete" and extra.get("request_id"):
        await sb_update("studio_approval_requests", filters={"client_id": f"eq.{client_id}", "id": f"eq.{extra['request_id']}"},
                        patch={"last_reminded_at": datetime.now(timezone.utc).isoformat()})
    return result


def public_preview(built: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in built.items() if not k.startswith("_")}


async def _approval_params(client_id: str, kind: str, request_id: Optional[str], contact: Dict[str, Any], brand: str):
    from .crypto import decrypt_secret
    filters = {"client_id": f"eq.{client_id}", "status": "eq.aberto"}
    if request_id:
        filters["id"] = f"eq.{request_id}"
    rows = await sb_select("studio_approval_requests", select="id,month,item_ids,expires_at,token_ciphertext",
                           filters=filters, order="created_at.desc", limit=1)
    request = rows[0] if rows else None
    if not request or datetime.fromisoformat(str(request["expires_at"]).replace("Z", "+00:00")) < datetime.now(timezone.utc):
        raise StudioError("REQUEST_NOT_FOUND")
    if not request.get("token_ciphertext"):
        raise StudioError("LINK_NOT_RESENDABLE")
    try:
        token = decrypt_secret(request["token_ciphertext"])
    except Exception:
        raise StudioError("LINK_NOT_RESENDABLE") from None
    ids = [str(i) for i in request.get("item_ids") or []]
    events = await sb_select("studio_approval_events", select="item_id", filters={"client_id": f"eq.{client_id}", "request_id": f"eq.{request['id']}"}, limit=500)
    decided = {str(e["item_id"]) for e in events}
    pending = [i for i in ids if i not in decided]
    if kind == "lembrete" and not pending:
        raise StudioError("NOTHING_PENDING")
    month = date.fromisoformat(str(request["month"])[:10])
    header_image = None
    template = "mugo_lembrete_aprovacao"
    if kind == "aprovacao":
        template = "mugo_conteudo_aprovacao"
    params = {"_template": template, "nome": first_name(contact.get("name")), "marca": brand,
              "quantidade": str(len(ids)), "pendentes": str(len(pending)), "mes": MONTHS[month.month - 1],
              "validade": br_date(request["expires_at"])}
    key_parts = [request["id"]] if kind == "aprovacao" else [request["id"], datetime.now(SAO_PAULO).date().isoformat()]
    return params, {"button_suffix": token, "header_image": header_image, "request_id": request["id"], "key_parts": key_parts}


async def _agenda_params(client_id: str, contact: Dict[str, Any], brand: str) -> Dict[str, str]:
    today = datetime.now(SAO_PAULO).date()
    # De sexta a domingo a "semana" já é a próxima.
    monday = today + timedelta(days=7 - today.weekday()) if today.weekday() >= 4 else today - timedelta(days=today.weekday())
    end = monday + timedelta(days=6)
    rows = await sb_select(ITEMS_TABLE, select="scheduled_at,format,title,status", order="scheduled_at.asc", limit=50,
                           filters={"client_id": f"eq.{client_id}", "status": "in.(aprovado,publicado)",
                                    "and": f"(scheduled_at.gte.{monday.isoformat()}T00:00:00-03:00,scheduled_at.lte.{end.isoformat()}T23:59:59-03:00)"})
    if not rows:
        raise StudioError("NOTHING_SCHEDULED")
    first = rows[0]
    highlight = f"{first.get('title')} ({br_date(first.get('scheduled_at'))})"
    return {"_template": "mugo_agenda_semana", "nome": first_name(contact.get("name")), "marca": brand,
            "semana": f"{monday.strftime('%d/%m')} a {end.strftime('%d/%m')}", "quantidade": str(len(rows)), "destaque": highlight}


async def _snapshot(client_id: str, start: date, end: date) -> Dict[str, Any]:
    from .intelligence import calculate_intelligence_snapshot
    snap = await calculate_intelligence_snapshot(client_id=client_id, start=start.isoformat(), end=end.isoformat(),
                                                 include_commerce_details=False, include_external_research=False)
    metrics = {m.get("id"): m for m in snap.get("metrics") or [] if m.get("id")}
    return {"metrics": metrics, "campaigns": snap.get("top_campaigns") or []}


def _value(metrics: Dict[str, Any], key: str) -> Optional[float]:
    try:
        return float((metrics.get(key) or {}).get("value"))
    except (TypeError, ValueError):
        return None


def clean_sentence(value: Any, limit: int = 300) -> str:
    """Frase que entra no meio do template: sem travessão, sem ponto final (o template já põe) e sem sobra."""
    text = re.sub(r"\s*[—–]\s*", ", ", str(value or ""))
    text = re.sub(r"\s+", " ", text).strip(" ,;:")
    text = re.sub(r"[.!…]+$", "", text).strip()
    return text[:limit]


async def _sentence(task: str, data: Dict[str, Any], fallback: str, preset: Optional[str] = None, *, client_id: Optional[str] = None) -> str:
    """Frase curta escrita pela IA a partir dos números; sem IA, a frase determinística.

    Se a equipe já escolheu/editou a frase (preset), ela vale e a IA não é chamada de novo."""
    from .studio_llm import STR, llm_json, obj
    if preset and preset.strip():
        return clean_sentence(preset) or clean_sentence(fallback)
    try:
        out = await llm_json(client_id=client_id,
            instructions=("Você escreve UMA frase curta (até 140 caracteres, sem quebra de linha, sem emoji, sem travessão, "
                          "sem ponto final) para uma mensagem de WhatsApp a um cliente de agência. Ela precisa citar pelo "
                          "menos um número ou nome de campanha dos DADOS, de preferência vendas ou pedidos. Use só o que está "
                          "nos DADOS; não invente nada e não repita o valor investido, que já aparece na mensagem."),
            prompt=f"{task}\nDADOS: {json.dumps(data, ensure_ascii=False, default=str)}",
            schema_name="studio_message_sentence", schema=obj({"sentence": STR}), temperature=0.3, timeout=30)
        sentence = clean_sentence(out.get("sentence"), 160)
        return sentence if sentence and re.search(r"\d", sentence) else clean_sentence(fallback)
    except StudioError:
        return clean_sentence(fallback)


PAID_CHANNELS = {"paid_search", "paid_social", "paid_other", "display", "paid_video", "paid_shopping"}


async def _store_sales(client_id: str, start: date, end: date, metrics: Dict[str, Any]) -> Dict[str, Any]:
    """Faturamento da loja no período: o KPI oficial quando existe; senão, os pedidos da página Origem das vendas.

    Também devolve o que veio de mídia paga (pedidos com origem paga) e a melhor campanha, para a frase de destaque
    falar de venda de verdade, e não só de investimento."""
    from .sales_by_origin import build_sales_by_origin
    revenue, orders = _value(metrics, "revenue"), _value(metrics, "orders")
    origin: Dict[str, Any] = {}
    try:
        origin = await build_sales_by_origin(client_id, start=start.isoformat(), end=end.isoformat())
    except Exception as exc:  # noqa: BLE001 — a página de origem é complemento; o KPI oficial continua valendo
        print(f"[studio_messages] client_id={client_id} sales_origin_failed={type(exc).__name__}")
    totals = (origin or {}).get("totals") or {}
    if revenue is None and origin.get("status") in ("available", "partial") and totals.get("revenue") is not None:
        revenue, orders = _f(totals.get("revenue")), _f(totals.get("orders"))
    paid = [c for c in (origin or {}).get("channels") or [] if c.get("channel") in PAID_CHANNELS]
    campaigns = sorted(((origin or {}).get("campaigns") or []), key=lambda c: _f(c.get("revenue")), reverse=True)
    return {
        "revenue": revenue, "orders": orders,
        "paid_revenue": sum(_f(c.get("revenue")) for c in paid) if paid else None,
        "paid_orders": int(sum(_f(c.get("orders")) for c in paid)) if paid else None,
        "top_campaign": ({"campanha": campaigns[0].get("campaign"), "pedidos": int(_f(campaigns[0].get("orders"))),
                          "vendas": _f(campaigns[0].get("revenue"))} if campaigns and _f(campaigns[0].get("revenue")) > 0 else None),
        "channels": [{"origem": c.get("channel"), "pedidos": c.get("orders"), "vendas": c.get("revenue")}
                     for c in (origin or {}).get("channels") or []][:6],
    }


def _sales_fallback(sales: Dict[str, Any], default: str) -> str:
    top = sales.get("top_campaign")
    if top:
        return f"a campanha {top['campanha']} trouxe {top['pedidos']} pedido(s) e {brl(top['vendas'])} em vendas"
    if sales.get("paid_orders"):
        return f"a mídia paga trouxe {sales['paid_orders']} pedido(s) e {brl(sales['paid_revenue'])} em vendas na loja"
    if sales.get("orders"):
        return f"a loja fechou {int(sales['orders'])} pedido(s) no período"
    return default


async def _traffic_params(client_id: str, contact: Dict[str, Any], brand: str, preset: Optional[str] = None) -> Dict[str, str]:
    today = datetime.now(SAO_PAULO).date()
    end = today - timedelta(days=1)
    start = end - timedelta(days=6)
    snap = await _snapshot(client_id, start, end)
    spend = _value(snap["metrics"], "investment")
    if not spend:
        raise StudioError("NO_PAID_DATA")
    sales = await _store_sales(client_id, start, end, snap["metrics"])
    if sales["revenue"] is None:
        raise StudioError("NO_STORE_DATA")
    campaigns = [{"campanha": c.get("name"), "investimento": c.get("spend"), "conversoes": c.get("conversions")}
                 for c in snap["campaigns"][:5]]
    highlight = await _sentence(
        "Diga o principal destaque da semana do tráfego pago: qual campanha ou origem trouxe vendas para a loja.",
        {"vendas_da_loja": sales["revenue"], "pedidos": sales["orders"], "vendas_vindas_de_midia_paga": sales["paid_revenue"],
         "pedidos_de_midia_paga": sales["paid_orders"], "melhor_campanha_em_vendas": sales["top_campaign"],
         "vendas_por_origem": sales["channels"], "campanhas_nas_plataformas": campaigns},
        _sales_fallback(sales, "acompanhamos as campanhas para aumentar as vendas"), preset, client_id=client_id)
    return {"_template": "mugo_relatorio_trafego", "nome": first_name(contact.get("name")), "marca": brand,
            "periodo": f"{start.strftime('%d/%m')} a {end.strftime('%d/%m')}", "investimento": brl(spend),
            "receita": brl(sales["revenue"]), "roas": brl(sales["revenue"] / spend), "destaque": highlight}


async def _results_params(client_id: str, contact: Dict[str, Any], brand: str, preset: Optional[str] = None) -> Dict[str, str]:
    today = datetime.now(SAO_PAULO).date()
    end = today.replace(day=1) - timedelta(days=1)
    start = end.replace(day=1)
    snap = await _snapshot(client_id, start, end)
    metrics = snap["metrics"]
    sales = await _store_sales(client_id, start, end, metrics)
    revenue = sales["revenue"]
    if revenue is None:
        raise StudioError("NO_RESULTS_DATA")
    variation = (metrics.get("revenue") or {}).get("variation_percent")
    data = {k: {"valor": _value(metrics, k), "variacao_pct": (metrics.get(k) or {}).get("variation_percent")}
            for k in ("revenue", "orders", "average_ticket", "investment", "roas", "sessions", "conversion_rate") if k in metrics}
    attention = await _sentence("Aponte o principal ponto de atenção do mês (a métrica que mais piorou ou o risco mais claro).",
                                data, "vamos revisar juntos os canais no painel", preset, client_id=client_id)
    return {"_template": "mugo_resultados_mes", "nome": first_name(contact.get("name")), "mes": MONTHS[start.month - 1],
            "marca": brand, "faturamento": brl(revenue), "variacao": pct(variation) if variation is not None else "sem base de comparação",
            "pedidos": str(int(sales["orders"] or 0)), "investimento": brl(_value(metrics, "investment") or 0),
            "atencao": attention}



async def _weekly_params(client_id: str, contact: Dict[str, Any], brand: str, overrides: Dict[str, str]):
    """Resumo de sexta: números do painel + o que a memória de campanhas aprendeu na semana + próximo passo."""
    from .campaign_learning import week_bounds
    start, end = week_bounds()
    snap = await _snapshot(client_id, start, end)
    spend = _value(snap["metrics"], "investment")
    if not spend:
        raise StudioError("NO_PAID_DATA")
    sales = await _store_sales(client_id, start, end, snap["metrics"])
    revenue = sales["revenue"]
    if revenue is None:
        raise StudioError("NO_STORE_DATA")
    roas = revenue / spend
    rows = await sb_select("studio_campaign_learnings", select="channel,campaign_name,spend,conversions,roas,cpa,note,recommended_action,planned_action",
                           filters={"client_id": f"eq.{client_id}", "week_start": f"eq.{start.isoformat()}"}, order="spend.desc", limit=100)
    notes = [f"{r['campaign_name']}: {r['note']}" for r in rows if r.get("note")]
    best = max((r for r in rows if r.get("roas") is not None and _f(r.get("conversions")) >= 3), key=lambda r: _f(r["roas"]), default=None)
    actions = [r for r in rows if r.get("recommended_action") in ("escalar", "pausar")]
    learned_fallback = notes[0] if notes else _sales_fallback(sales, f"{best['campaign_name']} teve o melhor retorno" if best else "semana estável nas campanhas")
    next_fallback = (f"{'escalar' if actions[0]['recommended_action'] == 'escalar' else 'pausar'} {actions[0]['campaign_name']}"
                     if actions else "manter as campanhas e acompanhar o custo por conversão")
    learned = await _sentence("Diga em 1 frase o principal aprendizado da semana nas campanhas (campanha nova, saturação, melhora, queda).",
                              {"anotacoes": notes[:8], "melhor_campanha": best and best["campaign_name"], "vendas_da_loja": revenue,
                               "pedidos": sales["orders"], "melhor_campanha_em_vendas": sales["top_campaign"],
                               "vendas_por_origem": sales["channels"]},
                              learned_fallback, overrides.get("destaque"), client_id=client_id)
    nxt = await _sentence("Diga em 1 frase curta o próximo passo da agência para a semana (ação concreta numa campanha).",
                          {"acoes_recomendadas": [{"campanha": a["campaign_name"], "acao": a["recommended_action"]} for a in actions[:5]],
                           "anotacoes": notes[:5]}, next_fallback, overrides.get("proximo"), client_id=client_id)
    params = {"_template": "mugo_resumo_semanal", "nome": first_name(contact.get("name")), "marca": brand,
              "periodo": f"{start.strftime('%d/%m')} a {end.strftime('%d/%m')}", "investimento": brl(spend),
              "receita": brl(revenue), "roas": brl(roas), "destaque": learned, "proximo": nxt}
    return params, {"button_suffix": None, "header_image": None, "request_id": None, "key_parts": [start.isoformat()]}


def _f(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


# --------------------------------------------------------------------------
# Convite "quer ver o resumo?" (Sim/Não) e resposta em texto livre
# --------------------------------------------------------------------------

INVITES = "studio_invites"
INVITE_REPORT = "trafego"
INVITE_VALID_HOURS = 72


def _invite_params(contact: Dict[str, Any], brand: str) -> Dict[str, str]:
    today = datetime.now(SAO_PAULO).date()
    end = today - timedelta(days=1)
    start = end - timedelta(days=6)
    return {"_template": "mugo_convite_resumo", "nome": first_name(contact.get("name")), "marca": brand,
            "periodo": f"{start.strftime('%d/%m')} a {end.strftime('%d/%m')}"}


def _uuid_or_none(value: Any) -> Optional[str]:
    return str(value) if re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", str(value or ""), re.I) else None


async def send_invite(client_id: str, *, contact_id: Optional[str], user_id: str, report_kind: str = INVITE_REPORT) -> Dict[str, Any]:
    """Pergunta ao cliente se quer o resumo. Só pelo WhatsApp oficial: o clique no botão precisa voltar para cá.

    report_kind: "trafego" (últimos 7 dias, botão da equipe) ou "semanal" (sexta: com o que aprendemos e o próximo passo)."""
    if report_kind not in ("trafego", "semanal", "resultados"):
        raise StudioError("KIND_INVALID")
    if not mugozap_config():
        raise StudioError("MUGOZAP_REQUIRED")
    # O relatório é montado ANTES de perguntar: se faltar dado, a equipe fica sabendo agora, e o "Sim" do cliente nunca dá erro.
    await build_message(client_id, report_kind, contact_id=contact_id)
    built = await build_message(client_id, "convite", contact_id=contact_id)
    if report_kind == "semanal":
        from .campaign_learning import week_bounds
        start, end = week_bounds()
        built["params"]["periodo"] = f"{start.strftime('%d/%m')} a {end.strftime('%d/%m')}"
    contact = built["_contact"]
    today = datetime.now(SAO_PAULO).date().isoformat()
    key = idempotency(client_id, "convite", report_kind, contact["phone"], today)
    result = await deliver(client_id, contact=contact, template_name="mugo_convite_resumo", params=built["params"],
                           button_suffix=None, header_image=None, request_id=None, user_id=user_id, key=key)
    if result.get("already_sent"):
        return result
    try:
        await sb_insert(INVITES, {"client_id": client_id, "contact_id": contact.get("id"), "report_kind": report_kind,
                                  "provider_message_id": result.get("provider_message_id"), "status": "aguardando",
                                  "sent_by": _uuid_or_none(user_id)})
    except Exception as exc:  # noqa: BLE001
        print(f"[studio][invite] client_id={client_id} registro_falhou={type(exc).__name__}")
    return result


def _fold(text: Any) -> str:
    import unicodedata
    raw = unicodedata.normalize("NFD", str(text or "").lower())
    return re.sub(r"[^a-z ]", "", "".join(ch for ch in raw if unicodedata.category(ch) != "Mn")).strip()


def invite_answer(text: Any) -> Optional[str]:
    folded = _fold(text)
    if not folded:
        return None
    # Botões do convite: "Resumo semanal" / "Período completo" / "Agora não" (e o antigo "Sim, quero ver").
    if folded.startswith("periodo completo") or folded.startswith("completo") or folded.startswith("historico"):
        return "completo"
    if folded.startswith("resumo semanal") or folded.startswith("sim") or folded in {"quero", "quero ver", "pode mandar", "manda"}:
        return "sim"
    if folded.startswith("agora nao") or folded.startswith("nao"):
        return "nao"
    return None


def _same_phone(a: Any, b: Any) -> bool:
    def norm(value: Any) -> str:
        d = re.sub(r"\D", "", str(value or ""))
        return d[:4] + d[5:] if d.startswith("55") and len(d) == 13 and d[4] == "9" else d
    return bool(norm(a)) and norm(a) == norm(b)


async def mugozap_text(cfg: Dict[str, str], *, wa_id: str, text: str, idempotency_key: str) -> Dict[str, Any]:
    body = {"operation": "send_manual_message", "payload": {
        "waId": wa_id, "text": text[:4000], "idempotencyKey": idempotency_key, "team_member_id": cfg["team_member_id"]}}
    headers = {"Authorization": f"Bearer {cfg['anon']}", "apikey": cfg["anon"], "Content-Type": "application/json",
               "X-Task-Command-Worker-Key": cfg["worker_key"]}
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            response = await client.post(cfg["url"], headers=headers, json=body)
        data = response.json() if response.content else {}
    except (httpx.HTTPError, ValueError):
        return {"ok": False, "code": "MUGOZAP_UNAVAILABLE"}
    if response.status_code < 400 and data.get("ok"):
        return {"ok": True}
    return {"ok": False, "code": str(data.get("code") or f"HTTP_{response.status_code}")[:80]}


async def handle_invite_reply(reply: Dict[str, Any]) -> Dict[str, Any]:
    """Clique no convite, repassado pelo CRM. Idempotente: o mesmo clique nunca manda o resumo duas vezes."""
    context_id = str(reply.get("context_message_id") or "")[:200]
    answer_id = str(reply.get("provider_message_id") or "")[:200]
    if not context_id or not answer_id:
        return {"ok": True, "ignored": "missing_ids"}
    rows = await sb_select(INVITES, select="*", filters={"provider_message_id": f"eq.{context_id}"}, limit=1)
    if not rows:
        return {"ok": True, "ignored": "unknown_invite"}
    invite = rows[0]
    if invite.get("answer_message_id"):
        return {"ok": True, "ignored": "already_answered", "status": invite.get("status")}
    created = datetime.fromisoformat(str(invite["created_at"]).replace("Z", "+00:00"))
    expired = datetime.now(timezone.utc) - created > timedelta(hours=INVITE_VALID_HOURS)
    answer = invite_answer(reply.get("answer"))
    contacts = await list_contacts(invite["client_id"])
    contact = next((c for c in contacts if str(c["id"]) == str(invite.get("contact_id"))), None)
    if not contact or not _same_phone(contact.get("phone"), reply.get("wa_id")):
        print(f"[studio][invite] invite_id={invite['id']} phone_mismatch")
        return {"ok": True, "ignored": "phone_mismatch"}
    # Trava o convite nesta resposta antes de enviar (índice único em answer_message_id).
    claimed = await sb_update(INVITES, filters={"id": f"eq.{invite['id']}", "answer_message_id": "is.null"},
                              patch={"answer_message_id": answer_id, "answered_at": datetime.now(timezone.utc).isoformat(),
                                     "status": "expirado" if expired else ("sim" if answer in ("sim", "completo") else "nao")})
    if not claimed:
        return {"ok": True, "ignored": "already_answered"}
    await _record_response(invite, answer_id, context_id, contact, reply.get("answer"), "expirado" if expired else (answer or "nao"))
    cfg = mugozap_config()
    if not cfg:
        await sb_update(INVITES, filters={"id": f"eq.{invite['id']}"}, patch={"status": "falhou", "error_code": "MUGOZAP_NOT_CONFIGURED"})
        return {"ok": False, "code": "MUGOZAP_NOT_CONFIGURED"}
    name = first_name(contact.get("name"))
    if answer not in ("sim", "completo") or expired:
        text = (f"Combinado, {name}! Quando quiser o resumo, é só pedir para a equipe Mugô." if not expired
                else f"Oi, {name}! Esse convite já passou do prazo. Vamos te mandar um resumo novo em breve.")
        result = await mugozap_text(cfg, wa_id=str(reply.get("wa_id")), text=text, idempotency_key=f"dados-invite-ack-{invite['id']}")
        return {"ok": True, "answer": "expirado" if expired else "nao", "sent": result["ok"]}
    try:
        # Dados SÓ da empresa do convite; faturamento total separado da receita atribuída às campanhas.
        from .automation_reports import report_text
        text = await report_text(invite["client_id"], contact, full=answer == "completo")
        result = await mugozap_text(cfg, wa_id=str(reply.get("wa_id")), text=text, idempotency_key=f"dados-invite-{invite['id']}")
    except StudioError as exc:
        result = {"ok": False, "code": exc.code}
        text = ""
    await sb_update(INVITES, filters={"id": f"eq.{invite['id']}"},
                    patch={"status": "enviado" if result["ok"] else "falhou", "error_code": None if result["ok"] else result["code"],
                           "delivered_at": datetime.now(timezone.utc).isoformat() if result["ok"] else None})
    await _log({"client_id": invite["client_id"], "contact_id": contact.get("id"), "contact_name": param(contact.get("name"), 120),
                "phone_masked": mask_phone(contact["phone"]), "kind": invite["report_kind"], "template_name": None,
                "request_id": None, "idempotency_key": f"dados-invite-{invite['id']}", "sent_by": invite.get("sent_by"),
                "channel": "mugozap", "status": "enviado" if result["ok"] else "falhou", "error_code": None if result["ok"] else result["code"],
                "preview": {"text": text, "params": {}, "has_image": False, "via": "convite"}})
    return {"ok": result["ok"], "answer": answer, **({} if result["ok"] else {"code": result["code"]})}


async def _record_response(invite: Dict[str, Any], answer_id: str, context_id: str, contact: Dict[str, Any],
                           raw: Any, answer_key: str) -> None:
    """Histórico de respostas da Central de Automações. Complemento: nunca derruba o tratamento da resposta."""
    try:
        await sb_insert("automation_responses", {"provider_message_id": answer_id, "context_message_id": context_id,
                                                 "client_id": invite["client_id"], "phone_masked": mask_phone(contact.get("phone") or ""),
                                                 "answer_raw": str(raw or "")[:200], "answer_key": answer_key,
                                                 "result": f"convite {invite['report_kind']}"})
    except Exception as exc:  # noqa: BLE001
        print(f"[studio][invite] resposta_nao_registrada erro={type(exc).__name__}")
