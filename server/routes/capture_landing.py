"""Landing pages hosted by Capture. Imported markup runs without customer scripts."""
from __future__ import annotations

import base64
import io
import logging
import re
import secrets
from html import escape
from typing import Literal
from urllib.parse import parse_qs, urlencode
from uuid import UUID, uuid4

import httpx
import nh3
import qrcode
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from qrcode.image.svg import SvgPathImage

from services.ig_supabase import sb_insert, sb_rpc, sb_select, sb_update
from services.lead_capture import LeadCaptureError, SOURCE_TABLE, _digest, _ingest_authenticated
from services.tenant import require_client_read, require_client_role

router = APIRouter(tags=["capture-landing"])
ADMIN = "/api/relationship/landing-pages"
PUBLIC = "/api/public/landing"
WRITERS = ("agency_admin", "client_admin")
ATTRIBUTION = ("utm_source", "utm_medium", "utm_campaign")
FIELDS = "id,name,active,landing_page"
logger = logging.getLogger(__name__)


class VisualBlock(BaseModel):
    id: UUID
    type: Literal["title", "text", "image", "button", "form", "whatsapp", "pix"]
    text: str | None = Field(default=None, max_length=3000)
    url: str | None = Field(default=None, max_length=2000)
    align: Literal["left", "center", "right"] | None = None


class Landing(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"\S")
    campaign: str = Field(pattern=r"^[a-z0-9_-]{2,80}$")
    html: str = Field(min_length=1, max_length=300_000, pattern=r"\S")
    whatsapp: str = Field(default="", pattern=r"^(\+?[1-9][0-9]{7,14})?$")
    whatsapp_message: str = Field(default="", max_length=500)
    pix: str = Field(default="", max_length=1000)
    active: bool = False
    blocks: list[VisualBlock] | None = Field(default=None, max_length=40)


def _page_filter(page_id: UUID) -> dict[str, str]:
    return {"id": f"eq.{page_id}", "kind": "eq.landing_page", "landing_page": "not.is.null"}


async def _public_page(page_id: UUID) -> tuple[dict, Landing]:
    rows = await sb_select(SOURCE_TABLE, select=f"{FIELDS},client_id", filters={
        **_page_filter(page_id), "active": "eq.true",
    }, limit=1)
    if not rows:
        raise HTTPException(404, "Página indisponível.")
    return rows[0], Landing(
        name=rows[0]["name"], active=True, **rows[0]["landing_page"],
    )


@router.get(ADMIN)
async def list_pages(client_id: str, authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    pages = await sb_select(SOURCE_TABLE, select="id,name,active", filters={
        "client_id": f"eq.{cid}", "kind": "eq.landing_page", "landing_page": "not.is.null",
    }, order="created_at.desc", limit=200)
    return {"pages": pages}


@router.get(ADMIN + "/{page_id}")
async def get_page(page_id: UUID, client_id: str, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    rows = await sb_select(SOURCE_TABLE, select=FIELDS, filters={
        **_page_filter(page_id), "client_id": f"eq.{cid}",
    }, limit=1)
    if not rows:
        raise HTTPException(404, "Página não encontrada.")
    metrics = await sb_select("capture_landing_daily", select="metric,total", filters={
        "source_id": f"eq.{page_id}",
    }, order="day.desc", limit=1000)
    return {"page": rows[0], "metrics": metrics}


def _patch(page: Landing) -> dict:
    if page.active and (
        ("{{whatsapp}}" in page.html and not page.whatsapp)
        or ("{{pix}}" in page.html and not page.pix.strip())
    ):
        raise HTTPException(422, "Preencha o WhatsApp e o Pix para os blocos presentes na página.")
    return {
        "name": page.name.strip(), "active": page.active,
        "landing_page": page.model_dump(mode="json", exclude={"name", "active"}),
    }


@router.post(ADMIN, status_code=201)
async def create_page(page: Landing, client_id: str, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    return {"page": await sb_insert(SOURCE_TABLE, {
        **_patch(page), "id": str(uuid4()), "client_id": cid,
        "kind": "landing_page", "token_hash": _digest(secrets.token_urlsafe(40)),
    })}


@router.put(ADMIN + "/{page_id}")
async def update_page(page_id: UUID, page: Landing, client_id: str, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    rows = await sb_update(SOURCE_TABLE, filters={
        **_page_filter(page_id), "client_id": f"eq.{cid}",
    }, patch=_patch(page))
    if not rows:
        raise HTTPException(404, "Página não encontrada.")
    return {"page": rows[0]}


def _policy(nonce: str | None = None) -> str:
    script = f"'nonce-{nonce}'" if nonce else "'none'"
    networks = "https: http:" if nonce else "'none'"
    return (
        "default-src 'none'; base-uri 'none'; object-src 'none'; "
        "img-src https: data:; style-src 'unsafe-inline'; "
        f"script-src {script}; form-action {networks}; connect-src {networks}"
    )


def _qr(code: str) -> str:
    image = qrcode.make(code, image_factory=SvgPathImage)
    buffer = io.BytesIO()
    image.save(buffer)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _render(page: Landing, *, path: str = "", attribution: dict | None = None,
            nonce: str | None = None, status: str = "") -> str:
    # Allow visual markup and CSS, then insert first-party blocks in place of markers.
    # The browser policy provides a second layer around all imported markup.
    body = nh3.clean(
        page.html, tags=nh3.ALLOWED_TAGS | {"style", "main", "section", "header", "footer", "article", "figure", "figcaption"},
        clean_content_tags={"script", "iframe", "object", "template", "title", "form", "textarea"},
        attributes={**nh3.ALLOWED_ATTRIBUTES, "*": {"style", "class", "id"}, "a": {"href", "title"}},
        url_schemes={"https", "mailto", "tel", "data"},
    )
    endpoint = escape(path, quote=True)
    hidden = "".join(
        f'<input type="hidden" name="{key}" value="{escape(value, quote=True)}">'
        for key, value in (attribution or {}).items()
    )
    form = f"""<form action="{endpoint}/lead" method="post" class="mugo-block">
      {hidden}<input type="hidden" name="event_id" value="{uuid4()}">
      <label>Nome <input name="name" maxlength="100" autocomplete="name"></label>
      <label>E-mail <input name="email" maxlength="254" type="email" autocomplete="email"></label>
      <label>WhatsApp <input name="phone" maxlength="24" type="tel" autocomplete="tel"></label>
      <small>Informe e-mail ou WhatsApp para receber retorno sobre este cadastro.</small>
      <button type="submit"{'' if nonce else ' disabled'}>Enviar cadastro</button>
    </form>"""
    whatsapp = (
        f'<a class="mugo-button" href="{endpoint}/whatsapp" target="_blank" rel="noopener noreferrer">Falar no WhatsApp</a>'
        if page.whatsapp and nonce else '<span class="mugo-button">Falar no WhatsApp</span>'
    )
    pix = '<span class="mugo-button">Pagar com Pix</span>'
    if page.pix.strip():
        code = page.pix.strip()
        pix = f"""<details class="mugo-block"><summary>Pagar com Pix</summary>
        <img width="160" height="160" alt="QR Code Pix" src="data:image/svg+xml;base64,{_qr(code)}">
        <label>Pix Copia e Cola <input data-mugo-pix readonly value="{escape(code, quote=True)}"></label>
        <button type="button" data-mugo-copy{'' if nonce else ' disabled'}>Copiar código Pix</button>
        <span data-mugo-copy-status role="status"></span></details>"""
    blocks = {"formulario": form, "whatsapp": whatsapp, "pix": pix}
    # Match text between tags while leaving attributes and raw CSS alone.
    body = re.sub(
        r"<style(?:\s[^>]*)?>[\s\S]*?</style>|<[^>]*>|\{\{(formulario|whatsapp|pix)\}\}",
        lambda match: blocks[match[1]] if match[1] else match[0], body,
    )
    script = ""
    if nonce:
        script = f"""<script nonce="{nonce}">
          document.querySelectorAll('[data-mugo-copy]').forEach(button => {{
            button.addEventListener('click', () => {{
              const block = button.closest('details');
              const input = block.querySelector('[data-mugo-pix]');
              const status = block.querySelector('[data-mugo-copy-status]');
              input.select();
              if (document.execCommand('copy')) {{
                status.textContent = 'Código copiado.';
                fetch('{endpoint}/pix', {{method: 'POST', mode: 'no-cors'}}).catch(() => {{}});
              }} else {{
                status.textContent = 'Selecione e copie o código Pix.';
              }}
            }});
          }});
        </script>"""
    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <meta http-equiv="Content-Security-Policy" content="{escape(_policy(nonce), quote=True)}">
      <title>{escape(page.name)}</title><style>
      body{{margin:0;font:16px system-ui,sans-serif}} img{{max-width:100%}}
      .mugo-block{{display:grid;gap:12px;padding:16px;max-width:480px}}
      .mugo-block label{{display:grid;gap:4px}} .mugo-block input{{padding:10px;min-width:0}}
      .mugo-block button,.mugo-button{{display:inline-block;padding:12px;border:0;border-radius:8px;background:#212121;color:white;text-decoration:none}}
      .mugo-notice{{padding:12px;background:white;color:#212121}} </style></head>
      <body>{status}{body}{script}</body></html>"""


@router.post(ADMIN + "/preview")
async def preview(page: Landing, client_id: str, authorization: str | None = Header(default=None)):
    await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    return {"html": _render(page)}


async def _metric(page_id: UUID, metric: Literal["visits", "whatsapp", "pix"]) -> None:
    try:
        await sb_rpc("increment_capture_landing_metric", {"p_source": str(page_id), "p_metric": metric})
    except httpx.HTTPError:
        logger.warning("Não foi possível registrar uma métrica de landing page.", exc_info=True)


def _response(page: Landing, page_id: UUID, attribution: dict, status: str = "",
              status_code: int = 200) -> HTMLResponse:
    nonce = secrets.token_urlsafe(24)
    return HTMLResponse(
        _render(page, path=f"{PUBLIC}/{page_id}", attribution=attribution, nonce=nonce, status=status),
        status_code=status_code,
        headers={
            "Content-Security-Policy": _policy(nonce) + "; sandbox allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox; frame-ancestors 'none'",
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(PUBLIC + "/{page_id}")
async def open_page(page_id: UUID, request: Request):
    _, page = await _public_page(page_id)
    await _metric(page_id, "visits")
    return _response(page, page_id, {key: request.query_params.get(key, "")[:100] for key in ATTRIBUTION})


@router.post(PUBLIC + "/{page_id}/lead")
async def submit_lead(page_id: UUID, request: Request):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 8192:
            raise HTTPException(413, "Cadastro excede o limite.")
        raw.extend(chunk)
    try:
        values = parse_qs(raw.decode(), max_num_fields=12)
        data = {key: items[0] for key, items in values.items()}
        data["event_id"] = str(UUID(data["event_id"]))
    except (ValueError, KeyError):
        raise HTTPException(422, "Cadastro inválido.") from None
    source, page = await _public_page(page_id)
    attribution = {key: data.get(key, "")[:100] for key in ATTRIBUTION}
    try:
        await _ingest_authenticated(source, {
            **attribution, "event_id": data["event_id"], "name": data.get("name"),
            "phone": data.get("phone"), "email": data.get("email"),
            "campaign": page.campaign, "origin": "Landing page do Verso",
        })
    except LeadCaptureError as exc:
        return _response(
            page, page_id, attribution,
            f'<p class="mugo-notice" role="alert">{escape(exc.message)}</p>', exc.status,
        )
    return _response(page, page_id, attribution, '<p class="mugo-notice" role="status">Cadastro recebido.</p>')


@router.get(PUBLIC + "/{page_id}/whatsapp")
async def open_whatsapp(page_id: UUID):
    _, page = await _public_page(page_id)
    if not page.whatsapp:
        raise HTTPException(404, "WhatsApp indisponível.")
    await _metric(page_id, "whatsapp")
    query = urlencode({"text": page.whatsapp_message})
    return RedirectResponse(f"https://wa.me/{page.whatsapp.lstrip('+')}?{query}", headers={"Cache-Control": "no-store"})


@router.post(PUBLIC + "/{page_id}/pix", status_code=204)
async def copy_pix(page_id: UUID):
    _, page = await _public_page(page_id)
    if not page.pix.strip():
        raise HTTPException(404, "Pix indisponível.")
    await _metric(page_id, "pix")
    return Response(status_code=204)
