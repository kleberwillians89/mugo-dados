"""Mugô Studio: perfil de marca e calendário editorial.

Leitura: qualquer membro da empresa. Escrita, geração por IA e aprovação:
agency_admin e client_admin (mesma regra das metas). A empresa vem sempre da
membership resolvida no backend; o client_id da URL é só um pedido.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Annotated, Any, Dict, List, Literal, Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from fastapi.responses import StreamingResponse
from services.ig_supabase import sb_delete, sb_insert, sb_update

from services.studio_calendar import (
    ART_URL_MAX_LENGTH, StudioError, create_destinations, create_item, delete_approval_item, delete_item, generate_month, list_items, load_profile,
    parse_month, save_profile, update_item,
)
from services.studio_approvals import (
    cancel_request, create_request, frontend_base_url, list_requests, pipeline, public_decide, public_view,
)
from services.studio_engines import ASSIST_ACTIONS, assist, generate_briefing, strategy_chat, suggest_profile
from services.studio_intelligence import build_content_intelligence, coverage
from services.media_plan import get_strategy, list_strategies, plan_vs_actual, record_strategy, save_plan
from services.media_strategy import build_strategy, narrative as media_narrative
from services.studio_messages import (
    MUGOZAP_ENV, TEMPLATES, build_message, delete_contact, list_contacts, list_messages, mugozap_missing, public_preview,
    whatsapp_channel,
    save_contact, send_message,
)
from services.studio_client import CLIENT_STAGES, client_edit, client_items
from services.studio_comments import add_comment, list_comments
from services.tenant import is_agency_user, require_client_read, require_client_role, require_report_generation, require_user_id
from services.error_status import fallback as _fallback_status

router = APIRouter(prefix="/api/clients/{client_id}/studio", tags=["studio"])

Format = Literal["reels", "carrossel", "imagem", "stories", "video"]
Channel = Literal["instagram", "facebook", "tiktok", "linkedin", "youtube", "pinterest"]
Status = Literal["rascunho", "em_revisao", "aprovado", "rejeitado", "publicado"]

ERRORS = {
    "MONTH_INVALID": (422, "Use o mês no formato AAAA-MM."),
    "MONTH_OUT_OF_RANGE": (422, "Gere do mês atual até 3 meses à frente."),
    "MONTH_PAST": (422, "Esse mês já passou; escolha o mês atual ou um próximo."),
    "NO_SLOTS": (409, "Não sobrou dia livre neste mês para novas pautas."),
    "AI_GENERATION_COOLDOWN": (429, "Um calendário acabou de ser gerado. Aguarde um instante."),
    "AI_PROVIDER_NOT_CONFIGURED": (503, "O provedor de IA ainda não está configurado no backend."),
    "AI_PROVIDER_TIMEOUT": (502, "A IA demorou mais que o esperado. Tente novamente."),
    "AI_PROVIDER_QUOTA": (503, "A IA está sem crédito ou cota no provedor selecionado. Confira o saldo e os limites dessa conta. O consumo por cliente está em Administração → Consumo de IA."),
    "AI_PROVIDER_AUTH": (503, "A chave do provedor de IA desta empresa foi recusada."),
    "AI_PROVIDER_PERMISSION": (403, "A chave nao possui permissao para o modelo selecionado."),
    "AI_BYOK_CREDENTIAL_MISSING": (409, "Cadastre a chave do provedor selecionado em Integracoes antes de usar a IA."),
    "AI_BYOK_CREDENTIAL_INVALID": (503, "A credencial de IA desta empresa precisa ser configurada novamente."),
    "AI_MODEL_UNAVAILABLE": (422, "O modelo selecionado nao esta disponivel para esta empresa."),
    "AI_PROVIDER_RATE": (429, "O provedor de IA pediu para esperar: limite de uso por minuto da conta. Tente de novo em 1 minuto."),
    "AI_PROVIDER_REQUEST": (502, "O provedor de IA recusou o pedido (modelo ou formato). Avise a equipe técnica: o código do erro está em Administração → Consumo de IA."),
    "AI_PROVIDER_ERROR": (502, "A IA não respondeu agora. Tente novamente."),
    "AI_INVALID_OUTPUT": (502, "A IA não devolveu pautas válidas. Tente novamente."),
    "ITEM_NOT_FOUND": (404, "Pauta não encontrada nesta empresa."),
    "ITEM_REVIEW_CHANGED": (409, "A peça mudou. Atualize o Calendário antes de enviar novamente."),
    "ITEM_REVIEW_NOT_READY": (409, "A peça não está pronta para revisão interna ou já saiu desta etapa."),
    "ITEM_NOT_PENDING": (409, "Esta peça já saiu da fila e não pode mais ser excluída por aqui."),
    "STATUS_INVALID": (422, "Status inválido."),
    "FORMAT_INVALID": (422, "Formato inválido."),
    "CHANNEL_INVALID": (422, "Plataforma inválida."),
    "EMPTY_PATCH": (422, "Nada para alterar."),
    "CREATE_FAILED": (502, "Não foi possível criar a pauta."),
    "SUGGESTION_NOT_FOUND": (404, "Essa sugestão já foi revisada ou não existe."),
    "ART_URL_INVALID": (422, "Link da arte inválido: use um link https (Canva, Google Drive…)."),
    "REELS_COVER_INVALID": (422, "Link da capa do Reels inválido: envie o JPG pelo modal ou use um link https."),
    "IMPORT_EMPTY": (422, "Não encontrei texto nos slides. Confira o arquivo ou cole o conteúdo."),
    "IMPORT_TOO_LARGE": (413, "Arquivo grande demais para importar de uma vez (até 150 slides)."),
    "IMPORT_NOTHING": (422, "Nenhum post válido para importar."),
    "INVALID_STATUS": (422, "Status inválido."),
}


def _http(exc: StudioError) -> HTTPException:
    status, detail = ERRORS.get(exc.code) or _fallback_status(exc.code, (502, "Não foi possível concluir agora."))
    headers = {"Retry-After": "90"} if status == 429 else None
    return HTTPException(status_code=status, detail=detail, headers=headers)


WRITERS = ("agency_admin", "client_admin")


async def _agency_only(authorization: str | None) -> None:
    """Gerar, criar e excluir pautas é da equipe Mugô; o cliente aprova, pede ajuste e edita o que vê."""
    if not await is_agency_user(authorization):
        raise HTTPException(status_code=403, detail="Só a equipe Mugô pode fazer isso. Você pode editar, aprovar ou pedir ajuste nos posts.")


class Pillar(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    weight: int = Field(default=0, ge=0, le=100)
    description: str = Field(default="", max_length=400)


class CustomDate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    date: str = Field(pattern=r"^(\d{4}-)?\d{2}-\d{2}$")
    label: str = Field(min_length=1, max_length=80)


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tone_of_voice: str = Field(default="", max_length=1000)
    personality: str = Field(default="", max_length=500)
    audience: str = Field(default="", max_length=1000)
    pillars: List[Pillar] = Field(default_factory=list, max_length=8)
    keywords_use: List[str] = Field(default_factory=list, max_length=30)
    keywords_avoid: List[str] = Field(default_factory=list, max_length=30)
    hashtags: List[str] = Field(default_factory=list, max_length=30)
    restrictions: str = Field(default="", max_length=1500)
    visual_identity: str = Field(default="", max_length=1500)
    posts_per_week: int = Field(default=3, ge=1, le=14)
    editorial_platforms: List[Channel] = Field(default_factory=list, max_length=6)
    posts_per_week_by_platform: Dict[Channel, Annotated[int, Field(ge=1, le=14)]] = Field(default_factory=dict)
    formats_enabled: List[Format] = Field(default_factory=lambda: ["reels", "carrossel", "imagem"], max_length=5)
    custom_dates: List[CustomDate] = Field(default_factory=list, max_length=30)
    content_language: Literal["pt-BR", "en", "es"] = "pt-BR"


class GenerateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str = Field(pattern=r"^\d{4}-\d{2}$")


class PublicationDestination(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: Channel
    format: Optional[Format] = None
    caption_draft: Optional[str] = Field(default=None, max_length=4000)
    scheduled_at: Optional[datetime] = None
    art_url: Optional[str] = Field(default=None, max_length=ART_URL_MAX_LENGTH)


class ItemCreate(BaseModel):
    publication_group_id: Optional[UUID] = None
    destinations: Optional[List[PublicationDestination]] = Field(default=None, max_length=5)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    scheduled_at: datetime
    channel: Channel = "instagram"
    format: Format
    title: str = Field(min_length=1, max_length=200)
    pillar: Optional[str] = Field(default=None, max_length=120)
    hook: Optional[str] = Field(default=None, max_length=400)
    caption_draft: Optional[str] = Field(default=None, max_length=4000)
    rationale: Optional[str] = Field(default=None, max_length=1200)
    art_url: Optional[str] = Field(default=None, max_length=ART_URL_MAX_LENGTH)
    collaborators: Optional[List[str]] = Field(default=None, max_length=3)
    product_tags: Optional[List["ProductTagInput"]] = Field(default=None, max_length=30)
    reels_options: Optional["ReelsOptionsInput"] = None
    creative_direction: Optional["CreativeDirectionInput"] = None


class CreativeDirectionInput(BaseModel):
    """Direcionamento Criativo da peça: escrito pela equipe (a IA só sugere; quem confirma é a pessoa)."""
    model_config = ConfigDict(extra="forbid")
    concept: Optional[str] = Field(default=None, max_length=300)
    texts: Optional[str] = Field(default=None, max_length=3000)
    references: Optional[str] = Field(default=None, max_length=2000)
    instructions: Optional[str] = Field(default=None, max_length=3000)
    brief_id: Optional[UUID] = None


class PieceBriefingInput(BaseModel):
    """Briefing da peça editado pela equipe ("Editar peça"). Campo vazio apaga o campo."""
    model_config = ConfigDict(extra="forbid")
    angle: Optional[str] = Field(default=None, max_length=60)
    summary: Optional[str] = Field(default=None, max_length=1500)
    objective: Optional[str] = Field(default=None, max_length=1500)
    key_message: Optional[str] = Field(default=None, max_length=1500)
    tone: Optional[str] = Field(default=None, max_length=600)
    target_audience: Optional[str] = Field(default=None, max_length=1500)
    deliverables: Optional[List[str]] = Field(default=None, max_length=20)
    tech_requirements: Optional[List[str]] = Field(default=None, max_length=20)


class ItemPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    scheduled_at: Optional[datetime] = None
    channel: Optional[Channel] = None
    format: Optional[Format] = None
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    pillar: Optional[str] = Field(default=None, max_length=120)
    hook: Optional[str] = Field(default=None, max_length=400)
    caption_draft: Optional[str] = Field(default=None, max_length=4000)
    rationale: Optional[str] = Field(default=None, max_length=1200)
    status: Optional[Status] = None
    review_note: Optional[str] = Field(default=None, max_length=1000)
    art_url: Optional[str] = Field(default=None, max_length=ART_URL_MAX_LENGTH)
    collaborators: Optional[List[str]] = Field(default=None, max_length=3)
    product_tags: Optional[List["ProductTagInput"]] = Field(default=None, max_length=30)
    reels_options: Optional["ReelsOptionsInput"] = None
    creative_direction: Optional[CreativeDirectionInput] = None
    script: Optional[str] = Field(default=None, max_length=6000)
    visual_idea: Optional[str] = Field(default=None, max_length=3000)
    briefing: Optional[PieceBriefingInput] = None
    expected_review_revision: Optional[datetime] = None


class ReelsMusicInput(BaseModel):
    """Música da biblioteca do Instagram escolhida para o Reels."""
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    audio_id: str = Field(min_length=1, max_length=40, pattern=r"^\d+$")
    title: Optional[str] = Field(default=None, max_length=120)
    artist: Optional[str] = Field(default=None, max_length=120)
    cover: Optional[str] = Field(default=None, max_length=1000)
    audio_volume: int = Field(default=100, ge=1, le=100)
    video_volume: int = Field(default=100, ge=1, le=100)


class ReelsOptionsInput(BaseModel):
    """Capa e opções do Reels (só valem no formato Reels do Instagram)."""
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    cover_mode: Optional[Literal["frame", "image"]] = None
    thumb_offset_ms: Optional[int] = Field(default=None, ge=0, le=900_000)
    cover_url: Optional[str] = Field(default=None, max_length=1000)
    share_to_feed: Optional[bool] = None
    trial: Optional[Literal["off", "manual", "auto"]] = None
    audio_name: Optional[str] = Field(default=None, max_length=100)
    first_comment: Optional[str] = Field(default=None, max_length=2200)
    music: Optional[ReelsMusicInput] = None
    story_sticker: Optional[Literal["poll", "question", "quiz", "emoji_slider", "link", "countdown", "music"]] = None
    story_instruction: Optional[str] = Field(default=None, max_length=500)
    story_sticker_position: Optional[Dict[str, float]] = None
    story_sticker_scale: Optional[int] = Field(default=None, ge=60, le=140)


class ProductTagInput(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    product_id: str = Field(min_length=1, max_length=30, pattern=r"^\d+$")
    name: Optional[str] = Field(default=None, max_length=200)
    image_url: Optional[str] = Field(default=None, max_length=1000)
    slide: int = Field(default=0, ge=0, le=9)
    x: float = Field(default=0.5, ge=0, le=1)
    y: float = Field(default=0.5, ge=0, le=1)


ItemPatch.model_rebuild()
ItemCreate.model_rebuild()


@router.get("/calendar/shop")
async def read_shop(client_id: str, authorization: str | None = Header(default=None)):
    """Equipe: a marca pode marcar produtos da loja do Instagram? Quais catálogos tem?"""
    from services.ig_shop import shop_status
    cid = await require_client_read(client_id, authorization)
    if not await is_agency_user(authorization):
        raise HTTPException(status_code=403, detail="Só a equipe Mugô marca produtos nos posts.")
    return await shop_status(cid)


@router.get("/calendar/audio")
async def read_reels_audio(client_id: str, q: str = "", type: Literal["music", "original_sound"] = "music",
                           authorization: str | None = Header(default=None)):
    """Equipe: busca músicas (ou áudios de Reels) do Instagram para pôr no Reels. Sem busca, vêm as em alta."""
    from services.ig_audio import search_audio
    cid = await require_client_read(client_id, authorization)
    if not await is_agency_user(authorization):
        raise HTTPException(status_code=403, detail="Só a equipe Mugô escolhe a música do Reels.")
    try:
        return {"audio": await search_audio(cid, q, type)}
    except StudioError as exc:
        if exc.code in ("IG_AUDIO_FAILED", "IG_NOT_CONNECTED"):
            detail = str(exc) if str(exc) != exc.code else "Conecte o Instagram da marca em Integrações para escolher música."
            raise HTTPException(status_code=409, detail=detail) from None
        raise _http(exc) from None


@router.get("/calendar/shop/products")
async def read_shop_products(client_id: str, q: str = "", catalog_id: Optional[str] = None,
                             authorization: str | None = Header(default=None)):
    """Equipe: busca produtos da loja (nome ou SKU) para marcar no post."""
    from services.ig_shop import search_products
    cid = await require_client_read(client_id, authorization)
    if not await is_agency_user(authorization):
        raise HTTPException(status_code=403, detail="Só a equipe Mugô marca produtos nos posts.")
    if catalog_id is not None and not catalog_id.isdigit():
        raise HTTPException(status_code=400, detail="Catálogo inválido.")
    try:
        return {"products": await search_products(cid, q, catalog_id)}
    except StudioError as exc:
        if exc.code.startswith("SHOP_") or exc.code == "IG_NOT_CONNECTED":
            detail = str(exc) if str(exc) != exc.code else "Conecte o Instagram da marca em Integrações para marcar produtos."
            raise HTTPException(status_code=409, detail=detail) from None
        raise _http(exc) from None


@router.get("/brand-profile")
async def read_profile(client_id: str, authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    return await load_profile(cid)


@router.put("/brand-profile")
async def write_profile(client_id: str, body: ProfileInput, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    return await save_profile(cid, body.model_dump(mode="json"), user_id=uid)


@router.get("/ai-usage")
async def read_ai_usage(client_id: str, authorization: str | None = Header(default=None)):
    """Consumo de IA desta empresa (tokens e custo estimado). Equipe Mugô e qualquer membro da própria empresa."""
    from services.ai_usage import client_summary
    cid = await require_client_read(client_id, authorization)
    return await client_summary(cid)


@router.get("/central")
async def read_central(client_id: str, month: str, authorization: str | None = Header(default=None)):
    """Central da marca: o mês numa página. Cliente vê a versão filtrada (o que já pode ver em cada módulo)."""
    cid = await require_client_read(client_id, authorization)
    try:
        target = parse_month(month)
    except StudioError as exc:
        raise _http(exc) from None
    from services.studio_central import build_central
    from .crm import _task_scope
    return await build_central(cid, target, agency=await is_agency_user(authorization),
                               task_scope=await _task_scope(authorization, cid))


async def _local_read_media_guard(cid: str, authorization: str | None, rows: List[Dict[str, Any]], *, family: str) -> None:
    """Fail closed on inconsistent historical managed references in the pilot.

    Do not change legitimate payloads, legacy visibility, or public sharing.
    This is not a new grant; the caller has already passed the canonical gate.
    """
    from services.commercial_access import pilot_selected, local_editorial_artifact_access
    if not pilot_selected(cid) or not await local_editorial_artifact_access(cid, await require_user_id(authorization)):
        return
    from services.storage_identity import media_reference_allowed, own_object_url
    from services.private_library import private_path
    for row in rows:
        if family == "calendar":
            if row.get("client_id") != cid:
                raise HTTPException(503, "Não foi possível verificar os dados desta empresa.")
            urls = str(row.get("art_url") or "").split()
            options = row.get("reels_options")
            if isinstance(options, dict) and options.get("cover_url"):
                urls.append(str(options["cover_url"]))
        else:
            url = row.get("url") or ""
            if family == "library":
                if row.get("client_id") != cid:
                    raise HTTPException(503, "Não foi possível verificar os dados desta empresa.")
                if row.get("kind") == "arquivo":
                    if private_path(url, cid) or own_object_url(url, cid, prefix="studio-library"):
                        continue
                    raise HTTPException(503, "Não foi possível verificar o arquivo desta empresa.")
            if family == "references" and row.get("kind") == "arte":
                if own_object_url(url, cid, prefix="studio-refs"):
                    continue
                raise HTTPException(503, "Não foi possível verificar a referência desta empresa.")
            urls = [url]
        if any(not media_reference_allowed(url, cid) for url in urls):
            raise HTTPException(503, "Não foi possível verificar o arquivo desta empresa.")


@router.get("/calendar")
async def read_calendar(client_id: str, month: str, authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    try:
        target = parse_month(month)
    except StudioError as exc:
        raise _http(exc) from None
    items = await list_items(cid, target)
    if not await is_agency_user(authorization):
        # Cliente vê o que está com ele, o ajuste que pediu, o aprovado e o publicado; rascunho fica com a Mugô.
        items = await client_items(cid, items)
    await _local_read_media_guard(cid, authorization, items, family="calendar")
    from services.final_piece_capture import revision
    items = [{**item, "review_revision": revision(item)} if item.get("status") == "em_revisao" else item for item in items]
    return {"month": target.isoformat(), "items": items}


@router.post("/calendar/generate")
async def generate_calendar(client_id: str, body: GenerateInput, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    uid = await require_user_id(authorization)
    try:
        return await generate_month(cid, body.month, user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/calendar/items", status_code=201)
async def add_item(client_id: str, body: ItemCreate, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    uid = await require_user_id(authorization)
    try:
        if body.destinations:
            if not body.publication_group_id:
                raise HTTPException(status_code=422, detail="Identificador da criação compartilhada obrigatório.")
            items = await create_destinations(cid, body.model_dump(mode="json"), user_id=uid)
            return {"ok": True, "item": items[0], "items": items}
        item = await create_item(cid, body.model_dump(mode="json"), user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None
    from services.studio_history import record
    await record(cid, (item or {}).get("id"), "criou a pauta", actor_name=_chat_author(authorization, uid), actor_id=uid)
    return {"ok": True, "item": item}


class ImportSlide(BaseModel):
    model_config = ConfigDict(extra="forbid")
    index: int = Field(ge=1, le=1000)
    text: str = Field(default="", max_length=20000)
    links: List[str] = Field(default_factory=list, max_length=40)


class ImportParseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_name: str = Field(default="", max_length=200)
    slides: List[ImportSlide] = Field(min_length=1, max_length=150)


class ImportRow(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    date: str = Field(max_length=10)
    time: str = Field(default="", max_length=5)
    format: Format
    title: str = Field(min_length=1, max_length=200)
    caption: str = Field(default="", max_length=4000)
    art_url: str = Field(default="", max_length=ART_URL_MAX_LENGTH)


class ImportCommitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: List[ImportRow] = Field(min_length=1, max_length=200)
    approved: bool = False


@router.post("/calendar/import/parse")
async def import_parse(client_id: str, body: ImportParseInput, authorization: str | None = Header(default=None)):
    """Lê o texto e os links dos slides (extraídos no navegador) e devolve os posts para revisão. Nada é gravado."""
    from services.studio_import import parse_slides
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        from services.studio_engines import throttle
        throttle(cid)
        return await parse_slides([s.model_dump() for s in body.slides], file_name=body.file_name, client_id=cid)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/calendar/import/commit", status_code=201)
async def import_commit(client_id: str, body: ImportCommitInput, authorization: str | None = Header(default=None)):
    """Grava os posts revisados. approved=true: calendário já aprovado pelo cliente fora da plataforma."""
    from services.studio_import import commit_import
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    uid = await require_user_id(authorization)
    try:
        return await commit_import(cid, [r.model_dump() for r in body.items], approved=body.approved, user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None


@router.patch("/calendar/items/{item_id}")
async def edit_item(client_id: str, item_id: UUID, body: ItemPatch, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    patch = body.model_dump(mode="json", exclude_none=True)
    revision = patch.pop("expected_review_revision", None)
    if revision is not None:
        await _agency_only(authorization)
        if patch != {"status": "em_revisao"}:
            raise _http(StudioError("STATUS_INVALID"))
    try:
        if not await is_agency_user(authorization):
            # Cliente: edita texto/data, aprova ou pede ajuste; o time é avisado (tarefa + WhatsApp).
            item = await client_edit(cid, str(item_id), patch, user_id=uid, actor_name="O cliente pelo painel")
            return {"ok": True, "item": item}
        from services.studio_history import changed_fields
        try:
            from services.ig_supabase import sb_select
            found = await sb_select("studio_calendar_items", select="*", limit=1, filters={"client_id": f"eq.{cid}", "id": f"eq.{item_id}"})
            before = found[0] if found else None
        except Exception:  # noqa: BLE001 — sem o estado anterior, o histórico registra o pedido como veio
            before = None
        item = await update_item(cid, str(item_id), patch, user_id=uid, **({"expected_review_revision": revision} if revision else {}))
    except StudioError as exc:
        raise _http(exc) from None
    from services.studio_history import describe_patch, record_many
    await record_many(cid, str(item_id), describe_patch(changed_fields(before, patch)), actor_name=_chat_author(authorization, uid), actor_id=uid)
    return {"ok": True, "item": item}


# ---------------------------------------------------------------- Briefing (porta de entrada dos pedidos)

async def _brief_team(authorization: str | None, cid: str) -> bool:
    """Equipe que aprova e distribui briefing: Mugô (admin/gestora da conta) ou quem tem "Aprovar internamente"."""
    if await is_agency_user(authorization, cid):
        return True
    from services.team_access import member_access
    access = await member_access(cid, await require_user_id(authorization))
    return "tasks.approve" in set((access or {}).get("codes") or [])


async def _brief_team_only(authorization: str | None, cid: str) -> None:
    if not await _brief_team(authorization, cid):
        raise HTTPException(status_code=403, detail="Só a equipe aprova e distribui o briefing.")


def _brief_http(exc: StudioError) -> HTTPException:
    known = {"BRIEF_NOT_FOUND": 404, "BRIEF_NOT_APPROVED": 409, "DESTINATION_INVALID": 422, "ROLE_INVALID": 422, "BRIEF_SAVE_FAILED": 503}
    if exc.code in known:
        return HTTPException(status_code=known[exc.code], detail=str(exc))
    return _http(exc)


class BriefInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request: str = Field(min_length=3, max_length=4000)
    links: List[str] = Field(default_factory=list, max_length=10)


class BriefPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: Optional[str] = Field(default=None, max_length=120)
    summary: Optional[str] = Field(default=None, max_length=400)
    objective: Optional[str] = Field(default=None, max_length=300)
    key_message: Optional[str] = Field(default=None, max_length=300)
    audience: Optional[str] = Field(default=None, max_length=300)
    deadline: Optional[date] = None
    goal: Optional[str] = Field(default=None, max_length=240)
    client_summary: Optional[str] = Field(default=None, max_length=400)
    deliverables: Optional[List[str]] = Field(default=None, max_length=6)
    avoid: Optional[List[str]] = Field(default=None, max_length=4)
    status: Optional[Literal["arquivado", "pronto"]] = None


class BriefRegenerate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    instruction: Optional[str] = Field(default=None, max_length=600)


class BriefTaskInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: Literal["designer", "trafego", "estrategista", "desenvolvedor", "social_media", "redator", "produtor", "cliente", "dono"]
    assignee_user_id: Optional[UUID] = None
    assignee_name: Optional[str] = Field(default=None, max_length=80)
    due_date: Optional[date] = None
    note: Optional[str] = Field(default=None, max_length=600)


@router.get("/briefs")
async def read_briefs(client_id: str, authorization: str | None = Header(default=None)):
    from services.studio_briefs import DESTINATIONS, list_briefs
    from services.studio_briefing_send import ROLES
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    team = await _brief_team(authorization, cid)
    return {"briefs": await list_briefs(cid, team=team), "team": team, "destinations": DESTINATIONS, "roles": ROLES}


@router.post("/briefs", status_code=201)
async def create_brief_route(client_id: str, body: BriefInput, authorization: str | None = Header(default=None)):
    """Qualquer pessoa da empresa abre o pedido; do cliente, fica aguardando a equipe aprovar."""
    from services.studio_briefs import create_brief
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    team = await _brief_team(authorization, cid)
    try:
        brief = await create_brief(cid, request=body.request, links=body.links, user_id=uid,
                                   author=_chat_author(authorization, uid) or ("Equipe Mugô" if team else "Cliente"), team=team)
    except StudioError as exc:
        raise _brief_http(exc) from None
    return {"brief": brief}


@router.get("/briefs/{brief_id}")
async def read_brief(client_id: str, brief_id: UUID, authorization: str | None = Header(default=None)):
    from services.studio_briefs import get_brief
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    try:
        return {"brief": await get_brief(cid, str(brief_id), team=await _brief_team(authorization, cid))}
    except StudioError as exc:
        raise _brief_http(exc) from None


@router.patch("/briefs/{brief_id}")
async def edit_brief(client_id: str, brief_id: UUID, body: BriefPatch, authorization: str | None = Header(default=None)):
    from services.studio_briefs import update_brief
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    try:
        return {"brief": await update_brief(cid, str(brief_id), body.model_dump(mode="json", exclude_unset=True))}
    except StudioError as exc:
        raise _brief_http(exc) from None


@router.post("/briefs/{brief_id}/regenerate")
async def regenerate_brief(client_id: str, brief_id: UUID, body: Optional[BriefRegenerate] = None, authorization: str | None = Header(default=None)):
    from services.studio_briefs import regenerate
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    try:
        return {"brief": await regenerate(cid, str(brief_id), body.instruction if body else None)}
    except StudioError as exc:
        raise _brief_http(exc) from None


@router.post("/briefs/{brief_id}/approve")
async def approve_brief(client_id: str, brief_id: UUID, authorization: str | None = Header(default=None)):
    from services.studio_briefs import approve
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    try:
        return {"brief": await approve(cid, str(brief_id), user_id=await require_user_id(authorization))}
    except StudioError as exc:
        raise _brief_http(exc) from None


@router.post("/briefs/{brief_id}/send/{destination}")
async def send_brief(client_id: str, brief_id: UUID, destination: Literal["social_media", "midia_on", "clipping", "redacao", "criadores"],
                     authorization: str | None = Header(default=None)):
    """Leva o briefing para a tela escolhida (a falha de um destino volta escrita no próprio destino)."""
    from services.studio_briefs import send_to
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    try:
        return {"brief": await send_to(cid, str(brief_id), destination, user_id=await require_user_id(authorization))}
    except StudioError as exc:
        raise _brief_http(exc) from None


@router.post("/briefs/{brief_id}/tasks", status_code=201)
async def brief_task(client_id: str, brief_id: UUID, body: BriefTaskInput, authorization: str | None = Header(default=None)):
    from services.studio_briefs import create_person_task
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    try:
        return {"brief": await create_person_task(cid, str(brief_id), role=body.role, user_id=await require_user_id(authorization),
                                                  assignee_user_id=str(body.assignee_user_id) if body.assignee_user_id else None,
                                                  assignee_name=body.assignee_name, due_date=body.due_date.isoformat() if body.due_date else None,
                                                  note=body.note)}
    except StudioError as exc:
        raise _brief_http(exc) from None


@router.post("/briefs/{brief_id}/forward/redacao")
async def brief_forward_redacao(client_id: str, brief_id: UUID, body: BriefTaskInput,
                                authorization: str | None = Header(default=None)):
    from services.studio_briefs import forward_redacao
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    await require_client_role(cid, authorization, allowed_roles=("agency_admin", "client_admin"))
    try:
        return await forward_redacao(cid, str(brief_id), role=body.role, user_id=await require_user_id(authorization),
                                     assignee_user_id=str(body.assignee_user_id) if body.assignee_user_id else None,
                                     assignee_name=body.assignee_name, due_date=body.due_date.isoformat() if body.due_date else None,
                                     note=body.note)
    except StudioError as exc:
        raise _brief_http(exc) from None


class BriefingSendInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: Literal["designer", "trafego", "estrategista", "desenvolvedor", "social_media", "redator", "produtor", "cliente", "dono"]
    assignee_user_id: Optional[UUID] = None
    assignee_name: Optional[str] = Field(default=None, max_length=80)
    due_date: Optional[date] = None
    note: Optional[str] = Field(default=None, max_length=600)


@router.post("/calendar/items/{item_id}/briefing/send", status_code=201)
async def send_item_briefing(client_id: str, item_id: UUID, body: BriefingSendInput, authorization: str | None = Header(default=None)):
    """Manda o briefing da peça para alguém (designer, tráfego, redator…): vira tarefa dela, só com o que a função precisa."""
    from services.studio_briefing_send import send_briefing
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    try:
        task = await send_briefing(cid, str(item_id), role=body.role, user_id=uid,
                                   assignee_user_id=str(body.assignee_user_id) if body.assignee_user_id else None,
                                   assignee_name=body.assignee_name, due_date=body.due_date.isoformat() if body.due_date else None,
                                   note=body.note, actor_name=_chat_author(authorization, uid) or "Equipe Mugô")
    except StudioError as exc:
        if exc.code == "ROLE_INVALID":
            raise HTTPException(status_code=422, detail=str(exc)) from None
        raise _http(exc) from None
    return {"task": task}


class SuggestionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: Optional[str] = Field(default=None, max_length=1500)


@router.post("/calendar/items/{item_id}/suggestion")
async def make_suggestion(client_id: str, item_id: UUID, body: Optional[SuggestionInput] = None,
                          authorization: str | None = Header(default=None)):
    """Equipe: a IA prepara (de novo) a versão ajustada do post a partir do pedido do cliente."""
    from services.studio_agents import suggest_adjustment
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        suggestion = await suggest_adjustment(cid, str(item_id), body.note if body else None)
    except StudioError as exc:
        raise _http(exc) from None
    if not suggestion:
        raise HTTPException(status_code=422, detail="Sem pedido de ajuste neste post para a IA atender. Escreva o que mudar.")
    return {"suggestion": suggestion}


@router.post("/calendar/items/{item_id}/suggestion/apply")
async def apply_item_suggestion(client_id: str, item_id: UUID, authorization: str | None = Header(default=None)):
    """Equipe: aplica a sugestão da IA no post (gancho, legenda, roteiro e briefing visual)."""
    from services.studio_agents import apply_suggestion
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    uid = await require_user_id(authorization)
    try:
        return {"item": await apply_suggestion(cid, str(item_id), user_id=uid)}
    except StudioError as exc:
        if exc.code == "SUGGESTION_NOT_FOUND":
            raise HTTPException(status_code=404, detail=str(exc)) from None
        raise _http(exc) from None


@router.delete("/calendar/items/{item_id}/suggestion")
async def drop_item_suggestion(client_id: str, item_id: UUID, authorization: str | None = Header(default=None)):
    from services.studio_agents import dismiss_suggestion
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    await dismiss_suggestion(cid, str(item_id))
    return {"ok": True}


class ItemDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: Literal["aprovado", "rejeitado"]
    review_note: Optional[str] = Field(default=None, max_length=1000)
    review_revision: Optional[str] = Field(default=None, max_length=80)


@router.post("/calendar/items/{item_id}/decision")
async def decide_item(client_id: str, item_id: UUID, body: ItemDecisionInput, authorization: str | None = Header(default=None)):
    """Aprovar ou pedir ajuste num post. Basta poder ver o Calendário (o mesmo que o link de aprovação já permite):
    o cliente com acesso só de leitura também aprova e pede ajuste, sem ganhar a edição das pautas."""
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    patch = body.model_dump(mode="json", exclude_none=True, exclude={"review_revision"})
    from services.final_piece_capture import panel_before, record
    before = await panel_before(cid, str(item_id), body.review_revision)
    try:
        if not await is_agency_user(authorization):
            item = await client_edit(cid, str(item_id), patch, user_id=uid, actor_name=_chat_author(authorization, uid) or "O cliente pelo painel")
        else:
            item = await update_item(cid, str(item_id), patch, user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None
    await record(cid, str(item_id), before, item, viewed=body.review_revision, status=body.status,
                 actor_id=uid, comment=body.review_note)
    return {"ok": True, "item": item}


class ScheduleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    now: bool = False


@router.post("/calendar/items/{item_id}/schedule")
async def schedule_item(client_id: str, item_id: UUID, body: Optional[ScheduleInput] = None, authorization: str | None = Header(default=None)):
    """Depois da aprovação do cliente, a equipe valida o agendamento na data e horário do post (ou publica agora)."""
    from services.studio_calendar import confirm_schedule
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    uid = await require_user_id(authorization)
    now = bool(body and body.now)
    try:
        item = await confirm_schedule(cid, str(item_id), user_id=uid, now=now)
    except StudioError as exc:
        if exc.code == "SCHEDULE_ART_INVALID":
            raise HTTPException(status_code=422, detail=f"Não dá para publicar sozinho: {exc}") from None
        raise _http(exc) from None
    from services.studio_history import _when, record
    await record(cid, str(item_id), "pediu para publicar agora" if now else f"agendou a publicação para {_when((item or {}).get('scheduled_at'))}".strip(),
                 actor_name=_chat_author(authorization, uid), actor_id=uid)
    return {"ok": True, "item": item}


@router.post("/calendar/items/{item_id}/publish/retry")
async def publish_retry(client_id: str, item_id: UUID, authorization: str | None = Header(default=None)):
    """Depois de corrigir o link da arte, a pauta volta para a fila de publicação."""
    from services.ig_publish import retry
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        item = await retry(cid, str(item_id))
    except StudioError as exc:
        raise _http(exc) from None
    from services.studio_history import record
    uid = await require_user_id(authorization)
    await record(cid, str(item_id), "colocou de novo na fila de publicação", actor_name=_chat_author(authorization, uid), actor_id=uid)
    return {"ok": True, "item": item}


class ArtUploadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content_type: Literal["image/jpeg", "video/mp4", "video/quicktime"]


@router.post("/calendar/art/upload")
async def new_art_upload_target(client_id: str, body: ArtUploadInput, authorization: str | None = Header(default=None)):
    """Arte enviada antes de a pauta existir (criação): vai para a pasta "nova" da empresa; o link entra na pauta ao salvar."""
    from services.studio_art import upload_target
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        return await upload_target(cid, "", body.content_type)
    except StudioError as exc:
        raise _http(exc) from None


ERRORS.update({
    "ART_LINK_INVALID": (422, "Cole um link de arquivo do Google Drive ou um link de visualização do Canva."),
    "ART_LINK_FOLDER": (422, "Esse é o link de uma pasta do Drive. Use o link do arquivo (botão direito no arquivo → Compartilhar → Copiar link)."),
    "MUGO_IA_ACTION_NOT_FOUND": (404, "Proposta não encontrada."),
    "MUGO_IA_REVIEW_STALE": (409, "O conteúdo mudou depois desta proposta. Peça uma nova."),
    "MUGO_IA_ACTION_INVALID": (422, "Essa proposta não pode ser criada."),
    "ART_LINK_PRIVATE": (422, "O link não está público. No Drive/Canva, compartilhe como \"qualquer pessoa com o link pode ver\" e tente de novo."),
    "ART_LINK_UNREADABLE": (422, "Não deu para ler a arte desse link. Baixe o arquivo e arraste aqui."),
    "ART_LINK_BLOCKED": (422, "O Canva não liberou a leitura automática deste design. Baixe no Canva (Compartilhar → Baixar) e arraste o arquivo aqui."),
    "ART_LINK_TOO_LARGE": (413, "Arquivo maior que 200 MB."),
})


class ArtImportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=12, max_length=1000)
    item_id: Optional[UUID] = None


@router.post("/calendar/art/import")
async def import_art_from_link(client_id: str, body: ArtImportInput, authorization: str | None = Header(default=None)):
    """Traz a arte de um link do Drive/Canva para o Storage: aparece na prévia, na aprovação e publica sozinho."""
    from services.studio_art_import import import_art
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        return await import_art(cid, body.url, str(body.item_id) if body.item_id else None)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/calendar/items/{item_id}/art/upload")
async def art_upload_target(client_id: str, item_id: UUID, body: ArtUploadInput, authorization: str | None = Header(default=None)):
    """Link assinado para o navegador enviar a arte (JPG/MP4) direto ao Storage; devolve também o link público."""
    from services.studio_art import upload_target
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        return await upload_target(cid, str(item_id), body.content_type)
    except StudioError as exc:
        raise _http(exc) from None


MEMBERS = ("agency_admin", "client_admin", "viewer", "owner", "admin")


class CommentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=1, max_length=2000)


@router.get("/calendar/items/{item_id}/comments")
async def read_item_comments(client_id: str, item_id: UUID, authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    try:
        return {"comments": await list_comments(cid, str(item_id), agency=await is_agency_user(authorization))}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/calendar/items/{item_id}/comments", status_code=201)
async def write_item_comment(client_id: str, item_id: UUID, body: CommentInput, authorization: str | None = Header(default=None)):
    # Qualquer pessoa da empresa comenta (inclusive leitor); o post precisa estar visível para ela.
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    try:
        comment = await add_comment(cid, str(item_id), body.body, agency=await is_agency_user(authorization), user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None
    return {"ok": True, "comment": comment}


# ---------------------------------------------------------------- referências da marca

ERRORS.update({
    "REFERENCE_URL_INVALID": (422, "Cole um link completo começando com https:// (Instagram, Pinterest, Drive...)."),
    "REFERENCE_TYPE_INVALID": (422, "Envie uma imagem JPG, PNG ou WEBP."),
    "REFERENCE_NOT_FOUND": (404, "Referência não encontrada."),
})


class ReferenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=12, max_length=2000)
    note: Optional[str] = Field(default=None, max_length=500)
    kind: Literal["link", "arte"] = "link"


class ReferenceUploadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content_type: Literal["image/jpeg", "image/png", "image/webp"]


@router.get("/references")
async def read_references(client_id: str, authorization: str | None = Header(default=None)):
    from services.studio_references import list_references
    cid = await require_client_read(client_id, authorization)
    uid = await require_user_id(authorization)
    agency = await is_agency_user(authorization)
    rows = await list_references(cid)
    await _local_read_media_guard(cid, authorization, rows, family="references")
    return {"references": [{**{k: v for k, v in r.items() if k != "author_id"},
                            "can_delete": agency or str(r.get("author_id") or "") == uid} for r in rows]}


@router.post("/references", status_code=201)
async def write_reference(client_id: str, body: ReferenceInput, authorization: str | None = Header(default=None)):
    # Qualquer pessoa da empresa (inclusive leitor) pode mandar referência.
    from services.studio_references import add_reference
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    try:
        row = await add_reference(cid, url=body.url, note=body.note, kind=body.kind,
                                  agency=await is_agency_user(authorization), user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None
    return {"ok": True, "reference": {k: v for k, v in row.items() if k != "author_id"}}


@router.post("/references/upload")
async def reference_upload_target(client_id: str, body: ReferenceUploadInput, authorization: str | None = Header(default=None)):
    from services.studio_references import upload_target
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    try:
        return await upload_target(cid, body.content_type)
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/calendar/items/{item_id}/references")
async def read_item_references(client_id: str, item_id: UUID, authorization: str | None = Header(default=None)):
    from services.studio_comments import _item
    from services.studio_references import list_references
    cid = await require_client_read(client_id, authorization)
    uid = await require_user_id(authorization)
    agency = await is_agency_user(authorization)
    try:
        await _item(cid, str(item_id), agency=agency)  # cliente só vê referência de post que pode ver
    except StudioError as exc:
        raise _http(exc) from None
    rows = await list_references(cid, str(item_id))
    await _local_read_media_guard(cid, authorization, rows, family="references")
    return {"references": [{**{k: v for k, v in r.items() if k != "author_id"},
                            "can_delete": agency or str(r.get("author_id") or "") == uid} for r in rows]}


@router.post("/calendar/items/{item_id}/references", status_code=201)
async def write_item_reference(client_id: str, item_id: UUID, body: ReferenceInput, authorization: str | None = Header(default=None)):
    from services.studio_comments import _item
    from services.studio_references import add_reference
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    agency = await is_agency_user(authorization)
    try:
        item = await _item(cid, str(item_id), agency=agency)
        row = await add_reference(cid, url=body.url, note=body.note, kind=body.kind, agency=agency, user_id=uid, item=item)
    except StudioError as exc:
        raise _http(exc) from None
    return {"ok": True, "reference": {k: v for k, v in row.items() if k != "author_id"}}


@router.delete("/references/{reference_id}")
async def remove_reference(client_id: str, reference_id: UUID, authorization: str | None = Header(default=None)):
    from services.studio_references import delete_reference
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    try:
        await delete_reference(cid, str(reference_id), agency=await is_agency_user(authorization), user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None
    return {"ok": True}


@router.delete("/calendar/items/{item_id}")
async def remove_item(client_id: str, item_id: UUID, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        await delete_item(cid, str(item_id))
    except StudioError as exc:
        raise _http(exc) from None
    return {"ok": True}


@router.delete("/calendar/items/{item_id}/approval-content")
async def remove_approval_content(client_id: str, item_id: UUID, authorization: str | None = Header(default=None)):
    """Exclusão lógica da fila: exige calendar.edit e equipe Mugô; aprovar sozinho não autoriza."""
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    uid = await require_user_id(authorization)
    try:
        await delete_approval_item(cid, str(item_id), user_id=uid, actor_name=_chat_author(authorization, uid))
    except StudioError as exc:
        raise _http(exc) from None
    return {"ok": True}


# ---------------------------------------------------------------- motores de conteúdo


ERRORS.update({
    "ITEM_TITLE_REQUIRED": (422, "Dê um título à pauta antes de pedir ajuda à IA."),
    "CHAT_EMPTY": (422, "Escreva uma pergunta."),
    "AI_RATE_LIMIT": (429, "Muitos pedidos à IA em sequência. Aguarde um minuto."),
})

AssistAction = Literal["legenda", "variacoes", "ganchos", "hashtags", "roteiro_reels", "revisar"]


class AssistItem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    format: Format = "imagem"
    title: str = Field(min_length=1, max_length=200)
    pillar: Optional[str] = Field(default=None, max_length=120)
    hook: Optional[str] = Field(default=None, max_length=400)
    caption_draft: Optional[str] = Field(default=None, max_length=4000)
    scheduled_at: Optional[str] = Field(default=None, max_length=40)


class AssistInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: AssistAction
    item: AssistItem
    instruction: Optional[str] = Field(default=None, max_length=600)
    item_id: Optional[UUID] = None  # post salvo: a IA usa as referências dele


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    messages: List[ChatMessage] = Field(min_length=1, max_length=30)


class SuggestInput(BaseModel):
    # Sem campos desde a remoção da Biblioteca (o guia em PDF saiu junto).
    # "ignore" mantém compatível um navegador com a versão anterior em cache.
    model_config = ConfigDict(extra="ignore")


@router.get("/intelligence")
async def read_intelligence(client_id: str, authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    return {"based_on": coverage(await build_content_intelligence(cid)), "actions": list(ASSIST_ACTIONS)}


@router.post("/assist")
async def run_assist(client_id: str, body: AssistInput, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        return await assist(cid, body.action, body.item.model_dump(), instruction=body.instruction,
                            item_id=str(body.item_id) if body.item_id else None)
    except StudioError as exc:
        raise _http(exc) from None


class BriefingInput(BaseModel):
    """Direcionamento opcional do briefing (como no Atendimento do iAgência)."""
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    objective: Optional[str] = Field(default=None, max_length=600)
    target_audience: Optional[str] = Field(default=None, max_length=600)
    cta: Optional[str] = Field(default=None, max_length=300)
    boldness: Optional[int] = Field(default=None, ge=1, le=5)
    references: Optional[str] = Field(default=None, max_length=600)
    request: Optional[str] = Field(default=None, max_length=600)


@router.post("/calendar/items/{item_id}/briefing")
async def make_briefing(client_id: str, item_id: UUID, body: BriefingInput, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        return await generate_briefing(cid, str(item_id), body.model_dump(exclude_none=True))
    except StudioError as exc:
        raise _http(exc) from None


class CreativeDirectionSuggestInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    current: Optional[CreativeDirectionInput] = None
    instruction: Optional[str] = Field(default=None, max_length=600)


@router.post("/calendar/items/{item_id}/creative-direction/suggest")
async def suggest_direction(client_id: str, item_id: UUID, body: Optional[CreativeDirectionSuggestInput] = None,
                            authorization: str | None = Header(default=None)):
    """Equipe: a IA sugere o Direcionamento Criativo da peça (parte do que já foi escrito). Não grava nada:
    a pessoa escolhe o que usar e salva a pauta."""
    from services.studio_engines import suggest_creative_direction
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        current = body.current.model_dump(mode="json", exclude_none=True) if body and body.current else None
        return await suggest_creative_direction(cid, str(item_id), current, body.instruction if body else None)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/strategy/chat")
async def run_strategy_chat(client_id: str, body: ChatInput, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        return await strategy_chat(cid, body.month, [m.model_dump() for m in body.messages])
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/brand-profile/suggestion")
async def read_profile_suggestion(client_id: str, authorization: str | None = Header(default=None)):
    """Sugestão mensal pendente de revisão (gerada pelo job do dia 1)."""
    from services.studio_brand_brain import pending_suggestion
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    return {"suggestion": await pending_suggestion(cid)}


class SuggestionStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["aplicada", "descartada"]


@router.post("/brand-profile/suggestion/{suggestion_id}")
async def write_profile_suggestion(client_id: str, suggestion_id: UUID, body: SuggestionStatusInput,
                                   authorization: str | None = Header(default=None)):
    from services.studio_brand_brain import resolve_suggestion
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    uid = await require_user_id(authorization)
    try:
        return await resolve_suggestion(cid, str(suggestion_id), body.status, user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/brand-profile/suggest")
async def run_profile_suggestion(client_id: str, body: SuggestInput, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        return await suggest_profile(cid)
    except StudioError as exc:
        raise _http(exc) from None


# ---------------------------------------------------------------- aprovação do cliente


ERRORS.update({
    "NO_ITEMS": (422, "Selecione ao menos uma pauta."),
    "ITEMS_INVALID": (422, "Alguma pauta não existe nesta empresa ou está rejeitada."),
    "PHONE_INVALID": (422, "Telefone inválido. Use DDD + número (fora do Brasil, comece com + e o código do país)."),
    "REQUEST_NOT_FOUND": (404, "Pedido de aprovação não encontrado ou já encerrado."),
    "LINK_UNAVAILABLE": (404, "Este link de aprovação expirou ou não está mais disponível. Peça um novo à equipe Mugô."),
    "ACTION_INVALID": (422, "Ação inválida."),
    "COMMENT_REQUIRED": (422, "Conte o que precisa mudar."),
})


def _frontend_base_url() -> str:
    return frontend_base_url()


class ApprovalInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    item_ids: List[UUID] = Field(min_length=1, max_length=200)
    contact_name: Optional[str] = Field(default=None, max_length=120)
    contact_phone: Optional[str] = Field(default=None, max_length=30)
    message: Optional[str] = Field(default=None, max_length=1000)
    contact_id: Optional[UUID] = None
    send_whatsapp: bool = False
    # Cópia da mesma mensagem (mesmo link) para a equipe Mugô cadastrada na Central de Automações.
    notify_team: bool = True


@router.get("/approvals")
async def read_approvals(client_id: str, authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    return {"requests": await list_requests(cid)}


@router.post("/approvals", status_code=201)
async def send_for_approval(client_id: str, body: ApprovalInput, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    name, phone = body.contact_name, body.contact_phone
    try:
        if body.contact_id:
            contact = next((c for c in await list_contacts(cid) if str(c["id"]) == str(body.contact_id)), None)
            if not contact:
                raise StudioError("CONTACT_NOT_FOUND")
            name, phone = contact["name"], contact["phone"]
        created = await create_request(cid, month=body.month, item_ids=[str(i) for i in body.item_ids],
                                       contact_name=name, contact_phone=phone, message=body.message, user_id=uid,
                                       app_origin=_frontend_base_url(), contact_id=str(body.contact_id) if body.contact_id else None)
    except StudioError as exc:
        raise _http(exc) from None
    from services.studio_history import record
    who = _chat_author(authorization, uid)
    for iid in body.item_ids:
        await record(cid, str(iid), f"enviou para aprovação do cliente{f' ({name})' if name else ''}", actor_name=who, actor_id=uid)
    if body.send_whatsapp and body.contact_id:
        # O link já existe; falha no WhatsApp não desfaz o pedido, só volta como aviso.
        try:
            created["whatsapp"] = await send_message(cid, "aprovacao", user_id=uid, contact_id=str(body.contact_id),
                                                     request_id=str(created["request_id"]))
        except StudioError as exc:
            created["whatsapp"] = {"status": "falhou", "detail": ERRORS.get(exc.code, (0, "Não foi possível enviar agora."))[1]}
        if body.notify_team:
            from services.studio_messages import send_approval_to_team
            created["team"] = await send_approval_to_team(cid, str(created["request_id"]), user_id=uid)
    return created


@router.delete("/approvals/{request_id}")
async def cancel_approval(client_id: str, request_id: UUID, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        await cancel_request(cid, str(request_id))
    except StudioError as exc:
        raise _http(exc) from None
    return {"ok": True}


@router.get("/approvals/pipeline")
async def read_pipeline(client_id: str, month: str, authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    try:
        result = await pipeline(cid, month)
    except StudioError as exc:
        raise _http(exc) from None
    if not await is_agency_user(authorization):
        result["items"] = [{k: v for k, v in i.items() if k != "ai_suggestion"} for i in result["items"] if i.get("stage") in CLIENT_STAGES]
        result["counts"] = {stage: (n if stage in CLIENT_STAGES else 0) for stage, n in result["counts"].items()}
    from services.final_piece_capture import revision
    result["items"] = [{**item, "review_revision": revision(item)} if item.get("stage") == "com_cliente" else item
                       for item in result["items"]]
    return result


# ---------------------------------------------------------------- contatos e mensagens (MugôZap)


ERRORS.update({
    "CONTACT_NOT_FOUND": (404, "Contato não encontrado nesta empresa."),
    "CONTACT_REQUIRED": (422, "Cadastre um contato que receba esse tipo de mensagem (aba Contatos)."),
    "LINK_NOT_RESENDABLE": (409, "Este pedido foi criado antes do lembrete existir. Gere um novo link para reenviar."),
    "NOTHING_PENDING": (409, "O cliente já respondeu todas as pautas deste pedido."),
    "NOTHING_SCHEDULED": (409, "Nenhuma pauta aprovada para esta semana."),
    "NO_PAID_DATA": (409, "Sem investimento em mídia nos últimos 7 dias."),
    "NO_RESULTS_DATA": (409, "Sem faturamento do mês anterior para montar o resumo."),
    "MUGOZAP_REQUIRED": (409, "O convite com botões só funciona pelo WhatsApp oficial da Mugô (MugôZap). Configure as variáveis MUGOZAP_* no Render."),
    "CLIENT_FIELD_NOT_ALLOWED": (403, "Você pode editar título, gancho, legenda e data; o resto fica com a equipe Mugô."),
    "CLIENT_STATUS_NOT_ALLOWED": (403, "Você pode aprovar ou pedir ajuste neste post."),
    "NO_STORE_DATA": (409, "Sem faturamento da loja nesse período (nem no indicador oficial, nem na Origem das vendas). A mensagem não sai com número faltando."),
    "DATA_MISSING": (409, "Falta um dado para montar essa mensagem. Confira as integrações antes de enviar."),
    "HEADER_IMAGE_REQUIRED": (422, "O template com arte precisa de uma imagem anexada à pauta."),
    "BUTTON_PARAM_REQUIRED": (422, "O template precisa do link de aprovação."),
    "TEMPLATE_NOT_APPROVED": (409, "O template ainda não está aprovado pela Meta no MugôZap."),
    "RECIPIENT_NOT_IN_CRM": (409, "Esse telefone não está cadastrado no CRM. Cadastre o contato no CRM e tente de novo."),
    "SEND_OUTCOME_UNKNOWN": (409, "Um envio anterior ainda não foi confirmado. Confira o histórico no CRM antes de reenviar."),
    "MUGOZAP_UNAVAILABLE": (502, "O MugôZap não respondeu. Tente novamente."),
    "MUGOZAP_NOT_CONFIGURED": (503, "O envio pelo número oficial da Mugô não está configurado no servidor. Configure no Render: " + ", ".join(MUGOZAP_ENV) + "."),
    "SEND_FAILED": (502, "O MugôZap não conseguiu enviar a mensagem."),
})

MessageKind = Literal["aprovacao", "lembrete", "agenda", "trafego", "resultados", "semanal", "convite"]
Receives = Literal["conteudo", "trafego", "resultados"]


class ContactInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=8, max_length=30)
    role: Optional[str] = Field(default=None, max_length=80)
    receives: List[Receives] = Field(default_factory=lambda: ["conteudo"], min_length=1, max_length=3)
    is_primary: bool = False


class MessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: MessageKind
    contact_id: Optional[UUID] = None
    request_id: Optional[UUID] = None
    overrides: Dict[str, str] = Field(default_factory=dict, max_length=4)


def _message_args(body: MessageInput) -> Dict[str, Any]:
    return {"contact_id": str(body.contact_id) if body.contact_id else None,
            "request_id": str(body.request_id) if body.request_id else None,
            "overrides": {k: v[:300] for k, v in body.overrides.items()}}


@router.get("/contacts")
async def read_contacts(client_id: str, authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    return {"contacts": await list_contacts(cid), "whatsapp_channel": whatsapp_channel(), "whatsapp_missing": mugozap_missing()}


@router.post("/contacts", status_code=201)
async def add_contact(client_id: str, body: ContactInput, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    try:
        return {"ok": True, "contact": await save_contact(cid, body.model_dump(), user_id=uid)}
    except StudioError as exc:
        raise _http(exc) from None


@router.put("/contacts/{contact_id}")
async def edit_contact(client_id: str, contact_id: UUID, body: ContactInput, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    try:
        return {"ok": True, "contact": await save_contact(cid, body.model_dump(), user_id=uid, contact_id=str(contact_id))}
    except StudioError as exc:
        raise _http(exc) from None


@router.delete("/contacts/{contact_id}")
async def remove_contact(client_id: str, contact_id: UUID, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        await delete_contact(cid, str(contact_id))
    except StudioError as exc:
        raise _http(exc) from None
    return {"ok": True}


@router.get("/brand-context")
async def brand_context(client_id: str, authorization: str | None = Header(default=None)):
    """O que a IA de Calendário, Redação, Mídia On e Clipping sabe da marca, num lugar só (só a equipe)."""
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    from services.studio_intelligence import build_content_intelligence
    intel = await build_content_intelligence(cid)
    return {k: intel.get(k) for k in ("marca", "negocio", "aprendizados", "campanhas_ativas", "plano_de_midia", "calendario_do_mes",
                                      "clipping", "referencias_do_cliente", "metas_do_mes", "lacunas")}


@router.get("/messages")
async def read_messages(client_id: str, request_id: UUID | None = None, authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    return {"messages": await list_messages(cid, request_id=str(request_id) if request_id else None), "templates": sorted(TEMPLATES),
            "whatsapp_channel": whatsapp_channel(), "whatsapp_missing": mugozap_missing()}


@router.post("/messages/preview")
async def preview_message(client_id: str, body: MessageInput, authorization: str | None = Header(default=None)):
    # Prévia chama a IA para a frase de destaque: mesma permissão de quem envia.
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        return public_preview(await build_message(cid, body.kind, **_message_args(body)))
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/messages/send")
async def send_studio_message(client_id: str, body: MessageInput, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    uid = await require_user_id(authorization)
    try:
        return {"ok": True, **await send_message(cid, body.kind, user_id=uid, **_message_args(body))}
    except StudioError as exc:
        raise _http(exc) from None


# ---------------------------------------------------------------- Mídia On


ERRORS.update({
    "BUDGET_INVALID": (422, "Informe uma verba maior que zero."),
    "ALLOCATION_INVALID": (422, "A divisão por canal precisa somar a verba do mês."),
    "OBJECTIVE_INVALID": (422, "Objetivo inválido."),
    "OBJECTIVE_PARAMETERS_INVALID": (422, "Os parâmetros informados não são válidos para este objetivo."),
    "SCENARIO_INVALID": (422, "Cenário inválido."),
    "MARGIN_INVALID": (422, "A margem precisa estar entre 2% e 95%."),
    "STRATEGY_TOO_LARGE": (413, "Estratégia grande demais para salvar."),
    "STRATEGY_NOT_FOUND": (404, "Estratégia não encontrada nesta empresa."),
    "NO_PAID_HISTORY": (409, "Sem histórico de Meta Ads e Google Ads nos últimos 90 dias. Informe a verba do mês para montar o plano "
                             "com os dados da loja e referências de mercado."),
    "DISTRIBUTION_INVALID": (422, "Modo de distribuição inválido."),
    "MIGRATION_054_PENDING": (503, "Falta aplicar a migration 000054 (planos do Mídia On) no Supabase."),
    "MIGRATION_055_PENDING": (503, "Falta aplicar a migration 000055 (estratégia no plano) no Supabase."),
    "MIGRATION_056_PENDING": (503, "Falta aplicar a migration 000056 (histórico de estratégias) no Supabase."),
    "HISTORY_SAVE_FAILED": (502, "Não foi possível gravar a estratégia no histórico."),
})

Objective = Literal["vendas", "leads", "trafego", "alcance", "retencao", "remarketing"]
Channel = Literal["meta", "google_ads"]


class StrategyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    objective: Objective = "vendas"
    margin: Optional[float] = Field(default=None, gt=0, lt=1)
    budget: Optional[float] = Field(default=None, gt=0, le=100000000)
    distribution: Literal["equilibrado", "hiperfoco"] = "equilibrado"
    briefing: Optional[str] = Field(default=None, max_length=2000)
    with_narrative: bool = True
    objective_parameters: Dict[str, float] = Field(default_factory=dict)


class PlanInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    objective: Objective
    scenario: Literal["ritmo_atual", "meta", "eficiencia", "personalizado"]
    budget: float = Field(gt=0, le=100000000)
    allocation: Dict[Channel, float]
    margin: Optional[float] = Field(default=None, gt=0, lt=1)
    strategy: Dict[str, Any] = Field(default_factory=dict)
    notes: Optional[str] = Field(default=None, max_length=2000)
    status: Literal["rascunho", "aprovado"] = "rascunho"
    objective_parameters: Dict[str, float] = Field(default_factory=dict)


@router.post("/media/strategy")
async def run_media_strategy(client_id: str, body: StrategyInput, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)  # cliente vê o plano salvo; gerar e mudar verba é da Mugô
    uid = await require_user_id(authorization)
    try:
        strategy = await build_strategy(cid, month=body.month, objective=body.objective, margin=body.margin, custom_budget=body.budget,
                                        distribution=body.distribution, briefing=body.briefing,
                                        objective_parameters=body.objective_parameters)
    except StudioError as exc:
        raise _http(exc) from None
    except Exception as exc:  # erro inesperado: registra no log do Render e devolve mensagem clara (nunca a genérica)
        import traceback
        print(f"[media][strategy] erro_inesperado client={cid} tipo={exc.__class__.__name__}\n{traceback.format_exc()[-2000:]}")
        raise HTTPException(status_code=500, detail="Não foi possível calcular a estratégia agora (erro interno, já registrado no log). "
                                                    "Tente de novo em instantes; se repetir, avise com o horário.") from None
    strategy["narrative"] = None
    if body.with_narrative:
        try:
            strategy["narrative"] = await media_narrative(cid, strategy)
        except StudioError as exc:
            # Os números valem sem a leitura da IA; a tela avisa e oferece tentar de novo.
            strategy["narrative_error"] = ERRORS.get(exc.code, (0, "A leitura da IA não veio agora."))[1]
    # Toda estratégia gerada fica gravada: sair da página não perde a última.
    record = await record_strategy(cid, strategy, objective=body.objective, margin=body.margin, custom_budget=body.budget, user_id=uid)
    strategy["strategy_id"], strategy["generated_at"] = record.get("id"), record.get("created_at")
    if not record["saved"]:
        strategy["history_warning"] = ERRORS.get(record["reason"], (0, "Não foi possível gravar a estratégia no histórico."))[1]
    return strategy


@router.get("/media/strategies")
async def read_media_strategies(client_id: str, month: str, authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    await _agency_only(authorization)  # rascunhos de estratégia são da Mugô; o cliente vê só o plano salvo
    try:
        return {"strategies": await list_strategies(cid, month)}
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/media/strategies/{strategy_id}")
async def read_media_strategy(client_id: str, strategy_id: UUID, authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    await _agency_only(authorization)  # rascunhos de estratégia são da Mugô; o cliente vê só o plano salvo
    try:
        return await get_strategy(cid, str(strategy_id))
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/media/plan")
async def read_media_plan(client_id: str, month: str, authorization: str | None = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    try:
        return await plan_vs_actual(cid, month)
    except StudioError as exc:
        raise _http(exc) from None


@router.put("/media/plan")
async def write_media_plan(client_id: str, body: PlanInput, authorization: str | None = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)  # cliente vê o plano salvo; gerar e mudar verba é da Mugô
    uid = await require_user_id(authorization)
    try:
        return {"ok": True, "plan": await save_plan(cid, body.month, body.model_dump(mode="json"), user_id=uid)}
    except StudioError as exc:
        raise _http(exc) from None


# Rotas públicas: o token do link é a credencial. Sem sessão, sem client_id na URL.
public_router = APIRouter(prefix="/api/public/approvals", tags=["studio-public"])


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["aprovado", "ajuste_solicitado"]
    comment: Optional[str] = Field(default=None, max_length=1000)
    reviewer_name: Optional[str] = Field(default=None, max_length=120)
    review_revision: Optional[str] = Field(default=None, max_length=80)


public_reports_router = APIRouter(prefix="/api/public/reports", tags=["studio-public"])


@public_reports_router.get("/{token}")
async def public_monthly_report(token: str):
    """Relatório do mês pelo link (sem login). Só mês liberado; o link some se o mês voltar para rascunho."""
    from services.monthly_report import public
    try:
        return await public(token)
    except StudioError as exc:
        raise _http(exc) from None


@public_router.get("/{token}")
async def public_approval(token: str, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return await public_view(token)
    except StudioError as exc:
        raise _http(exc) from None


@public_router.post("/{token}/items/{item_id}")
async def public_approval_decide(token: str, item_id: UUID, body: DecisionInput):
    try:
        return await public_decide(token, str(item_id), action=body.action, comment=body.comment,
                                   reviewer_name=body.reviewer_name, **({"review_revision": body.review_revision} if body.review_revision else {}))
    except StudioError as exc:
        raise _http(exc) from None


# ---------------------------------------------------------------- engajamento no Instagram (tipo ManyChat)


class EngagementReply(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1000)
    direct: bool = False
    ai_original: Optional[str] = Field(default=None, max_length=1000)  # o que a IA sugeriu, se a resposta nasceu dela


class EngagementRule(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    keywords: List[str] = Field(min_length=1, max_length=20)
    media_id: Optional[str] = Field(default=None, pattern=r"^[0-9]{5,40}$")
    public_reply: Optional[str] = Field(default=None, max_length=300)
    dm_message: Optional[str] = Field(default=None, max_length=1000)
    # Oi no Direct escrito pela IA no tom do perfil da marca; dm_message vira o que a mensagem precisa levar (link etc.).
    ai_greeting: bool = False
    active: bool = False


def _rule_row(body: EngagementRule) -> Dict[str, Any]:
    keywords = [k.strip()[:60] for k in body.keywords if k.strip()]
    if not keywords or not (body.public_reply or body.dm_message or body.ai_greeting):
        raise HTTPException(422, "Informe pelo menos uma palavra-chave e uma resposta (pública, no Direct ou o oi feito pela IA).")
    return {"name": body.name, "keywords": keywords, "media_id": body.media_id or None,
            "public_reply": body.public_reply or None, "dm_message": body.dm_message or None,
            "ai_greeting": body.ai_greeting, "active": body.active}


ERRORS.update({
    "IG_NOT_CONNECTED": (409, "Conecte o Instagram desta marca em Integrações."),
    "IG_PERMISSION_MISSING": (409, "Falta permissão no Meta: reconecte o Instagram da marca em Integrações para liberar respostas e Direct."),
    "IG_PAGE_NOT_FOUND": (409, "Não achei a página do Facebook ligada a este Instagram. Reconecte a marca escolhendo a página."),
    "IG_SEND_FAILED": (502, "O Instagram recusou o envio agora. Tente de novo em instantes."),
    "DIRECT_WINDOW_CLOSED": (422, "O Instagram só permite Direct até 7 dias depois do comentário."),
    "COMMENT_NOT_FOUND": (404, "Comentário não encontrado nesta marca."),
    "ART_TYPE_INVALID": (422, "Envie a arte em JPG (imagem) ou MP4/MOV (vídeo)."),
    "STORAGE_NOT_CONFIGURED": (503, "Armazenamento de arquivos não configurado no servidor."),
    "STORAGE_UPLOAD_FAILED": (502, "Não foi possível preparar o envio do arquivo. Tente de novo."),
    "SCHEDULE_NEEDS_APPROVAL": (409, "Só dá para agendar um post aprovado pelo cliente."),
    "SCHEDULE_IN_PAST": (409, "O horário do post já passou. Clique em Publicar agora ou ajuste a data e o horário."),
    "REPLY_EMPTY": (422, "Escreva a resposta."),
})


@router.get("/engagement/replies")
async def engagement_replies(client_id: str, days: int = Query(default=30, ge=1, le=90), authorization: str | None = Header(default=None)):
    from services.ig_engagement import replies_by_post
    # Visível ao cliente também: o que a marca respondeu em cada publicação.
    cid = await require_client_read(client_id, authorization)
    return await replies_by_post(cid, days=days)


@router.get("/engagement/comments")
async def engagement_inbox(client_id: str, open_only: bool = True, authorization: str | None = Header(default=None)):
    from services.ig_engagement import get_settings, inbox, last_ai_run
    # Visível ao cliente: caixa da própria marca (o que a IA respondeu, o que está em revisão).
    cid = await require_client_read(client_id, authorization)
    return {**await inbox(cid, only_open=open_only), "settings": await get_settings(cid), "last_ai_run": await last_ai_run(cid)}


class EngagementSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ai_autoreply: Optional[bool] = None
    reply_tone: Optional[str] = Field(default=None, max_length=500)


@router.put("/engagement/settings")
async def engagement_settings(client_id: str, body: EngagementSettings, authorization: str | None = Header(default=None)):
    from services.ig_engagement import save_settings
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    return await save_settings(cid, user_id=uid, ai_autoreply=body.ai_autoreply, reply_tone=body.reply_tone,
                               set_tone="reply_tone" in body.model_fields_set)


class DirectSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    welcome_enabled: Optional[bool] = None
    welcome_followers_only: Optional[bool] = None
    welcome_content: Optional[str] = Field(default=None, max_length=1000)
    ai_enabled: Optional[bool] = None


@router.get("/engagement/direct")
async def engagement_direct(client_id: str, authorization: str | None = Header(default=None)):
    from services.ig_direct import overview
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    return await overview(cid)


@router.put("/engagement/direct/settings")
async def engagement_direct_settings(client_id: str, body: DirectSettings, authorization: str | None = Header(default=None)):
    from services.ig_direct import save_settings, subscribe_page
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    changes = body.model_dump(exclude_unset=True)
    settings = await save_settings(cid, user_id=uid, **changes)
    subscribed: Optional[str] = None
    if settings["welcome_enabled"] or settings["ai_enabled"]:
        try:  # liga a página ao webhook do app (idempotente)
            await subscribe_page(cid)
            subscribed = "ok"
        except StudioError as exc:
            subscribed = exc.code
    return {"settings": settings, "subscribed": subscribed}


@router.post("/engagement/refresh")
async def engagement_refresh(client_id: str, authorization: str | None = Header(default=None)):
    from services.ig_engagement import capabilities, credentials, refresh_comments
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        creds = await credentials(cid)
        return {"comments": await refresh_comments(cid, creds=creds), "can": capabilities(creds["scopes"])}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/engagement/comments/{comment_id}/suggest")
async def engagement_suggest(client_id: str, comment_id: str, authorization: str | None = Header(default=None)):
    from services.ig_engagement import suggest_reply
    from services.studio_engines import throttle
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        throttle(cid)
        return await suggest_reply(cid, comment_id)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/engagement/comments/{comment_id}/reply")
async def engagement_reply(client_id: str, comment_id: str, body: EngagementReply, authorization: str | None = Header(default=None)):
    from services.ig_engagement import manual_reply
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    try:
        return await manual_reply(cid, comment_id, body.text, actor=f"equipe:{uid}", direct=body.direct, ai_original=body.ai_original)
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/engagement/rules")
async def engagement_rules(client_id: str, authorization: str | None = Header(default=None)):
    from services.ig_engagement import autoreply_enabled, list_rules, rule_stats
    # Gatilhos: equipe Mugô e admin da própria empresa (WRITERS); viewer não vê nem mexe.
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        stats = await rule_stats(cid)
    except Exception as exc:  # noqa: BLE001 — a contagem nunca derruba a lista de gatilhos
        print(f"[engagement] rule_stats client_id={cid} error_type={exc.__class__.__name__}")
        stats = {}
    return {"rules": await list_rules(cid), "stats": stats, "autoreply_enabled": autoreply_enabled()}


@router.post("/engagement/rules", status_code=201)
async def engagement_rule_create(client_id: str, body: EngagementRule, authorization: str | None = Header(default=None)):
    from services.ig_engagement import RULES
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    row = await sb_insert(RULES, {"client_id": cid, "created_by": uid, **_rule_row(body)})
    return {"rule": row}


@router.put("/engagement/rules/{rule_id}")
async def engagement_rule_update(client_id: str, rule_id: UUID, body: EngagementRule, authorization: str | None = Header(default=None)):
    from services.ig_engagement import RULES
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    rows = await sb_update(RULES, filters={"client_id": f"eq.{cid}", "id": f"eq.{rule_id}"},
                           patch={**_rule_row(body), "updated_at": datetime.now(timezone.utc).isoformat()})
    if not rows:
        raise HTTPException(404, "Gatilho não encontrado.")
    return {"rule": rows[0]}


@router.delete("/engagement/rules/{rule_id}")
async def engagement_rule_delete(client_id: str, rule_id: UUID, authorization: str | None = Header(default=None)):
    from services.ig_engagement import RULES
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    rows = await sb_delete(RULES, filters={"client_id": f"eq.{cid}", "id": f"eq.{rule_id}"})
    if not rows:
        raise HTTPException(404, "Gatilho não encontrado.")
    return {"ok": True}


@router.post("/engagement/rules/run")
async def engagement_rules_run(client_id: str, authorization: str | None = Header(default=None)):
    """Roda os gatilhos agora (o job faz o mesmo a cada 5 min). Sem IG_AUTOREPLY_ENABLED=true, só simula."""
    from services.ig_engagement import run_rules
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        return await run_rules(cid)
    except StudioError as exc:
        raise _http(exc) from None


# ---------------------------------------------------------------- relatório social do mês

ERRORS.update({
    "REPORT_NOT_BUILT": (404, "O relatório deste mês ainda não foi gerado."),
})


# Internal preview in the existing report area. No client/public release yet.
class StrategicNoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: Literal["executive","performance","consumer","market","next_steps"]
    body: str = Field(max_length=3000)


ERRORS.update({
    "STRATEGIC_REPORT_NOT_FOUND": (404,"Análise concluída não encontrada nesta empresa."),
    "STRATEGIC_PERIOD_INVALID": (422,"Selecione uma semana ou um mês completo."),
    "STRATEGIC_PERIOD_OPEN": (422,"Selecione um período encerrado."),
    "STRATEGIC_NOTE_INVALID": (422,"Comentário inválido."),
    "STRATEGIC_DECISION_INVALID": (422,"Recomendação ou decisão inválida."),
    "STRATEGIC_SAVE_FAILED": (502,"Não foi possível preservar as evidências."),
})


@router.get("/social-report/strategic/period")
async def strategic_report_period(client_id: str, start: date, end: date, authorization: str | None = Header(default=None)):
    from services import strategic_report as sr
    from services.commercial_report_scope import scope_for_authorized_request
    cid = await require_client_read(client_id, authorization)
    uid = await require_user_id(authorization)
    scope=await scope_for_authorized_request(cid,uid)
    try:
        return await sr.latest_for_period(cid,start.isoformat(),end.isoformat(),**({"source_scope":scope} if scope is not None else {}))
    except StudioError as exc:
        raise _http(exc) from None


class StrategicPeriodInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: date
    end: date


@router.post("/social-report/strategic/prepare")
async def strategic_report_prepare(client_id: str, body: StrategicPeriodInput, authorization: str | None = Header(default=None)):
    from services import strategic_report as sr
    from routes.intelligence import _ai_throttle, _raise_service_error
    from services.intelligence import generate_analysis
    from api_support import get_request_id
    from services.commercial_report_scope import scope_for_authorized_request
    cid = await require_report_generation(client_id, authorization)
    uid = await require_user_id(authorization)
    scope=await scope_for_authorized_request(cid,uid,generation=True)
    scoped={"source_scope":scope} if scope is not None else {}
    try:
        start, end = sr._period({"period_start": body.start.isoformat(), "period_end": body.end.isoformat()})
    except StudioError as exc:
        raise _http(exc) from None
    _ai_throttle(cid)
    try:
        result = await generate_analysis(client_id=cid, user_id=uid, start=start.isoformat(), end=end.isoformat(), request_id=get_request_id(), strategic=True, **scoped)
        record=result.get("analysis")
        if scope is not None:
            if await scope_for_authorized_request(cid,uid,generation=True)!=scope:
                raise HTTPException(409,"O acesso ao relatório mudou. Atualize a página.")
            if not isinstance(record,dict) or record.get("client_id")!=cid or record.get("period_start")!=start.isoformat() or record.get("period_end")!=end.isoformat() or not scope.accepts(record):
                raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
        if result.get("status")=="completed" and record and record.get("id"):
            await sr.capture(cid,record["id"],**scoped)
        # No live snapshot (potentially more detailed than the report) is exposed.
        return {"analysis": record, "status": result.get("status")}
    except StudioError as exc:
        raise _http(exc) from None
    except RuntimeError as exc:
        if str(exc) == "AI_PROVIDER_INCOMPLETE":
            raise HTTPException(502, "A IA interrompeu a resposta antes de concluir o relatório. Nenhuma conclusão incompleta foi publicada.") from None
        if str(exc) == "AI_INVALID_OUTPUT":
            raise HTTPException(502, "A resposta da IA não passou na validação de formato. Os relatórios anteriores foram preservados.") from None
        _raise_service_error(exc)


@router.get("/social-report/strategic/{analysis_id}")
async def strategic_report_read(client_id: str, analysis_id: UUID, authorization: str | None = Header(default=None)):
    from services import strategic_report as sr
    cid=await require_client_read(client_id,authorization)
    uid=await require_user_id(authorization)
    from services.commercial_report_scope import scope_for_authorized_request
    scope=await scope_for_authorized_request(cid,uid)
    try:
        return await sr.read(cid,str(analysis_id),uid,**({"source_scope":scope} if scope is not None else {}))
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/social-report/strategic/{analysis_id}/capture")
async def strategic_report_capture(client_id: str, analysis_id: UUID, authorization: str | None = Header(default=None)):
    from services import strategic_report as sr
    cid=await require_client_role(client_id,authorization,allowed_roles=WRITERS)
    await require_client_read(cid, authorization)
    uid=await require_user_id(authorization)
    from services.commercial_report_scope import scope_for_authorized_request
    scope=await scope_for_authorized_request(cid,uid,edit=True)
    scoped={"source_scope":scope} if scope is not None else {}
    try:
        await sr.capture(cid,str(analysis_id),**scoped)
        return await sr.read(cid,str(analysis_id),uid,**scoped)
    except StudioError as exc:
        raise _http(exc) from None


@router.put("/social-report/strategic/{analysis_id}/note")
async def strategic_report_note(client_id: str, analysis_id: UUID, body: StrategicNoteInput, authorization: str | None = Header(default=None)):
    from services import strategic_report as sr
    cid=await require_client_role(client_id,authorization,allowed_roles=WRITERS)
    await require_client_read(cid, authorization)
    uid=await require_user_id(authorization)
    from services.commercial_report_scope import scope_for_authorized_request
    scope=await scope_for_authorized_request(cid,uid,edit=True)
    try:
        return await sr.save_note(cid,str(analysis_id),uid,_chat_author(authorization,uid),body.topic,body.body,**({"source_scope":scope} if scope is not None else {}))
    except StudioError as exc:
        raise _http(exc) from None


class StrategicDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_key: str = Field(min_length=64,max_length=64,pattern=r"^[a-f0-9]{64}$")
    decision: Literal["adopted","completed","declined","reconsider"]


@router.get("/social-report/strategic/{analysis_id}/memory")
async def strategic_memory_read(client_id: str, analysis_id: UUID, authorization: str | None = Header(default=None)):
    from services import strategic_memory as memory
    cid=await require_client_read(client_id,authorization)
    from services.commercial_report_scope import scope_for_authorized_request
    uid=await require_user_id(authorization)
    scope=await scope_for_authorized_request(cid,uid)
    try:
        return await memory.state(cid,str(analysis_id),**({"source_scope":scope} if scope is not None else {}))
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/social-report/strategic/{analysis_id}/memory")
async def strategic_memory_register(client_id: str, analysis_id: UUID, body: StrategicDecisionInput, authorization: str | None = Header(default=None)):
    from services import strategic_memory as memory
    cid=await require_client_role(client_id,authorization,allowed_roles=WRITERS)
    await require_client_read(cid,authorization)
    uid=await require_user_id(authorization)
    from services.commercial_report_scope import scope_for_authorized_request
    scope=await scope_for_authorized_request(cid,uid,edit=True)
    try:
        return await memory.register(cid,str(analysis_id),uid,_chat_author(authorization,uid),body.action_key,body.decision,**({"source_scope":scope} if scope is not None else {}))
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/social-report/strategic/{analysis_id}/pdf")
async def strategic_report_pdf(client_id: str, analysis_id: UUID, authorization: str | None = Header(default=None)):
    from fastapi.responses import Response
    from starlette.concurrency import run_in_threadpool
    from services import strategic_report as sr, strategic_memory as memory
    from services.intelligence_reports import load_report
    from services.strategic_synthesis import public_row
    from services.strategic_report_pdf import render_editorial,filename
    from services.strategic_report_logo import load_logo
    from services.memory_budget import operation_memory
    cid=await require_client_read(client_id,authorization)
    uid=await require_user_id(authorization)
    aid=str(analysis_id)
    from services.commercial_report_scope import scope_for_authorized_request
    scope=await scope_for_authorized_request(cid,uid)
    scoped={"source_scope":scope} if scope is not None else {}
    try:
        async with operation_memory("strategic_report_pdf",limit=True):
            state=await sr.read(cid,aid,uid,**scoped)
            if not state.get("captured"):
                raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
            record,company=await load_report(cid,aid)
            if scope is not None:
                if record.get("client_id")!=cid or record.get("id")!=aid:
                    raise StudioError("STRATEGIC_REPORT_NOT_FOUND")
                sr.require_scoped_version(record,{"evidence":state.get("evidence")},scope)
            decisions=await memory.state(cid,aid,**scoped)
            logo=await load_logo(cid) if scope is None else None
            data=await run_in_threadpool(render_editorial,public_row(record),company,state,decisions,logo)
            if scope is not None and await scope_for_authorized_request(cid,uid)!=scope:
                raise HTTPException(409,"O acesso ao relatório mudou. Atualize a página.")
    except StudioError as exc:
        raise _http(exc) from None
    except RuntimeError as exc:
        if str(exc)=="REPORT_SIZE_LIMIT":
            raise HTTPException(422,"Relatório excede o limite seguro de exportação.") from None
        if str(exc)=="REPORT_NOT_FOUND":
            raise _http(StudioError("STRATEGIC_REPORT_NOT_FOUND")) from None
        raise
    return Response(data,media_type="application/pdf",headers={
        "Content-Disposition":f'attachment; filename="{filename(company,record)}"',
        "Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})


@router.get("/social-report/{month}")
async def social_report_read(client_id: str, month: str, authorization: str | None = Header(default=None)):
    """Relatório do mês já gerado (com os links das imagens renovados). Cliente só vê o mês liberado pela equipe."""
    from services.monthly_report import client_can_see
    from services.social_report import load
    cid = await require_client_read(client_id, authorization)
    if not await is_agency_user(authorization) and not await client_can_see(cid, month[:7]):
        return {"month": month[:7], "built": False, "pending_release": True}
    try:
        return await load(cid, month)
    except StudioError as exc:
        raise _http(exc) from None


ERRORS.update({
    "REPORT_MONTH_INVALID": (422, "Mês inválido."),
    "REPORT_NOT_RELEASED": (409, "Libere o relatório para o cliente antes de criar o link."),
    "REPORT_NOT_FOUND": (404, "Relatório não encontrado ou link desativado."),
})


@router.get("/monthly-report/{month}")
async def monthly_report_read(client_id: str, month: str, authorization: str | None = Header(default=None)):
    """Mídia paga, WhatsApp, vendas e resumo do mês. Cliente só vê o que foi liberado."""
    from services.monthly_report import get_row, view
    cid = await require_client_read(client_id, authorization)
    agency = await is_agency_user(authorization)
    row = await get_row(cid, month[:7])
    if not agency and row and row.get("status") != "liberado":
        return {"exists": True, "status": "rascunho", "hidden": True}
    return view(row, agency=agency)


@router.post("/monthly-report/{month}/close")
async def monthly_report_close(client_id: str, month: str, authorization: str | None = Header(default=None)):
    """Equipe: fecha (ou refaz) o mês. Busca os números e escreve o resumo; o status não muda."""
    from services.monthly_report import close, view
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        return view(await close(cid, month[:7]), agency=True)
    except StudioError as exc:
        raise _http(exc) from None


class MonthlySummaryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(default="", max_length=4000)


@router.put("/monthly-report/{month}/summary")
async def monthly_report_summary(client_id: str, month: str, body: MonthlySummaryInput, authorization: str | None = Header(default=None)):
    from services.monthly_report import save_summary, view
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        return view(await save_summary(cid, month[:7], body.summary), agency=True)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/monthly-report/{month}/{action}")
async def monthly_report_status(client_id: str, month: str, action: str, authorization: str | None = Header(default=None)):
    """Equipe: liberar para o cliente, voltar para rascunho ou criar o link para quem não tem login."""
    from services.monthly_report import set_status, share, view
    if action not in ("release", "unrelease", "share"):
        raise HTTPException(status_code=404, detail="Ação inválida.")
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    uid = await require_user_id(authorization)
    try:
        if action == "share":
            return {"share_token": await share(cid, month[:7])}
        return view(await set_status(cid, month[:7], release=action == "release",
                                     user_name=_chat_author(authorization, uid) or uid), agency=True)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/social-report/{month}/build")
async def social_report_build(client_id: str, month: str, authorization: str | None = Header(default=None)):
    """Busca os números do mês na Meta e no banco e grava o retrato (os insights salvos são mantidos)."""
    from services.social_report import build
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        return await build(cid, month)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/social-report/{month}/insights/draft")
async def social_report_draft(client_id: str, month: str, authorization: str | None = Header(default=None)):
    """Rascunho dos insights pela IA, a partir dos números (não grava: a equipe revisa e salva)."""
    from services.social_report import draft_insights
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    try:
        return {"insights": await draft_insights(cid, month)}
    except StudioError as exc:
        raise _http(exc) from None


class ReportInsightsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    insights: List[str] = Field(default_factory=list, max_length=8)


@router.put("/social-report/{month}/insights")
async def social_report_insights(client_id: str, month: str, body: ReportInsightsInput,
                                 authorization: str | None = Header(default=None)):
    from services.social_report import save_insights
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    await _agency_only(authorization)
    uid = await require_user_id(authorization)
    try:
        return await save_insights(cid, month, body.insights, user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None


# ---------------------------------------------------------------- conversa da marca e linha do tempo

ERRORS.update({
    "AI_TENANT_LEAK": (422, "A IA citou outra marca atendida pela Mugô e a resposta foi bloqueada. Confira os materiais desta marca (pode haver conteúdo de outro cliente) e tente de novo."),
    "CHAT_CHANNEL_INVALID": (422, "Canal inválido."),
    "CHAT_FORBIDDEN": (403, "Este canal é só da equipe Mugô."),
    "CHAT_BODY_REQUIRED": (422, "Escreva a mensagem."),
})


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=1, max_length=4000)
    item_id: Optional[UUID] = None


def _chat_author(authorization: str | None, uid: str) -> str:
    from services.auth import _bearer_token, _decode_jwt_claims_no_verify
    from services.studio_chat import author_name_from_claims
    claims = _decode_jwt_claims_no_verify(_bearer_token(authorization) or "") or {}
    # O token já foi validado por require_user_id; o nome só é usado se for do mesmo usuário.
    return author_name_from_claims(claims if str(claims.get("sub") or "") == uid else {})


@router.get("/chat/{channel}")
async def read_chat(client_id: str, channel: str, authorization: str | None = Header(default=None)):
    from services.studio_chat import list_messages, mark_read
    cid = await require_client_read(client_id, authorization)
    uid = await require_user_id(authorization)
    try:
        rows = await list_messages(cid, channel, agency=await is_agency_user(authorization), user_id=uid)
        await mark_read(cid, channel, uid)
    except StudioError as exc:
        raise _http(exc) from None
    return {"messages": rows}


@router.post("/chat/{channel}", status_code=201)
async def write_chat(client_id: str, channel: str, body: ChatInput, authorization: str | None = Header(default=None)):
    from services.studio_chat import post_message
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    try:
        row = await post_message(cid, channel, body.body, agency=await is_agency_user(authorization), user_id=uid,
                                 author_name=_chat_author(authorization, uid), item_id=str(body.item_id) if body.item_id else None)
    except StudioError as exc:
        raise _http(exc) from None
    return {"ok": True, "message": row}


@router.get("/chat-unread")
async def read_chat_unread(client_id: str, authorization: str | None = Header(default=None)):
    from services.studio_chat import unread
    cid = await require_client_read(client_id, authorization)
    uid = await require_user_id(authorization)
    try:
        return {"unread": await unread(cid, agency=await is_agency_user(authorization), user_id=uid)}
    except Exception:  # noqa: BLE001 — migração 000077 ainda não aplicada: sem contador, sem erro na tela
        return {"unread": {}}


@router.get("/timeline")
async def read_timeline(client_id: str, authorization: str | None = Header(default=None)):
    from services.studio_chat import timeline
    cid = await require_client_read(client_id, authorization)
    return {"events": await timeline(cid)}


# ---------------------------------------------------------------- conhecimento da marca (documentos alimentam a IA)

ERRORS.update({
    "DOC_TYPE_INVALID": (422, "Envie PDF, DOCX, PPTX, XLSX, CSV, TXT, MD, JPG, JPEG ou PNG."),
    "DOC_UNREADABLE": (422, "Não deu para ler este arquivo (protegido por senha ou corrompido)."),
    "DOC_EMPTY": (422, "O arquivo não tem texto que dê para ler. Se for um PDF escaneado ou exportado como imagem, exporte de novo "
                       "com texto selecionável ou envie o original (Word ou PowerPoint). A leitura de imagens (OCR) ainda não está disponível."),
    "DOC_TOO_LARGE": (413, "Arquivo grande demais (até 10 MB). Divida em partes."),
    "DOC_SOURCE_REQUIRED": (422, "Envie um arquivo ou cole um texto."),
    "DOC_SAVE_FAILED": (502, "Não foi possível guardar o material agora. Tente de novo."),
    "DOC_NOT_FOUND": (404, "Material não encontrado nesta empresa."),
    "KNOWLEDGE_CHANGED": (409, "O contexto mudou. Recarregue antes de tentar novamente."),
    "KNOWLEDGE_FULL_VALIDATED": (422, "A memória validada está cheia. Use Corrigir para incorporar o novo fato sem perder o contexto."),
    "FACTS_EMPTY": (422, "Nenhum fato para guardar."),
    "OCR_PDF_ONLY": (422, "A leitura com IA aceita PDF, JPG, JPEG ou PNG."),
    "IMAGE_UNREADABLE": (422, "Imagem inválida, corrompida ou grande demais para leitura."),
    "OCR_EMPTY": (422, "A IA não conseguiu ler texto nas páginas deste PDF. Confira a qualidade do arquivo ou envie o original."),
    "MUGO_IA_CONTEXT_TOO_LARGE": (422, "O conteúdo ultrapassou a capacidade do modelo. Divida-o em mensagens menores."),
    "MUGO_IA_ATTACHMENT_NOT_FOUND": (404, "Anexo não encontrado."),
    "MUGO_IA_ATTACHMENT_SIZE": (413, "Envie até 100 MB de anexos por mensagem."),
    "MUGO_IA_ATTACHMENT_INLINE_SIZE": (413, "Atualize a página para enviar anexos maiores que 20 MB."),
    "MUGO_IA_ATTACHMENT_INCOMPLETE": (409, "O envio do anexo ficou incompleto. Envie a mensagem novamente."),
    "MUGO_IA_ATTACHMENT_TYPE": (422, "Anexe arquivos PDF, PNG ou JPG."),
    "AGENT_QUESTION_EMPTY": (422, "Escreva uma pergunta sobre a marca."),
})


class KnowledgeDocInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_name: str = Field(default="Texto colado", max_length=200)
    kind: Literal["institucional", "produto", "campanha", "tom_de_voz", "restricao", "outro"] = "outro"
    content_base64: Optional[str] = Field(default=None, max_length=14_500_000)
    text: Optional[str] = Field(default=None, max_length=60_000)
    # PDF escaneado (só imagem): a IA lê as páginas. Só quando a pessoa pede (custa uma chamada por página).
    ocr: bool = False


class KnowledgeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    knowledge: str = Field(max_length=6000)


class KnowledgeFactsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    facts: List[str] = Field(min_length=1, max_length=5)


class BrandAgentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=1000)


@router.get("/knowledge")
async def read_knowledge(client_id: str, authorization: str | None = Header(default=None)):
    from services.brand_knowledge import list_documents, load_knowledge
    cid = await require_client_read(client_id, authorization)
    return {**await load_knowledge(cid), "documents": await list_documents(cid)}


@router.post("/knowledge/documents", status_code=201)
async def add_knowledge_document(client_id: str, body: KnowledgeDocInput, authorization: str | None = Header(default=None)):
    """O texto do material é guardado em trechos ANTES da IA ler; o arquivo binário não fica.
    Se a IA falhar, responde 201 com ``warning`` e o documento em status 'falhou' (reprocessável)."""
    from services.brand_knowledge import decode_upload, extract_text, learn
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    is_pdf = body.file_name.lower().endswith(".pdf")
    is_image = body.file_name.lower().endswith((".jpg", ".jpeg", ".png"))
    ocr: Optional[Dict[str, Any]] = None
    try:
        if body.content_base64:
            raw = decode_upload(body.content_base64)
            if body.ocr:
                if not (is_pdf or is_image):
                    raise StudioError("OCR_PDF_ONLY")
                from services.brand_ocr import ocr_pdf, read_brand_image
                from services.studio_engines import throttle
                throttle(cid)
                if is_image:
                    text = await read_brand_image(cid, raw, body.file_name)
                else:
                    ocr = await ocr_pdf(cid, raw)
                    text = ocr.pop("text")
            elif is_image:
                raise HTTPException(status_code=422, detail={"code": "DOC_NEEDS_OCR", "message":
                    "Esta imagem precisa de leitura visual. Confirme para a IA da empresa interpretar o conteúdo."})
            else:
                try:
                    text = extract_text(body.file_name, raw)
                except StudioError as exc:
                    if exc.code == "DOC_EMPTY" and is_pdf:
                        # A tela oferece "Ler as páginas com IA" (código estável, não depende do texto).
                        raise HTTPException(status_code=422, detail={"code": "DOC_NEEDS_OCR", "message": (
                            "Este PDF não tem texto selecionável (escaneado ou exportado como imagem). Você pode pedir para a IA "
                            "ler as páginas (até 20) ou enviar o Word/PowerPoint original.")}) from None
                    raise
        elif body.text and len(body.text.strip()) >= 30:
            text = body.text.strip()
        else:
            raise StudioError("DOC_SOURCE_REQUIRED")
        result = await learn(cid, file_name=body.file_name, kind=body.kind, text=text, user_id=uid)
        return {"ok": True, **result, **({"ocr": ocr} if ocr else {})}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/knowledge/documents/{document_id}/retry")
async def retry_knowledge_document(client_id: str, document_id: UUID, authorization: str | None = Header(default=None)):
    from services.brand_knowledge import retry
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        return {"ok": True, **await retry(cid, str(document_id), user_id=await require_user_id(authorization))}
    except StudioError as exc:
        raise _http(exc) from None


@router.delete("/knowledge/documents/{document_id}")
async def delete_knowledge_document(client_id: str, document_id: UUID, authorization: str | None = Header(default=None)):
    from services.brand_knowledge import exclude_document
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        return await exclude_document(cid, str(document_id))
    except StudioError as exc:
        raise _http(exc) from None


# ---- Importar do Google Drive e do Canva para o Conhecimento (cada arquivo segue o envio manual na tela).
ERRORS.update({
    "CLOUD_LINK_INVALID": (422, "Cole o link de uma pasta ou arquivo do Google Drive, ou o link de visualização de um design do Canva."),
    "DRIVE_PRIVATE": (422, "Não consegui abrir. No Drive, compartilhe a pasta como \"Qualquer pessoa com o link pode ver\" e tente de novo."),
    "DRIVE_UNAVAILABLE": (502, "O Google Drive não respondeu agora. Tente de novo em instantes."),
    "DRIVE_NOT_CONFIGURED": (503, "Importar do Drive ainda não está ativado no servidor (falta a chave GOOGLE_DRIVE_API_KEY)."),
    "DOC_TOO_LARGE": (422, "Arquivo maior que 10 MB. Divida em partes."),
})


class CloudLinkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=10, max_length=600)


class CloudFileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["drive", "canva"]
    id: str = Field(min_length=10, max_length=600)
    name: str = Field(default="arquivo", max_length=200)
    mime: str = Field(default="", max_length=120)


@router.post("/knowledge/import/list")
async def list_cloud_import(client_id: str, body: CloudLinkInput, authorization: str | None = Header(default=None)):
    """O que tem no link (pasta do Drive, arquivo ou design do Canva) e o que dá para ensinar a IA."""
    from services.knowledge_cloud import list_link
    await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        return await list_link(body.url)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/knowledge/import/file")
async def fetch_cloud_import(client_id: str, body: CloudFileInput, authorization: str | None = Header(default=None)):
    """Baixa UM arquivo escolhido. A tela manda para o envio de sempre (texto para a IA + original na Biblioteca)."""
    from services.knowledge_cloud import fetch_file
    await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        return await fetch_file(body.source, body.id, body.name, body.mime)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/knowledge/facts", status_code=201)
async def add_knowledge_facts(client_id: str, body: KnowledgeFactsInput, authorization: str | None = Header(default=None)):
    """Fatos confirmados na conversa com o agente entram na memória da marca."""
    from services.brand_knowledge import add_facts
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        return {"ok": True, **await add_facts(cid, body.facts, user_id=await require_user_id(authorization))}
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/brand-agent")
async def read_brand_agent(client_id: str, authorization: str | None = Header(default=None)):
    """Conversa da própria pessoa com o agente da marca (privada)."""
    from services.brand_agent import history
    cid = await require_client_read(client_id, authorization)
    return {"messages": await history(cid, await require_user_id(authorization))}


@router.post("/brand-agent")
async def ask_brand_agent(client_id: str, body: BrandAgentInput, authorization: str | None = Header(default=None)):
    from services.brand_agent import ask
    cid = await require_client_read(client_id, authorization)
    try:
        return {"ok": True, **await ask(cid, await require_user_id(authorization), body.question)}
    except StudioError as exc:
        raise _http(exc) from None


@router.delete("/brand-agent")
async def clear_brand_agent(client_id: str, authorization: str | None = Header(default=None)):
    from services.brand_agent import clear
    cid = await require_client_read(client_id, authorization)
    await clear(cid, await require_user_id(authorization))
    return {"ok": True}


class MugoIAAttachment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    data: str = Field(min_length=1)


class MugoIAAttachmentReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    upload_id: UUID
    size_bytes: int = Field(ge=1, le=100 * 1024 * 1024)


class MugoIAAttachmentPart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: str = Field(min_length=1)


class MugoIAItem(BaseModel):
    """O que está aberto na tela. Só tipo e id: o conteúdo é lido do banco, com a permissão da própria tela."""
    model_config = ConfigDict(extra="forbid")
    type: Literal["briefing", "planejamento", "evento"]
    id: UUID


class MugoIAInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = ""
    conversation_id: Optional[UUID] = None
    attachments: List[MugoIAAttachment | MugoIAAttachmentReference] = Field(default_factory=list, max_length=3)
    # Tela de criação de onde a pessoa chamou a Mugô IA (Briefing, Redação, Social Media…): ela ajuda naquela etapa.
    screen: Optional[str] = Field(default=None, max_length=40)
    item: Optional[MugoIAItem] = None


def _person_name(authorization: str | None, uid: str) -> str:
    """Nome cadastrado de quem pergunta (nunca o pedaço do e-mail: 'contato' não é nome de gente)."""
    from services.auth import _bearer_token, _decode_jwt_claims_no_verify
    claims = _decode_jwt_claims_no_verify(_bearer_token(authorization) or "") or {}
    if str(claims.get("sub") or "") != uid:
        return ""
    meta = claims.get("user_metadata") or {}
    return " ".join(str(meta.get("full_name") or meta.get("name") or "").split())[:80]


@router.get("/mugo-ia/conversations")
async def list_mugo_ia_conversations(client_id: str, offset: int = Query(default=0, ge=0),
                                    authorization: str | None = Header(default=None)):
    from services.mugo_ia import conversations
    cid = await require_client_read(client_id, authorization)
    return await conversations(cid, await require_user_id(authorization), offset=offset)


def _mugo_conversation(cid: str, uid: str, conversation_id: Optional[UUID], screen: Optional[str],
                       item_type: Optional[str], item_id: Optional[UUID]) -> str:
    from services.mugo_ia import LEGACY_CONVERSATION, SCREENS
    from services.mugo_ia_screen import conversation_for
    if conversation_id:
        return str(conversation_id)
    if screen in SCREENS:
        return conversation_for(cid, uid, screen, item_type if item_id else None, str(item_id) if item_id else None)
    return LEGACY_CONVERSATION


async def _mugo_item(cid: str, item: Optional[MugoIAItem], authorization: str | None) -> Optional[Dict[str, str]]:
    """Mesma porta da tela Briefing/Planejamento. Sem acesso (ou item apagado), a conversa segue sem o item."""
    if item is None:
        return None
    from services.mugo_ia_screen import load_item
    try:
        await require_client_role(cid, authorization, allowed_roles=MEMBERS)
        if item.type != "briefing":
            await _planning_access(authorization, cid)
        return await load_item(cid, item.type, str(item.id), team=await _brief_team(authorization, cid))
    except HTTPException as exc:
        if exc.status_code not in (401, 403, 404):
            raise
        return None
    except StudioError as exc:
        if exc.code not in ("BRIEF_NOT_FOUND", "PROJECT_NOT_FOUND"):
            raise
        return None


@router.get("/mugo-ia")
async def read_mugo_ia(client_id: str, conversation_id: Optional[UUID] = None,
                       screen: Optional[str] = Query(default=None, max_length=40),
                       item_type: Optional[Literal["briefing", "planejamento", "evento"]] = None, item_id: Optional[UUID] = None,
                       offset: int = Query(default=0, ge=0), authorization: str | None = Header(default=None)):
    from services.mugo_ia import HISTORY_PAGE, history
    from services.market_research import warm
    cid = await require_client_read(client_id, authorization)
    uid = await require_user_id(authorization)
    if not screen:  # só ao abrir a própria Mugô IA: o painel das telas abre sozinho e não pode gastar pesquisa à toa
        warm(cid)
        from services.library_knowledge import schedule
        schedule(cid, user_id=uid)
    conversation = _mugo_conversation(cid, uid, conversation_id, screen, item_type, item_id)
    rows = await history(cid, uid, limit=HISTORY_PAGE + 1, offset=offset, conversation_id=conversation,
                         team=await is_agency_user(authorization))
    return {"messages": rows[-HISTORY_PAGE:], "has_more": len(rows) > HISTORY_PAGE, "conversation_id": conversation}


@router.put("/mugo-ia/uploads/{upload_id}/{part}")
async def upload_mugo_ia_attachment_part(client_id: str, upload_id: UUID, body: MugoIAAttachmentPart,
                                         part: Annotated[int, Path(ge=0, lt=50)],
                                         authorization: str | None = Header(default=None)):
    from services.mugo_ia import stage_attachment_part
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    try:
        await stage_attachment_part(cid, uid, str(upload_id), part, body.data)
    except StudioError as exc:
        raise _http(exc) from None
    return {"ok": True}


@router.get("/mugo-ia/{message_id}/attachments/{index}")
async def download_mugo_ia_attachment(client_id: str, message_id: UUID, index: int,
                                      authorization: str | None = Header(default=None)):
    from services.mugo_ia import attachment_parts, get_attachment
    cid = await require_client_read(client_id, authorization)
    uid = await require_user_id(authorization)
    try:
        content = await get_attachment(cid, uid, str(message_id), index)
    except StudioError as exc:
        raise _http(exc) from None
    headers = {"Cache-Control": "private, no-store", "Content-Disposition": "attachment",
               "X-Content-Type-Options": "nosniff"}
    if isinstance(content, bytes):
        return Response(content=content, media_type="application/octet-stream", headers=headers)
    headers["Content-Length"] = str(content["size_bytes"])
    return StreamingResponse(attachment_parts(cid, uid, content, message_id=str(message_id)),
                             media_type="application/octet-stream", headers=headers)


async def _mugo_call(client_id: str, body: MugoIAInput, authorization: str | None):
    """Confere acesso e prepara a pergunta. As duas rotas (resposta inteira e ao vivo) passam por aqui."""
    from services.mugo_ia import INLINE_ATTACHMENT_BYTES, ask
    from services.library_knowledge import schedule
    cid = await require_client_read(client_id, authorization)
    uid = await require_user_id(authorization)
    team = await is_agency_user(authorization)
    schedule(cid, user_id=uid)  # chamada de dentro de uma tela (Pedir à Mugô IA): também lê o que é novo na Biblioteca
    try:
        if sum(len(item.data) for item in body.attachments if isinstance(item, MugoIAAttachment)) > 4 * ((INLINE_ATTACHMENT_BYTES + 2) // 3) + 8:
            raise StudioError("MUGO_IA_ATTACHMENT_INLINE_SIZE")
        upload_ids = [item.upload_id for item in body.attachments if isinstance(item, MugoIAAttachmentReference)]
        if len(upload_ids) != len(set(upload_ids)):
            raise StudioError("MUGO_IA_ATTACHMENT_INCOMPLETE")
        conversation = _mugo_conversation(cid, uid, body.conversation_id, body.screen,
                                          body.item.type if body.item else None, body.item.id if body.item else None)
        item = await _mugo_item(cid, body.item, authorization)
    except StudioError as exc:
        raise _known(exc) from None

    async def run(on_event=None) -> Dict[str, Any]:
        live = {"on_event": on_event} if on_event else {}
        return {"ok": True, "conversation_id": conversation, "item": {"title": item["titulo"]} if item else None,
                **await ask(cid, uid, body.question, team=team, person=_person_name(authorization, uid),
                            screen=body.screen, conversation_id=conversation, item=item,
                            attachments=[a.model_dump(mode="json") for a in body.attachments], **live)}
    return run


@router.post("/mugo-ia")
async def ask_mugo_ia(client_id: str, body: MugoIAInput, authorization: str | None = Header(default=None)):
    """Pergunta à Mugoverso IA: lê todo o contexto deste cliente (e só dele). O que é só da equipe não vai para o cliente."""
    run = await _mugo_call(client_id, body, authorization)
    try:
        return await run()
    except StudioError as exc:
        raise _known(exc) from None


MUGO_PING_SECONDS = 10.0
_mugo_running: set = set()


@router.post("/mugo-ia/stream")
async def stream_mugo_ia(client_id: str, body: MugoIAInput, authorization: str | None = Header(default=None)):
    """A mesma pergunta, com a resposta aparecendo enquanto é escrita. Se a pessoa sair, a resposta termina e fica salva."""
    import asyncio
    import json
    run = await _mugo_call(client_id, body, authorization)  # sem acesso = erro HTTP normal, antes de abrir o fluxo
    queue: asyncio.Queue = asyncio.Queue()

    async def work() -> None:
        try:
            queue.put_nowait({"type": "done", "result": await run(queue.put_nowait)})
        except StudioError as exc:
            error = _known(exc)
            detail = error.detail if isinstance(error.detail, str) else (error.detail or {}).get("message")
            queue.put_nowait({"type": "error", "message": detail or "A Mugô IA não respondeu agora. Tente de novo."})
        except Exception as exc:  # noqa: BLE001 — o fluxo já abriu: o erro vai como evento, sem detalhe interno
            import traceback
            ref = uuid4().hex[:6]
            frames = traceback.extract_tb(exc.__traceback__)[-3:]
            where = " < ".join(f"{f.filename.rsplit('/', 1)[-1]}:{f.lineno}" for f in reversed(frames))
            print(f"[mugo_ia][stream] ref={ref} client_id={client_id} error_type={type(exc).__name__} where={where}")
            queue.put_nowait({"type": "error", "message": f"A Mugô IA não respondeu agora. Tente de novo. (código {ref})"})
    task = asyncio.create_task(work())
    _mugo_running.add(task)
    task.add_done_callback(_mugo_running.discard)

    async def events():
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), MUGO_PING_SECONDS)
            except asyncio.TimeoutError:
                yield ": ping\n\n"  # mantém a conexão aberta enquanto a IA pensa
                continue
            yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
            if event["type"] in ("done", "error"):
                return
    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


class MugoIAReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fields: List[str] = Field(min_length=1, max_length=20)


@router.post("/mugo-ia/{message_id}/revisao")
async def apply_mugo_ia_review(client_id: str, message_id: UUID, body: MugoIAReviewInput, authorization: str | None = Header(default=None)):
    """Aplica as mudanças que a pessoa escolheu na proposta, com a mesma permissão de editar da tela."""
    from services import mugo_ia_review
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    try:
        review = await mugo_ia_review.target(cid, str(message_id), user_id=uid)
        if review["tipo"] == "briefing":
            await _brief_team_only(authorization, cid)
        else:
            await _planning_access(authorization, cid)
        return {"ok": True, **await mugo_ia_review.apply(cid, str(message_id), user_id=uid, fields=body.fields,
                                                         user_name=_chat_author(authorization, uid) or "")}
    except StudioError as exc:
        raise _known(exc) from None


class MugoIACreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wa_botao_texto: Optional[str] = Field(default=None, max_length=25)
    wa_botao_url: Optional[str] = Field(default=None, max_length=1000)


@router.post("/mugo-ia/{message_id}/criar")
async def create_from_mugo_ia(client_id: str, message_id: UUID, item: int = 0, body: Optional[MugoIACreateInput] = None,
                              authorization: str | None = Header(default=None)):
    """Botão Criar da Mugô IA: a proposta da resposta vira rascunho na ferramenta (nunca envia nem publica)."""
    from services.mugo_ia_actions import execute
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    team = await is_agency_user(authorization)
    try:
        return {"ok": True, **await execute(cid, str(message_id), user_id=uid, author=_chat_author(authorization, uid) or "",
                                            team=team, item=max(0, min(item, 10)),
                                            edits=body.model_dump(exclude_none=True) if body else None)}
    except StudioError as exc:
        raise _known(exc) from None


@router.delete("/mugo-ia")
async def clear_mugo_ia(client_id: str, conversation_id: Optional[UUID] = None,
                        authorization: str | None = Header(default=None)):
    from services.mugo_ia import LEGACY_CONVERSATION, clear
    cid = await require_client_read(client_id, authorization)
    await clear(cid, await require_user_id(authorization), str(conversation_id or LEGACY_CONVERSATION))
    return {"ok": True}


@router.put("/knowledge")
async def write_knowledge(client_id: str, body: KnowledgeInput, authorization: str | None = Header(default=None)):
    from services.brand_knowledge import save_manual
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    return {"ok": True, **await save_manual(cid, body.knowledge, user_id=await require_user_id(authorization))}


# ---------------------------------------------------------------- saúde do contexto e aprender com o uso

class LearningConfirmInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    facts: List[str] = Field(min_length=1, max_length=10)
    suggestion_id: Optional[UUID] = None


@router.get("/knowledge/health")
async def brand_context_health(client_id: str, authorization: str | None = Header(default=None)):
    """O que falta ou está velho no Contexto da Marca (regras fixas, sem IA)."""
    from services.brand_context_health import health
    cid = await require_client_read(client_id, authorization)
    return {"ok": True, **await health(cid)}


@router.post("/knowledge/learn/suggest")
async def brand_learning_suggest(client_id: str, authorization: str | None = Header(default=None)):
    """Retorno do cliente e perguntas do WhatsApp → fatos sugeridos para a memória. Uma chamada de IA; nada gravado."""
    from services.brand_learning import suggest
    from services.studio_engines import throttle
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        throttle(cid)
        return {"ok": True, **await suggest(cid)}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/knowledge/learn/confirm", status_code=201)
async def brand_learning_confirm(client_id: str, body: LearningConfirmInput, authorization: str | None = Header(default=None)):
    """Grava na memória da marca só os fatos que a pessoa aprovou."""
    from services.brand_learning import confirm, resolve
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    try:
        result = await confirm(cid, body.facts, user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None
    if body.suggestion_id:
        await resolve(cid, str(body.suggestion_id), "revisada", user_id=uid)
    return {"ok": True, **result}


class ReplyRatingInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    channel: Literal["whatsapp", "direct", "comentario"]
    ref_id: str = Field(min_length=1, max_length=80)
    customer_text: Optional[str] = Field(default=None, max_length=600)
    ai_text: str = Field(min_length=1, max_length=1000)
    rating: Literal["up", "down"]
    reason: Optional[str] = Field(default=None, max_length=300)


@router.get("/knowledge/learn/sample")
async def brand_learning_sample(client_id: str, authorization: str | None = Header(default=None)):
    """Respostas que a IA mandou sozinha nos últimos dias, sorteadas para a equipe dar 👍👎."""
    from services.autopilot_signals import sample
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    return {"ok": True, "replies": await sample(cid)}


@router.post("/knowledge/learn/rate", status_code=201)
async def brand_learning_rate(client_id: str, body: ReplyRatingInput, authorization: str | None = Header(default=None)):
    from services.autopilot_signals import rate
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        await rate(cid, **body.model_dump(), user_id=await require_user_id(authorization))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except Exception:  # noqa: BLE001 — já avaliada (único) ou tabela ainda não aplicada
        raise HTTPException(409, "Esta resposta já foi avaliada ou a avaliação não está disponível.") from None
    return {"ok": True}


@router.get("/knowledge/learn/pending")
async def brand_learning_pending(client_id: str, authorization: str | None = Header(default=None)):
    """Aprendizados da semana que a IA separou sozinha, esperando revisão."""
    from services.brand_learning import pending
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    return {"ok": True, "pending": await pending(cid)}


@router.post("/knowledge/learn/pending/{suggestion_id}/discard")
async def brand_learning_discard(client_id: str, suggestion_id: UUID, authorization: str | None = Header(default=None)):
    from services.brand_learning import resolve
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    if not await resolve(cid, str(suggestion_id), "descartada", user_id=await require_user_id(authorization)):
        raise HTTPException(404, "Sugestão não encontrada.")
    return {"ok": True}


# ---------------------------------------------------------------- importar configurações do planejamento
# Contexto da Marca → "Importar configurações do planejamento". Fica sob /knowledge para seguir a permissão do
# módulo da marca (brand_ai.edit). A prévia não grava nada; a aplicação grava só os campos aprovados.

ERRORS.update({
    "IMPORT_TEXT_TOO_SHORT": (422, "Este documento tem pouco texto legível para importar configurações. Se for um PDF escaneado ou "
                                   "só de imagem, envie uma versão com texto selecionável (ou o Word/PowerPoint original). "
                                   "A leitura de imagens (OCR) ainda não está disponível."),
    "IMPORT_NOTHING_APPROVED": (422, "Marque ao menos um campo para aplicar."),
    "IMPORT_FIELD_INVALID": (422, "Um dos campos aprovados está inválido."),
    "PILLARS_WEIGHT_TOTAL": (422, "Os pesos dos pilares precisam somar 100%."),
    "FREQUENCY_PLATFORM_MISSING": (422, "A frequência por canal precisa dos canais nas Plataformas."),
})
# Erros de validação da aplicação levam a mensagem específica (qual campo, qual soma).
_IMPORT_DETAILED = {"IMPORT_FIELD_INVALID", "PILLARS_WEIGHT_TOTAL", "FREQUENCY_PLATFORM_MISSING"}


def _import_http(exc: StudioError) -> HTTPException:
    if exc.code in _IMPORT_DETAILED and str(exc) and str(exc) != exc.code:
        return HTTPException(status_code=422, detail=str(exc))
    return _http(exc)


class BrandImportPreviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: UUID


class BrandImportField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: Any = None
    mode: Literal["replace", "append"] = "replace"


class BrandImportApplyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: Optional[UUID] = None
    fields: Dict[str, BrandImportField] = Field(min_length=1, max_length=30)
    confirm: Literal[True]


@router.post("/knowledge/import/preview")
async def brand_import_preview(client_id: str, body: BrandImportPreviewInput, authorization: str | None = Header(default=None)):
    """Lê o texto já guardado do documento e propõe os campos. Uma chamada de IA, só no clique; não grava nada."""
    from services.brand_import import preview
    from services.studio_engines import throttle
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    try:
        throttle(cid)
        return {"ok": True, **await preview(cid, str(body.document_id))}
    except StudioError as exc:
        raise _import_http(exc) from None


@router.post("/knowledge/import/apply")
async def brand_import_apply(client_id: str, body: BrandImportApplyInput, authorization: str | None = Header(default=None)):
    """Grava só os campos aprovados (``confirm`` explícito), no Perfil da marca e no Contexto estratégico."""
    from services.brand_import import apply
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    approved = {key: item.model_dump() for key, item in body.fields.items()}
    try:
        return {"ok": True, **await apply(cid, approved, user_id=uid,
                                          document_id=str(body.document_id) if body.document_id else None)}
    except StudioError as exc:
        raise _import_http(exc) from None


# ---------------------------------------------------------------- Meta Business Suite da marca

def publisher_url(page_id: str | None) -> str:
    """Abre o criador de posts do Business Suite já na Página da marca (asset_id); sem página, o genérico."""
    import re as _re
    base = "https://business.facebook.com/latest/composer"
    pid = _re.sub(r"\D", "", str(page_id or ""))
    return f"{base}?asset_id={pid}" if pid else base


@router.get("/publisher")
async def read_publisher(client_id: str, authorization: str | None = Header(default=None)):
    """Link do Business Suite desta empresa (a Página vem da conexão orgânica do Instagram)."""
    from services.ig_supabase import sb_select
    cid = await require_client_read(client_id, authorization)
    try:
        rows = await sb_select("meta_connections", select="business_id,username,status,updated_at", order="updated_at.desc", limit=5,
                               filters={"client_id": f"eq.{cid}", "connection_type": "eq.organic", "platform": "eq.instagram"})
    except Exception:  # noqa: BLE001 — sem leitura: cai no link genérico
        rows = []
    row = next((r for r in rows if r.get("status") == "active" and r.get("business_id")), None) or next((r for r in rows if r.get("business_id")), None)
    page = str((row or {}).get("business_id") or "")
    return {"url": publisher_url(page), "page_id": page or None, "username": (row or {}).get("username")}


# ---------------------------------------------------------------- histórico de cada pauta (kanban interno)

@router.get("/calendar/items/{item_id}/history")
async def read_item_history(client_id: str, item_id: UUID, authorization: str | None = Header(default=None)):
    """Quem fez o quê nesta pauta (só a equipe Mugô)."""
    from services.studio_history import list_item
    cid = await require_client_read(client_id, authorization)
    await _agency_only(authorization)
    return {"events": await list_item(cid, str(item_id))}


@router.get("/calendar/history/latest")
async def read_latest_history(client_id: str, authorization: str | None = Header(default=None)):
    """Último acontecimento de cada pauta, para o cartão do kanban (só a equipe Mugô)."""
    from services.studio_history import latest_by_item
    cid = await require_client_read(client_id, authorization)
    await _agency_only(authorization)
    return {"latest": await latest_by_item(cid)}


# ---------------------------------------------------------------- Biblioteca (arquivos e links da marca)

ERRORS.update({
    "LIBRARY_TYPE_INVALID": (422, "Tipo de arquivo não aceito. Envie imagem, vídeo, PDF ou documento do Office."),
    "LIBRARY_URL_INVALID": (422, "Use um link completo, começando com https://"),
    "LIBRARY_NOT_FOUND": (404, "Item não encontrado na Biblioteca."),
    "LIBRARY_FORBIDDEN": (403, "Você só pode apagar o que você enviou."),
    "LIBRARY_SAVE_FAILED": (503, "Não foi possível salvar na Biblioteca."),
    "LIBRARY_READ_FAILED": (503, "Não foi possível abrir o arquivo protegido. Tente novamente."),
    "PROJECT_KIND_INVALID": (422, "Tipo inválido."),
    "PROJECT_NOT_FOUND": (404, "Não encontrado nesta empresa."),
    "ASSIGNEE_INVALID": (422, "Responsável inválido."),
    "PROJECT_REVIEW_DUE_EXISTS": (409, "A tarefa já tem outro prazo."),
    "PROJECT_TITLE_REQUIRED": (422, "Dê um nome."),
    "PROJECT_STATUS_INVALID": (422, "Etapa inválida."),
    "PROJECT_DATE_INVALID": (422, "Data inválida."),
    "PROJECT_INPUT_REQUIRED": (422, "Preencha o pedido antes de gerar."),
    "PROJECT_TOO_LARGE": (413, "O plano ficou grande demais."),
    "PROJECT_SAVE_FAILED": (503, "Não foi possível salvar."),
    "PROJECT_VERSIONS_UNAVAILABLE": (503, "Não foi possível guardar a versão atual do plano, por isso ele não foi substituído."),
    "PROJECT_VERSION_NOT_FOUND": (404, "Versão não encontrada."),
})


def _known(exc: StudioError) -> HTTPException:
    """Erro com a mensagem escrita no serviço (mais específica que a da tabela)."""
    status = (ERRORS.get(exc.code) or _fallback_status(exc.code, (502, "")))[0]
    message = str(exc)
    return HTTPException(status_code=status, detail=message) if message and message != exc.code else _http(exc)


class LibraryUploadInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    content_type: str = Field(min_length=3, max_length=120)


class LibraryItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["arquivo", "link"] = "link"
    category: Literal["produto", "logo", "referencia", "foto", "video", "documento", "outro"] = "outro"
    title: str = Field(default="", max_length=200)
    url: str = Field(min_length=9, max_length=1000)
    mime_type: Optional[str] = Field(default=None, max_length=120)
    size_bytes: Optional[int] = Field(default=None, ge=0, le=2_000_000_000)
    note: Optional[str] = Field(default=None, max_length=500)


@router.get("/library")
async def read_library(client_id: str, response: Response, authorization: str | None = Header(default=None)):
    """Material da marca (equipe e cliente). Arte de post não entra mais aqui: fica no próprio post."""
    from services.studio_library import CATEGORIES, list_items
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    team = await is_agency_user(authorization, cid)
    from services.private_library import browser_items
    try:
        rows = await list_items(cid, user_id=uid, team=team)
        await _local_read_media_guard(cid, authorization, rows, family="library")
        items = await browser_items(cid, rows)
    except StudioError as exc:
        raise _known(exc) from None
    if any(row.get("private_file") for row in items):
        response.headers["Cache-Control"] = "private, no-store"
    return {"items": items, "approved": [], "categories": CATEGORIES, "team": team}


@router.post("/library/upload-url")
async def library_upload_url(client_id: str, body: LibraryUploadInput, authorization: str | None = Header(default=None)):
    from services.studio_library import upload_target
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    try:
        return await upload_target(cid, body.content_type)
    except StudioError as exc:
        raise _known(exc) from None


@router.post("/library", status_code=201)
async def add_library_item(client_id: str, body: LibraryItemInput, response: Response, authorization: str | None = Header(default=None)):
    from services.studio_library import add_item
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    team = await is_agency_user(authorization, cid)
    try:
        item = await add_item(cid, body.model_dump(), user_id=uid, author=_chat_author(authorization, uid) or "",
                              side="mugo" if team else "cliente")
    except StudioError as exc:
        raise _known(exc) from None
    from services.library_knowledge import DOC_TYPES, schedule
    if item.get("kind") == "arquivo" and str(item.get("mime_type") or "").lower() in DOC_TYPES:
        schedule(cid, user_id=uid)  # a IA lê o documento em segundo plano (vira Conhecimento da marca)
    if item.get("private_file"):
        response.headers["Cache-Control"] = "private, no-store"
    return {"item": {**item, "can_delete": True}}


@router.post("/library/learn")
async def learn_library(client_id: str, authorization: str | None = Header(default=None)):
    """A IA lê os documentos da Biblioteca que ainda não viraram Conhecimento da marca (até 4 por rodada)."""
    from services.library_knowledge import sync
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    return await sync(cid, user_id=uid)


class LibraryCloudFileInput(CloudFileInput):
    category: Literal["produto", "logo", "referencia", "foto", "video", "documento", "outro"] = "outro"


@router.post("/library/import/list")
async def list_library_cloud(client_id: str, body: CloudLinkInput, authorization: str | None = Header(default=None)):
    """O que tem na pasta do Drive (ou no design do Canva) e o que pode entrar na Biblioteca, com a categoria sugerida."""
    from services.knowledge_cloud import list_link
    await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    try:
        return await list_link(body.url, mode="library")
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/library/import/file", status_code=201)
async def import_library_cloud(client_id: str, body: LibraryCloudFileInput, response: Response, authorization: str | None = Header(default=None)):
    """Copia UM arquivo do Drive (ou a prévia do Canva) direto para a Biblioteca da empresa."""
    from services.knowledge_cloud import copy_to_library
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    team = await is_agency_user(authorization, cid)
    try:
        item = await copy_to_library(cid, body.source, body.id, body.name, body.mime, body.category, user_id=uid,
                                     author=_chat_author(authorization, uid) or "", side="mugo" if team else "cliente")
    except StudioError as exc:
        raise _known(exc) if exc.code.startswith("LIBRARY_") else _http(exc) from None
    if item.get("private_file"):
        response.headers["Cache-Control"] = "private, no-store"
    return {"item": {**item, "can_delete": True}}


@router.delete("/library/{item_id}")
async def remove_library_item(client_id: str, item_id: UUID, authorization: str | None = Header(default=None)):
    from services.studio_library import delete_item
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    try:
        await delete_item(cid, str(item_id), user_id=uid, team=await is_agency_user(authorization, cid))
    except StudioError as exc:
        raise _known(exc) from None
    return {"ok": True}


# ---------------------------------------------------------------- Planejamento e Evento (só a equipe)

ProjectKind = Literal["planejamento", "evento"]
ProjectStatus = Literal["fila", "em_andamento", "aprovacao_interna", "finalizado"]


class ProjectInputs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    objective: Optional[str] = Field(default=None, max_length=2000)
    audience: Optional[str] = Field(default=None, max_length=2000)
    idea: Optional[str] = Field(default=None, max_length=600)
    budget: Optional[str] = Field(default=None, max_length=120)
    location: Optional[str] = Field(default=None, max_length=200)
    notes: Optional[str] = Field(default=None, max_length=600)


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200)
    format: Optional[str] = Field(default=None, max_length=60)
    target_date: Optional[date] = None
    inputs: ProjectInputs = Field(default_factory=ProjectInputs)


class ProjectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    status: Optional[ProjectStatus] = None
    format: Optional[str] = Field(default=None, max_length=60)
    target_date: Optional[date] = None
    inputs: Optional[ProjectInputs] = None
    plan: Optional[Dict[str, Any]] = None


class ProjectGenerate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    use_chat: bool = False
    instruction: Optional[str] = Field(default=None, max_length=600)


class ProjectChat(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=1500)


async def _planning_access(authorization: str | None, cid: str) -> None:
    """Retain the legacy/team gate except on the exact reviewed local operations."""
    from services.commercial_access import local_planning_operation_authorized, pilot_selected
    if (not pilot_selected(cid) or await is_agency_user(authorization, cid)
            or not await local_planning_operation_authorized(cid, await require_user_id(authorization))):
        await _brief_team_only(authorization, cid)


@router.get("/projects/{kind}")
async def read_projects(client_id: str, kind: ProjectKind, authorization: str | None = Header(default=None)):
    from services.studio_projects import EVENT_FORMATS, list_projects
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _planning_access(authorization, cid)
    return {"projects": await list_projects(cid, kind), "formats": list(EVENT_FORMATS)}


@router.post("/projects/{kind}", status_code=201)
async def create_project_route(client_id: str, kind: ProjectKind, body: ProjectCreate, authorization: str | None = Header(default=None)):
    from services.studio_projects import create_project
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    uid = await require_user_id(authorization)
    await _planning_access(authorization, cid)
    try:
        return {"project": await create_project(cid, kind, body.model_dump(mode="json", exclude_none=True), user_id=uid)}
    except StudioError as exc:
        raise _known(exc) from None


@router.patch("/projects/{kind}/{project_id}")
async def edit_project(client_id: str, kind: ProjectKind, project_id: UUID, body: ProjectPatch, authorization: str | None = Header(default=None)):
    from services.studio_projects import update_project
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _planning_access(authorization, cid)
    uid = await require_user_id(authorization)
    try:
        from services.studio_projects import require_project_kind
        await require_project_kind(cid, str(project_id), kind)
        return {"project": await update_project(cid, str(project_id), body.model_dump(mode="json", exclude_unset=True),
                                                user_id=uid, user_name=_chat_author(authorization, uid) or None)}
    except StudioError as exc:
        raise _known(exc) from None


@router.delete("/projects/{kind}/{project_id}")
async def remove_project(client_id: str, kind: ProjectKind, project_id: UUID, authorization: str | None = Header(default=None)):
    from services.studio_projects import delete_project
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _planning_access(authorization, cid)
    try:
        from services.studio_projects import require_project_kind
        await require_project_kind(cid, str(project_id), kind)
        await delete_project(cid, str(project_id))
    except StudioError as exc:
        raise _known(exc) from None
    return {"ok": True}


@router.post("/projects/{kind}/{project_id}/generate")
async def generate_project(client_id: str, kind: ProjectKind, project_id: UUID, body: Optional[ProjectGenerate] = None,
                           authorization: str | None = Header(default=None)):
    """A IA monta (ou refaz) o plano com os dados reais da marca; com use_chat, leva o que foi combinado no copiloto."""
    from services.studio_projects import generate_plan
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    uid = await require_user_id(authorization)
    try:
        from services.studio_projects import require_project_kind
        await require_project_kind(cid, str(project_id), kind)
        return {"project": await generate_plan(cid, str(project_id), use_chat=bool(body and body.use_chat),
                                               instruction=body.instruction if body else None,
                                               user_id=uid, user_name=_chat_author(authorization, uid) or None)}
    except StudioError as exc:
        raise _known(exc) from None


@router.get("/projects/{kind}/{project_id}/versions")
async def project_versions(client_id: str, kind: ProjectKind, project_id: UUID, authorization: str | None = Header(default=None)):
    """Histórico de versões do plano (número, data, autor e origem)."""
    from services.studio_project_versions import VersionsUnavailable, list_versions
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _planning_access(authorization, cid)
    try:
        from services.studio_projects import require_project_kind
        await require_project_kind(cid, str(project_id), kind)
        return {"versions": await list_versions(cid, str(project_id)), "available": True}
    except VersionsUnavailable:
        return {"versions": [], "available": False}
    except StudioError as exc:
        raise _known(exc) from None


@router.get("/projects/{kind}/{project_id}/versions/{version}")
async def project_version(client_id: str, kind: ProjectKind, project_id: UUID, version: int, authorization: str | None = Header(default=None)):
    from services.studio_project_versions import VersionsUnavailable, get_version
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _planning_access(authorization, cid)
    try:
        from services.studio_projects import require_project_kind
        await require_project_kind(cid, str(project_id), kind)
        found = await get_version(cid, str(project_id), version)
    except StudioError as exc:
        raise _known(exc) from None
    except VersionsUnavailable:
        raise HTTPException(503, "O histórico de versões não está disponível agora.") from None
    if not found:
        raise HTTPException(404, "Versão não encontrada.")
    return {"version": found}


@router.post("/projects/{kind}/{project_id}/versions/{version}/restore")
async def project_version_restore(client_id: str, kind: ProjectKind, project_id: UUID, version: int, authorization: str | None = Header(default=None)):
    """Volta o conteúdo de uma versão como versão nova; a atual fica guardada."""
    from services.studio_projects import restore_version
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _planning_access(authorization, cid)
    uid = await require_user_id(authorization)
    try:
        from services.studio_projects import require_project_kind
        await require_project_kind(cid, str(project_id), kind)
        return {"project": await restore_version(cid, str(project_id), version, user_id=uid, user_name=_chat_author(authorization, uid) or None)}
    except StudioError as exc:
        raise _known(exc) from None


class ProjectResearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    references: Optional[str] = Field(default=None, max_length=180)
    suppliers: Optional[str] = Field(default=None, max_length=180)
    market: Optional[str] = Field(default=None, max_length=180)
    selected: Optional[List[str]] = Field(default=None, max_length=10)


@router.post("/projects/{kind}/{project_id}/research")
async def research_project(client_id: str, kind: ProjectKind, project_id: UUID, body: ProjectResearchInput,
                           authorization: str | None = Header(default=None)):
    from services.studio_projects import update_research

    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    queries = {key: value for key, value in body.model_dump(exclude={"selected"}).items() if value}
    if bool(queries) == (body.selected is not None):
        raise HTTPException(status_code=422, detail="Envie as consultas ou a seleção de referências.")
    try:
        project = await update_research(cid, str(project_id), kind, queries=queries or None, selected=body.selected)
        return {"project": project}
    except StudioError as exc:
        raise _known(exc) from None


@router.post("/projects/{kind}/{project_id}/chat")
async def project_chat(client_id: str, kind: ProjectKind, project_id: UUID, body: ProjectChat, authorization: str | None = Header(default=None)):
    from services.studio_projects import chat
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    uid = await require_user_id(authorization)
    try:
        from services.studio_projects import require_project_kind
        await require_project_kind(cid, str(project_id), kind)
        return {"project": await chat(cid, str(project_id), body.message, author=_chat_author(authorization, uid) or "Equipe")}
    except StudioError as exc:
        raise _known(exc) from None


class ProjectBriefInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assignee_user_id: UUID
    review_due_date: Optional[date] = None


@router.post("/projects/{kind}/{project_id}/brief", status_code=201)
async def project_to_brief(client_id: str, kind: ProjectKind, project_id: UUID, authorization: str | None = Header(default=None), body: Optional[ProjectBriefInput] = None):
    """Vira Briefing para distribuir às telas (Social Media, Mídia On, Clipping, Redação, Criadores) e às pessoas."""
    from services.studio_projects import to_brief
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    uid = await require_user_id(authorization)
    try:
        from services.studio_projects import require_project_kind
        await require_project_kind(cid, str(project_id), kind)
        return {"brief": await to_brief(cid, str(project_id), user_id=uid, author=_chat_author(authorization, uid) or "Equipe Mugô", assignee_user_id=str(body.assignee_user_id) if body else None, review_due_date=body.review_due_date.isoformat() if body and body.review_due_date else None)}
    except StudioError as exc:
        raise _known(exc) from None


# ------------------------------------------------------------------ Evento: radar (clima e notícias) e fornecedores

ERRORS.update({
    "EVENT_LOCATION_REQUIRED": (422, "Coloque o local do evento para puxar clima e notícias."),
    "SUPPLIER_NAME_REQUIRED": (422, "Dê o nome do fornecedor."),
    "PROJECT_RESEARCH_CONFLICT": (409, "O projeto mudou durante a pesquisa. Reabra o projeto e tente novamente."),
    "SUPPLIER_CATEGORY_INVALID": (422, "Categoria inválida."),
    "SUPPLIER_EMAIL_INVALID": (422, "E-mail inválido."),
    "SUPPLIER_RATING_INVALID": (422, "Nota de 1 a 5."),
    "SUPPLIER_VALUE_INVALID": (422, "Valor inválido."),
    "SUPPLIER_STATUS_INVALID": (422, "Status inválido."),
    "SUPPLIER_NOT_FOUND": (404, "Fornecedor não encontrado."),
    "SUPPLIER_LINK_NOT_FOUND": (404, "Fornecedor não está neste evento."),
    "SUPPLIER_ALREADY_LINKED": (409, "Esse fornecedor já está no evento."),
    "SUPPLIER_NOTHING_TO_BUDGET": (409, "Nenhum fornecedor contratado com valor para lançar."),
    "SUPPLIER_SAVE_FAILED": (503, "Não foi possível salvar o fornecedor agora."),
})


class SupplierInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Optional[str] = Field(default=None, max_length=120)
    category: Optional[str] = Field(default=None, max_length=30)
    contact_name: Optional[str] = Field(default=None, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=40)
    email: Optional[str] = Field(default=None, max_length=200)
    website: Optional[str] = Field(default=None, max_length=300)
    city: Optional[str] = Field(default=None, max_length=120)
    price_note: Optional[str] = Field(default=None, max_length=200)
    rating: Optional[int] = Field(default=None, ge=0, le=5)
    notes: Optional[str] = Field(default=None, max_length=1000)
    active: Optional[bool] = None


class SupplierLinkInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    supplier_id: Optional[UUID] = None
    item: Optional[str] = Field(default=None, max_length=160)
    status: Optional[Literal["cotando", "contratado", "confirmado", "cancelado"]] = None
    value: Optional[float] = Field(default=None, ge=0, le=100_000_000)
    notes: Optional[str] = Field(default=None, max_length=500)


@router.post("/projects/evento/{project_id}/radar")
async def refresh_event_radar(client_id: str, project_id: UUID, authorization: str | None = Header(default=None)):
    """Puxa de novo o clima (previsão ou clima típico) e as notícias da região do evento."""
    from services.event_radar import refresh
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    try:
        return {"project": await refresh(cid, str(project_id))}
    except StudioError as exc:
        raise _known(exc) from None


@router.get("/suppliers")
async def read_suppliers(client_id: str, authorization: str | None = Header(default=None)):
    from services.studio_suppliers import CATEGORIES, LINK_STATUSES, list_suppliers
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    return {"suppliers": await list_suppliers(cid), "categories": CATEGORIES, "statuses": list(LINK_STATUSES)}


@router.post("/suppliers", status_code=201)
async def create_supplier_route(client_id: str, body: SupplierInput, authorization: str | None = Header(default=None)):
    from services.studio_suppliers import create_supplier
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    try:
        return {"supplier": await create_supplier(cid, body.model_dump(exclude_unset=True), user_id=await require_user_id(authorization))}
    except StudioError as exc:
        raise _known(exc) from None


@router.patch("/suppliers/{supplier_id}")
async def edit_supplier(client_id: str, supplier_id: UUID, body: SupplierInput, authorization: str | None = Header(default=None)):
    from services.studio_suppliers import update_supplier
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    try:
        return {"supplier": await update_supplier(cid, str(supplier_id), body.model_dump(exclude_unset=True))}
    except StudioError as exc:
        raise _known(exc) from None


@router.delete("/suppliers/{supplier_id}")
async def remove_supplier(client_id: str, supplier_id: UUID, authorization: str | None = Header(default=None)):
    from services.studio_suppliers import delete_supplier
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    try:
        await delete_supplier(cid, str(supplier_id))
    except StudioError as exc:
        raise _known(exc) from None
    return {"ok": True}


@router.get("/projects/evento/{project_id}/suppliers")
async def read_event_suppliers(client_id: str, project_id: UUID, authorization: str | None = Header(default=None)):
    from services.studio_suppliers import event_suppliers
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    return {"links": await event_suppliers(cid, str(project_id))}


@router.post("/projects/evento/{project_id}/suppliers", status_code=201)
async def link_event_supplier(client_id: str, project_id: UUID, body: SupplierLinkInput, authorization: str | None = Header(default=None)):
    from services.studio_suppliers import link_supplier
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    try:
        return {"link": await link_supplier(cid, str(project_id), body.model_dump(mode="json", exclude_unset=True))}
    except StudioError as exc:
        raise _known(exc) from None


@router.patch("/projects/evento/{project_id}/suppliers/{link_id}")
async def edit_event_supplier(client_id: str, project_id: UUID, link_id: UUID, body: SupplierLinkInput,
                              authorization: str | None = Header(default=None)):
    from services.studio_suppliers import update_link
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    try:
        return {"link": await update_link(cid, str(project_id), str(link_id), body.model_dump(mode="json", exclude_unset=True, exclude={"supplier_id"}))}
    except StudioError as exc:
        raise _known(exc) from None


@router.delete("/projects/evento/{project_id}/suppliers/{link_id}")
async def unlink_event_supplier(client_id: str, project_id: UUID, link_id: UUID, authorization: str | None = Header(default=None)):
    from services.studio_suppliers import unlink_supplier
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    await unlink_supplier(cid, str(project_id), str(link_id))
    return {"ok": True}


@router.post("/projects/evento/{project_id}/suppliers/budget")
async def event_suppliers_to_budget(client_id: str, project_id: UUID, authorization: str | None = Header(default=None)):
    """Lança no orçamento do plano os fornecedores contratados/confirmados com valor (sem duplicar)."""
    from services.studio_suppliers import push_to_budget
    cid = await require_client_role(client_id, authorization, allowed_roles=MEMBERS)
    await _brief_team_only(authorization, cid)
    try:
        return {"project": await push_to_budget(cid, str(project_id))}
    except StudioError as exc:
        raise _known(exc) from None
