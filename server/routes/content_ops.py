"""
Clipping da marca (só a equipe Mugô) e Social Media: Redação de campanha + Matriz de Conteúdo.

Social Media é um módulo com permissão própria (team_access: social_media.view / social_media.edit):
a equipe Mugô sempre tem; um usuário do cliente só quando a Mugô libera na tela de Usuários.
A ponte para o Calendário são pautas em rascunho, que seguem a aprovação de sempre.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

import httpx
from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from services import studio_campaigns as campaigns
from services import studio_clipping as clipping
from services import studio_documents as documents
from services import studio_matrix as matrix
from services import calendar_plan_review as plan_review
from services.studio_calendar import StudioError
from services.tenant import is_agency_user, require_client_read, require_client_role, require_user_id

router = APIRouter(prefix="/api/clients/{client_id}/studio", tags=["studio-content-ops"])
AGENCY_ONLY = ("agency_admin",)
# Social Media: papel de escrita + permissão do módulo (social_media.*), checada em tenant._module_check.
SOCIAL_MEDIA = ("agency_admin", "client_admin")

ERRORS = {
    "CLIPPING_TERMS_REQUIRED": (422, "Informe pelo menos um termo da marca."),
    "CLIPPING_NOT_CONFIGURED": (409, "Configure os termos da marca antes de buscar notícias."),
    "CLIPPING_COOLDOWN": (429, "Acabamos de buscar. Tente de novo em alguns minutos."),
    "CLIPPING_NOT_FOUND": (404, "Notícia não encontrada."),
    "INTEL_LIMIT": (429, "O limite gratuito desta ação no período acabou. O histórico continua disponível; o limite "
                         "renova na próxima semana (ou mês)."),
    "INTEL_UNAVAILABLE": (503, "Novas pesquisas externas estão temporariamente indisponíveis. O histórico continua disponível."),
    "STATUS_INVALID": (400, "Status inválido."),
    "BRIEFING_REQUIRED": (422, "Dê um nome e um objetivo para a campanha."),
    "BRIEFING_DATE_INVALID": (422, "Data do briefing inválida."),
    "CAMPAIGN_NOT_FOUND": (404, "Campanha não encontrada."),
    "CHANNEL_INVALID": (400, "Peça inválida."),
    "NOTHING_FOR_CALENDAR": (409, "Esta campanha não tem post, Reels ou Stories para o Calendário."),
    "DOCUMENT_NOT_FOUND": (404, "Documento não encontrado."),
    "DOCUMENT_KIND_INVALID": (422, "Tipo de texto inválido."),
    "DOCUMENT_SAVE_FAILED": (502, "Não foi possível salvar o documento. Tente de novo."),
    "DOCUMENT_SELECTION_REQUIRED": (422, "Selecione o trecho do texto antes de pedir para a IA."),
    "DOCUMENT_INSTRUCTION_REQUIRED": (422, "Diga o que a IA deve escrever."),
    "DOCUMENT_EMPTY": (422, "O documento está vazio."),
    "TASK_NOT_FOUND": (404, "Tarefa não encontrada."),
    "MODE_INVALID": (400, "Escolha escrever com a IA ou começar em branco."),
    "DOCUMENT_DATE_REQUIRED": (422, "Escolha a data do post."),
    "ACTION_INVALID": (400, "Ação inválida."),
    "CHANNEL_INVALID": (422, "Plataforma inválida."),
    "MATRIX_PILLARS_REQUIRED": (422, "Cadastre os pilares editoriais no Perfil da marca (IA da marca) antes de gerar a matriz."),
    "MATRIX_PLATFORMS_REQUIRED": (422, "Defina as plataformas do planejamento no Perfil da marca antes de gerar a matriz."),
    "MATRIX_FREQUENCY_TOO_HIGH": (422, "A frequência semanal configurada ultrapassa o limite de 80 oportunidades por matriz."),
    "MATRIX_DATE_INVALID": (422, "Escolha uma semana a partir desta, até 4 meses à frente."),
    "MATRIX_PERIOD_INVALID": (422, "Escolha um período válido de 1 a 8 semanas."),
    "MATRIX_NOT_FOUND": (404, "Matriz não encontrada."),
    "MATRIX_SAVE_FAILED": (502, "Não foi possível salvar a matriz. Tente de novo."),
    "MATRIX_NOTHING_SELECTED": (409, "Selecione pelo menos uma oportunidade para enviar ao Calendário."),
    "MATRIX_BRIEF_INVALID": (422, "O briefing selecionado não está disponível para este cliente."),
    "PLAN_PERIOD_INVALID": (422, "Selecione um mês completo ou uma semana de segunda a domingo."),
    "PLAN_CHANGED": (409, "O calendário ou a versão mudou. Atualize e envie uma nova versão para aprovação interna."),
    "PLAN_EMPTY": (422, "O calendário está vazio neste período."),
    "PLAN_TOO_LARGE": (422, "Selecione uma semana para revisar este calendário."),
    "PLAN_STAGE_INVALID": (409, "O calendário não está aguardando esta decisão."),
    "COMMENT_REQUIRED": (422, "Descreva o ajuste necessário."),
    "MATRIX_REVIEW_CHANGED": (409, "A versão da matriz mudou. Atualize a fila antes de decidir."),
    "MATRIX_NOT_IN_REVIEW": (409, "A matriz não está aguardando decisão nesta etapa."),
    "MATRIX_PERIOD_EXPORTED": (409, "O período não pode ser alterado depois da exportação. Ajuste as datas no Calendário."),
    "MATRIX_PERIOD_HAS_CONTENT": (409, "O período escolhido deixaria pautas existentes fora da matriz."),
    "OPPORTUNITY_NOT_FOUND": (404, "Oportunidade não encontrada."),
    "MATRIX_SYNC_MIGRATION_REQUIRED": (503, "A atualização do Calendário ainda não está disponível. Nenhuma alteração foi feita."),
    "OPPORTUNITY_EXPORTED": (409, "Esta oportunidade já está no Calendário. Edite o post por lá."),
    "OPPORTUNITY_INVALID": (422, "Confira os campos da oportunidade."),
    "FORMAT_INVALID": (422, "Formato inválido para esta plataforma."),
    "EMPTY_PATCH": (400, "Nada para alterar."),
    "CREATE_FAILED": (502, "Não foi possível criar a pauta no Calendário."),
    "AI_RATE_LIMIT": (429, "Muitas gerações em sequência. Aguarde um minuto."),
    "AI_PROVIDER_NOT_CONFIGURED": (503, "IA não configurada no servidor."),
    "AI_PROVIDER_TIMEOUT": (504, "A IA demorou demais. Tente de novo."),
    "AI_PROVIDER_QUOTA": (503, "A IA está sem crédito ou cota no provedor selecionado. Confira o saldo e os limites dessa conta. O consumo por cliente está em Administração → Consumo de IA."),
    "AI_PROVIDER_AUTH": (503, "A chave do provedor de IA desta empresa foi recusada."),
    "AI_PROVIDER_PERMISSION": (403, "A chave nao possui permissao para o modelo selecionado."),
    "AI_BYOK_CREDENTIAL_MISSING": (409, "Cadastre a chave do provedor selecionado em Integracoes antes de usar a IA."),
    "AI_BYOK_CREDENTIAL_INVALID": (503, "A credencial de IA desta empresa precisa ser configurada novamente."),
    "AI_MODEL_UNAVAILABLE": (422, "O modelo selecionado nao esta disponivel para esta empresa."),
    "AI_PROVIDER_RATE": (429, "O provedor de IA pediu para esperar: limite de uso por minuto da conta. Tente de novo em 1 minuto."),
    "AI_PROVIDER_REQUEST": (502, "O provedor de IA recusou o pedido (modelo ou formato). Avise a equipe técnica: o código do erro está em Administração → Consumo de IA."),
    "AI_PROVIDER_ERROR": (502, "A IA não respondeu agora. Tente de novo."),
    "AI_INVALID_OUTPUT": (502, "A IA devolveu algo fora do formato. Tente de novo."),
}


def _http(exc: StudioError) -> HTTPException:
    status, detail = ERRORS.get(exc.code, (502, "Não foi possível concluir agora."))
    return HTTPException(status_code=status, detail=detail, headers={"Retry-After": "60"} if status == 429 else None)


class ClippingSettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    brand_terms: List[str] = Field(default_factory=list, max_length=6)
    competitor_terms: List[str] = Field(default_factory=list, max_length=6)
    exclude_terms: List[str] = Field(default_factory=list, max_length=6)
    people: Optional[List[str]] = Field(default=None, max_length=6)
    keywords: Optional[List[str]] = Field(default=None, max_length=6)
    themes: Optional[List[str]] = Field(default=None, max_length=6)
    feeds: Optional[List[str]] = Field(default=None, max_length=10)
    region: Optional[str] = Field(default=None, max_length=120)
    relevance_criteria: Optional[str] = Field(default=None, max_length=1000)
    min_relevance: Optional[int] = Field(default=None, ge=0, le=100)
    active: bool = True


class ClippingReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period: Literal["diario", "semanal", "mensal"] = "semanal"
    focus: Literal["cobertura", "concorrentes", "setor", "riscos"] = "cobertura"


class ClippingStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["novo", "lido", "arquivado"]


class ClippingCalendarInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: Optional[str] = Field(default=None, max_length=10)


Channel = Literal["meta_ads", "google_ads", "post", "reels", "stories", "whatsapp", "email"]


class BriefingInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=160)
    objective: str = Field(min_length=1, max_length=400)
    offer: str = Field(default="", max_length=600)
    audience: str = Field(default="", max_length=400)
    start: str = Field(default="", max_length=10)
    end: str = Field(default="", max_length=10)
    notes: str = Field(default="", max_length=1000)
    channels: List[Channel] = Field(default_factory=lambda: ["post", "reels", "meta_ads"], min_length=1, max_length=7)


class RegenerateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instruction: Optional[str] = Field(default=None, max_length=600)


class PieceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: Any


class CampaignStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["rascunho", "pronta", "arquivada"]


# ---------------------------------------------------------------- clipping

def _client_visible(item: Dict[str, Any]) -> bool:
    """Cliente vê só o relevante; crise/negativa crítica só depois que a equipe revisou (status ≠ novo)."""
    return item.get("relevant") is not False and not (clipping.needs_alert(item) and item.get("status") == "novo")


CLIENT_HIDDEN = {"justification", "evidence", "alert_status", "url_hash"}


@router.get("/clipping")
async def read_clipping(client_id: str, kind: Optional[str] = None, sentiment: Optional[str] = None,
                        category: Optional[str] = None,
                        q: Optional[str] = Query(default=None, max_length=60), theme: Optional[str] = Query(default=None, max_length=60),
                        min_relevance: Optional[int] = Query(default=None, ge=0, le=100), criticality: Optional[str] = None,
                        authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    # Cliente lê o clipping da própria empresa; configurar, buscar e tratar notícias é da agência.
    cid = await require_client_read(client_id, authorization)
    view = await clipping.list_clippings(cid, kind=kind, sentiment=sentiment, q=q, theme=theme,
                                         min_relevance=min_relevance, criticality=criticality, category=category)
    if await is_agency_user(authorization):
        return view
    settings = view.get("settings") or {}
    return {
        "items": [{k: v for k, v in item.items() if k not in CLIENT_HIDDEN} for item in view.get("items") or [] if _client_visible(item)],
        "week": view.get("week"),
        "settings": {"saved": settings.get("saved"), "last_run_at": settings.get("last_run_at")},
    }


@router.get("/clipping/insights")
async def clipping_insights(client_id: str, days: int = Query(default=30, ge=1, le=90), authorization: Optional[str] = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    agency = await is_agency_user(authorization)
    rows = await clipping.period_rows(cid, days, relevant_only=not agency)
    if not agency:
        rows = [r for r in rows if _client_visible(r)]
    return clipping.insights_from(rows, days)


@router.post("/clipping/report")
async def clipping_report(client_id: str, body: ClippingReportInput, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    try:
        return await clipping.build_report(cid, body.period, body.focus)
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/clipping/export")
async def clipping_export(client_id: str, days: int = Query(default=30, ge=1, le=90), authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    rows = await clipping.period_rows(cid, days)
    return Response(clipping.export_csv(rows), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="clipping-{cid}-{days}d.csv"'})


@router.post("/clipping/settings/suggest")
async def suggest_clipping_settings(client_id: str, authorization: Optional[str] = Header(default=None)):
    """Rascunho do radar pela IA (nome, contexto de negócio, perfil e posts). Não grava: a equipe revisa e salva."""
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    from services.business_brain import suggest_radar
    from services.studio_engines import throttle
    try:
        throttle(cid)
        return await suggest_radar(cid)
    except StudioError as exc:
        raise _http(exc) from None


@router.put("/clipping/settings")
async def write_clipping_settings(client_id: str, body: ClippingSettingsInput, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    uid = await require_user_id(authorization)
    try:
        return await clipping.save_settings(cid, body.model_dump(exclude_none=True), user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None
    except httpx.HTTPStatusError as exc:
        # Coluna do radar ausente no banco (migração 000073 não aplicada): erro claro em vez de 500 sem CORS.
        print(f"[clipping] save_settings client_id={cid} status={exc.response.status_code if exc.response is not None else '?'}")
        raise HTTPException(status_code=503, detail="Não foi possível salvar o radar: o banco ainda não tem os campos novos "
                                                    "do clipping (migração 000073). Fale com a equipe técnica.") from None


@router.post("/clipping/refresh")
async def refresh_clipping(client_id: str, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    try:
        return await clipping.refresh(cid, manual=True)
    except StudioError as exc:
        raise _http(exc) from None


@router.patch("/clipping/{clipping_id}")
async def update_clipping(client_id: str, clipping_id: UUID, body: ClippingStatusInput, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    try:
        return await clipping.set_status(cid, str(clipping_id), body.status)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/clipping/{clipping_id}/calendar")
async def clipping_to_calendar(client_id: str, clipping_id: UUID, body: ClippingCalendarInput, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    uid = await require_user_id(authorization)
    try:
        return await clipping.to_calendar(cid, str(clipping_id), user_id=uid, date_iso=body.date)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/clipping/{clipping_id}/analyze")
async def clipping_deep_analysis(client_id: str, clipping_id: UUID, authorization: Optional[str] = Header(default=None)):
    """Lê a matéria original e refaz a análise com o texto completo (limite de recomendações da semana)."""
    from services import clipping_intel
    from services.studio_engines import throttle
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    try:
        throttle(cid)
        return await clipping_intel.deep_analysis(cid, str(clipping_id))
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/clipping/{clipping_id}/reference")
async def clipping_save_reference(client_id: str, clipping_id: UUID, authorization: Optional[str] = Header(default=None)):
    from services import clipping_intel
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    try:
        return await clipping_intel.save_reference(cid, str(clipping_id))
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/clipping/{clipping_id}/briefing")
async def clipping_to_briefing(client_id: str, clipping_id: UUID, authorization: Optional[str] = Header(default=None)):
    from services import clipping_intel
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    uid = await require_user_id(authorization)
    try:
        return await clipping_intel.to_brief(cid, str(clipping_id), user_id=uid, author="Equipe Mugô")
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/clipping/intel-status")
async def clipping_intel_status(client_id: str, authorization: Optional[str] = Header(default=None)):
    from services import clipping_intel
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    return await clipping_intel.intel_status(cid)


# ---------------------------------------------------------------- campanhas

@router.get("/campaigns")
async def read_campaigns(client_id: str, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    return {"campaigns": await campaigns.list_campaigns(cid), "channels": campaigns.CHANNEL_LABELS, "limits": campaigns.LIMITS}


@router.post("/campaigns", status_code=201)
async def create_campaign(client_id: str, body: BriefingInput, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    uid = await require_user_id(authorization)
    try:
        return {"campaign": await campaigns.generate(cid, body.model_dump(), user_id=uid)}
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/campaigns/{campaign_id}")
async def read_campaign(client_id: str, campaign_id: UUID, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"campaign": await campaigns.get_campaign(cid, str(campaign_id))}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/campaigns/{campaign_id}/pieces/{channel}/regenerate")
async def regenerate_piece(client_id: str, campaign_id: UUID, channel: Channel, body: RegenerateInput,
                           authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"campaign": await campaigns.regenerate_piece(cid, str(campaign_id), channel, instruction=body.instruction)}
    except StudioError as exc:
        raise _http(exc) from None


@router.put("/campaigns/{campaign_id}/pieces/{channel}")
async def edit_piece(client_id: str, campaign_id: UUID, channel: Channel, body: PieceInput, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"campaign": await campaigns.edit_piece(cid, str(campaign_id), channel, body.content)}
    except StudioError as exc:
        raise _http(exc) from None


@router.patch("/campaigns/{campaign_id}")
async def update_campaign(client_id: str, campaign_id: UUID, body: CampaignStatusInput, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"campaign": await campaigns.set_status(cid, str(campaign_id), body.status)}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/campaigns/{campaign_id}/calendar")
async def campaign_to_calendar(client_id: str, campaign_id: UUID, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    uid = await require_user_id(authorization)
    try:
        return await campaigns.to_calendar(cid, str(campaign_id), user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None


# ---------------------------------------------------------------- matriz de conteúdo

Platform = Literal["instagram", "facebook", "tiktok", "linkedin", "youtube", "pinterest"]
MatrixFormat = Literal["reels", "carrossel", "imagem", "stories", "video"]


class MatrixInput(BaseModel):
    """Campos legados são aceitos durante o rollout, mas a geração usa somente o Perfil da marca."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    week_start: str = Field(default="", max_length=10)
    platforms: List[Platform] = Field(default_factory=list, max_length=6)
    pillars: List[str] = Field(default_factory=list, max_length=8)
    per_week: int = Field(default=3, ge=1, le=5)
    focus: str = Field(default="", max_length=1000)
    # Período variável: de 1 a 8 semanas a partir da segunda da data de início. Vazio = 4 semanas, próxima segunda.
    weeks: Optional[int] = Field(default=None, ge=1, le=8)
    start: str = Field(default="", max_length=10)
    brief_id: Optional[UUID] = None
    manual: bool = False


class AgentRunInput(BaseModel):
    """Período e foco da esteira. ``auto`` roda tudo direto, sem parar na Matriz."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    focus: str = Field(default="", max_length=1000)
    weeks: Optional[int] = Field(default=None, ge=1, le=8)
    start: str = Field(default="", max_length=10)
    auto: bool = False


class OpportunityPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    platform: Optional[Platform] = None
    pillar: Optional[str] = Field(default=None, min_length=1, max_length=120)
    week: Optional[int] = Field(default=None, ge=1, le=8)
    weekday: Optional[int] = Field(default=None, ge=0, le=6)
    format: Optional[MatrixFormat] = None
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    hook: Optional[str] = Field(default=None, max_length=400)
    angle: Optional[str] = Field(default=None, max_length=600)
    caption_draft: Optional[str] = Field(default=None, max_length=4000)
    rationale: Optional[str] = Field(default=None, max_length=1200)
    script: Optional[str] = Field(default=None, max_length=4000)
    visual_idea: Optional[str] = Field(default=None, max_length=2000)
    status: Optional[Literal["sugerida", "selecionada", "descartada"]] = None


class OpportunityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    platform: Platform
    pillar: str = Field(min_length=1, max_length=120)
    week: int = Field(ge=1, le=8)
    weekday: int = Field(ge=0, le=6)
    format: MatrixFormat
    title: str = Field(min_length=1, max_length=200)
    hook: Optional[str] = Field(default=None, max_length=400)
    angle: Optional[str] = Field(default=None, max_length=600)
    caption_draft: Optional[str] = Field(default=None, max_length=4000)
    rationale: Optional[str] = Field(default=None, max_length=1200)
    script: Optional[str] = Field(default=None, max_length=4000)
    visual_idea: Optional[str] = Field(default=None, max_length=2000)


class BulkStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: List[UUID] = Field(min_length=1, max_length=80)
    status: Literal["sugerida", "selecionada", "descartada"]


class ExportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: Optional[List[UUID]] = Field(default=None, max_length=80)


class MatrixApprovalCommentInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    opportunity_id: Optional[UUID] = None
    comment: str = Field(min_length=1, max_length=2000)


class MatrixApprovalDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["aprovar", "solicitar_ajuste"]
    version: Optional[int] = Field(default=None, ge=1)
    comment: Optional[str] = Field(default=None, max_length=2000)


class MatrixBriefingInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    brief_id: Optional[UUID] = None
    focus: Optional[str] = Field(default=None, max_length=1000)


class MatrixPeriodInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    weeks: int = Field(ge=1, le=8)
    start: str = Field(min_length=10, max_length=10)


async def _matrix_approver(client_id: str, authorization: Optional[str]) -> None:
    if await is_agency_user(authorization, client_id):
        return
    from services.team_access import member_access
    access = await member_access(client_id, await require_user_id(authorization))
    if "tasks.approve" not in set((access or {}).get("codes") or []):
        raise HTTPException(status_code=403, detail="Só responsáveis pela aprovação interna podem decidir esta matriz.")


def _matrix_actor(authorization: Optional[str], user_id: str) -> str:
    from routes.studio import _chat_author
    return _chat_author(authorization, user_id)


@router.get("/agents/run")
async def read_agent_run(client_id: str, authorization: Optional[str] = Header(default=None)):
    """Última execução da esteira de agentes (a tela acompanha ao vivo) e a lista de agentes."""
    from services import studio_agents as agents
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    return {"run": await agents.latest_run(cid), "steps": agents.STEPS}


@router.post("/agents/run", status_code=202)
async def start_agent_run(client_id: str, body: Optional[AgentRunInput] = None, authorization: Optional[str] = Header(default=None)):
    """Fase 1 em segundo plano: pesquisa → Matriz do período, e PARA na Matriz para a equipe conferir.
    Com a esteira ocupada, o pedido entra na fila. Só a equipe Mugô."""
    from services import studio_agents as agents
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    uid = await require_user_id(authorization)
    if not await is_agency_user(authorization):
        raise HTTPException(status_code=403, detail="Só a equipe Mugô roda a esteira de agentes.")
    data = body or AgentRunInput()
    try:
        run = await agents.start_run(cid, user_id=uid, focus=data.focus or None, weeks=data.weeks,
                                     start=data.start or None, auto=data.auto)
        return {"run": run, "steps": agents.STEPS}
    except StudioError as exc:
        if exc.code == "AGENTS_RUNNING":
            raise HTTPException(status_code=409, detail=str(exc)) from None
        raise _http(exc) from None


@router.post("/agents/run/{run_id}/continue", status_code=202)
async def continue_agent_run(client_id: str, run_id: UUID, authorization: Optional[str] = Header(default=None)):
    """'Gerar conteúdo': a equipe conferiu a Matriz e a esteira segue (redação → revisão → Calendário →
    briefing de arte → revisão interna) só com as pautas que ficaram. Só a equipe Mugô."""
    from services import studio_agents as agents
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    uid = await require_user_id(authorization)
    if not await is_agency_user(authorization):
        raise HTTPException(status_code=403, detail="Só a equipe Mugô roda a esteira de agentes.")
    try:
        return {"run": await agents.continue_run(cid, str(run_id), user_id=uid), "steps": agents.STEPS}
    except StudioError as exc:
        if exc.code == "AGENTS_NOT_WAITING":
            raise HTTPException(status_code=409, detail=str(exc)) from None
        raise _http(exc) from None


@router.post("/agents/run/{run_id}/cancel")
async def cancel_agent_run(client_id: str, run_id: UUID, authorization: Optional[str] = Header(default=None)):
    """Descarta a esteira parada na Matriz (a Matriz fica salva) ou um pedido na fila. Só a equipe Mugô."""
    from services import studio_agents as agents
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    if not await is_agency_user(authorization):
        raise HTTPException(status_code=403, detail="Só a equipe Mugô mexe na esteira de agentes.")
    try:
        return {"run": await agents.cancel_run(cid, str(run_id)), "steps": agents.STEPS}
    except StudioError as exc:
        if exc.code == "AGENTS_NOT_WAITING":
            raise HTTPException(status_code=409, detail=str(exc)) from None
        raise _http(exc) from None


@router.get("/matrix")
async def read_matrices(client_id: str, authorization: Optional[str] = Header(default=None), month: Optional[str] = None, include_archived: bool = False):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    from services.studio_calendar import CHANNEL_LABELS
    try:
        matrices = await matrix.list_matrices(cid, month=month, include_archived=include_archived) if month or include_archived else await matrix.list_matrices(cid)
        return {"matrices": matrices, "platforms": CHANNEL_LABELS,
                "platform_formats": {k: list(v) for k, v in matrix.PLATFORM_FORMATS.items()}}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/matrix", status_code=201)
async def create_matrix(client_id: str, body: Optional[MatrixInput] = None, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    uid = await require_user_id(authorization)
    from services.commercial_access import local_editorial_artifact_access
    if await local_editorial_artifact_access(cid, uid):
        # The existing manual branch does not invoke the paid engine. Briefing
        # attachment is a separate source authorization, still under review.
        if body is None or not body.manual or body.brief_id is not None:
            raise HTTPException(403, "A geração por IA ou vínculo de Briefing ainda não está habilitado nesta operação.")
    try:
        return {"matrix": await matrix.generate(cid, body.model_dump() if body else {}, user_id=uid)}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/matrix/{matrix_id}/complete")
async def complete_matrix(client_id: str, matrix_id: UUID, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"matrix": await matrix.complete(cid, str(matrix_id))}
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/matrix/{matrix_id}")
async def read_matrix(client_id: str, matrix_id: UUID, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"matrix": await matrix.get_matrix(cid, str(matrix_id))}
    except StudioError as exc:
        raise _http(exc) from None


@router.patch("/matrix/{matrix_id}/briefing")
async def update_matrix_briefing(client_id: str, matrix_id: UUID, body: MatrixBriefingInput,
                                  authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"matrix": await matrix.set_briefing(cid, str(matrix_id),
                                                     brief_id=str(body.brief_id) if body.brief_id else None,
                                                     focus=body.focus)}
    except StudioError as exc:
        raise _http(exc) from None


@router.patch("/matrix/{matrix_id}/period")
async def update_matrix_period(client_id: str, matrix_id: UUID, body: MatrixPeriodInput,
                               authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"matrix": await matrix.set_period(cid, str(matrix_id), weeks=body.weeks, start=body.start)}
    except StudioError as exc:
        raise _http(exc) from None


@router.delete("/matrix/{matrix_id}")
async def archive_matrix(client_id: str, matrix_id: UUID, authorization: Optional[str] = Header(default=None)):
    """Arquiva (some da lista); as pautas que já foram para o Calendário ficam lá."""
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"matrix": await matrix.archive(cid, str(matrix_id))}
    except StudioError as exc:
        raise _http(exc) from None


@router.patch("/matrix/{matrix_id}/opportunities/{opportunity_id}")
async def update_opportunity(client_id: str, matrix_id: UUID, opportunity_id: UUID, body: OpportunityPatch,
                             authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"opportunity": await matrix.update_opportunity(cid, str(opportunity_id), body.model_dump(exclude_none=True), matrix_id=str(matrix_id))}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/matrix/{matrix_id}/opportunities", status_code=201)
async def add_opportunity(client_id: str, matrix_id: UUID, body: OpportunityCreate,
                          authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"opportunity": await matrix.create_opportunity(cid, str(matrix_id), body.model_dump())}
    except StudioError as exc:
        raise _http(exc) from None


@router.delete("/matrix/{matrix_id}/opportunities/{opportunity_id}")
async def remove_opportunity(client_id: str, matrix_id: UUID, opportunity_id: UUID,
                             authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"opportunity": await matrix.delete_opportunity(cid, str(matrix_id), str(opportunity_id))}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/matrix/{matrix_id}/opportunities/{opportunity_id}/refine")
async def refine_opportunity(client_id: str, matrix_id: UUID, opportunity_id: UUID, body: RegenerateInput,
                             authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"opportunity": await matrix.refine_opportunity(cid, str(opportunity_id), instruction=body.instruction, matrix_id=str(matrix_id))}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/matrix/{matrix_id}/opportunities/{opportunity_id}/content")
async def create_opportunity_content(client_id: str, matrix_id: UUID, opportunity_id: UUID, body: RegenerateInput,
                                     authorization: Optional[str] = Header(default=None)):
    """Cria o conteúdo da pauta na Matriz: gancho, legenda, roteiro e ideia de imagem."""
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"opportunity": await matrix.create_content(cid, str(opportunity_id), instruction=body.instruction, matrix_id=str(matrix_id))}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/matrix/{matrix_id}/status")
async def bulk_status(client_id: str, matrix_id: UUID, body: BulkStatusInput, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return await matrix.set_many_status(cid, str(matrix_id), [str(i) for i in body.ids], body.status)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/matrix/{matrix_id}/calendar")
async def matrix_to_calendar(client_id: str, matrix_id: UUID, body: Optional[ExportInput] = None,
                             authorization: Optional[str] = Header(default=None)):
    """Selecionadas viram rascunho no Calendário (origem "matriz"). Repetir não duplica."""
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    uid = await require_user_id(authorization)
    ids = [str(i) for i in (body.ids or [])] if body else []
    try:
        result = await matrix.export_to_calendar(cid, str(matrix_id), user_id=uid, ids=ids or None)
    except StudioError as exc:
        raise _http(exc) from None
    if result["created_ids"]:
        from routes.studio import _chat_author
        from services.studio_history import record
        author = _chat_author(authorization, uid)
        for item_id in result["created_ids"]:
            await record(cid, item_id, "criou a pauta pela Matriz de conteúdo", actor_name=author, actor_id=uid)
    return result


@router.post("/matrix/{matrix_id}/approval/submit")
async def submit_matrix_approval(client_id: str, matrix_id: UUID, authorization: Optional[str] = Header(default=None)):
    """Submete a matriz inteira; não altera a aprovação posterior de cada post do Calendário."""
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    uid = await require_user_id(authorization)
    try:
        return {"matrix": await matrix.submit_approval(cid, str(matrix_id), actor_id=uid,
                                                         actor_name=_matrix_actor(authorization, uid))}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/matrix/{matrix_id}/approval/comments")
async def comment_matrix_approval(client_id: str, matrix_id: UUID, body: MatrixApprovalCommentInput,
                                  authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    await _matrix_approver(cid, authorization)
    uid = await require_user_id(authorization)
    try:
        return {"matrix": await matrix.approval_comment(cid, str(matrix_id),
                                                          opportunity_id=str(body.opportunity_id) if body.opportunity_id else None,
                                                          comment=body.comment, actor_id=uid,
                                                          actor_name=_matrix_actor(authorization, uid))}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/matrix/{matrix_id}/approval/decision")
async def decide_matrix_approval(client_id: str, matrix_id: UUID, body: MatrixApprovalDecisionInput,
                                 authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    await _matrix_approver(cid, authorization)
    uid = await require_user_id(authorization)
    try:
        return {"matrix": await matrix.decide_approval(cid, str(matrix_id), decision=body.decision,
                                                         comment=body.comment, actor_id=uid,
                                                         actor_name=_matrix_actor(authorization, uid), expected_version=body.version)}
    except StudioError as exc:
        raise _http(exc) from None


class MatrixFinalForwardInput(BaseModel):
    version: int = Field(ge=1)


@router.post("/matrix/{matrix_id}/approval/forward-final")
async def forward_matrix_final(client_id: str, matrix_id: UUID, body: MatrixFinalForwardInput,
                               authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    await _matrix_approver(cid, authorization)
    uid = await require_user_id(authorization)
    try:
        return {"matrix": await matrix.forward_final(cid, str(matrix_id), actor_id=uid,
                    actor_name=_matrix_actor(authorization, uid), expected_version=body.version)}
    except StudioError as exc:
        raise _http(exc) from None


async def _final_matrix_access(cid: str, authorization: Optional[str], *, edit: bool = False) -> None:
    if not await is_agency_user(authorization, cid):
        from services.team_access import member_access
        access = await member_access(cid, await require_user_id(authorization))
        code = "final_approval.edit" if edit else "final_approval.view"
        if not access or access.get("status") != "active" or code not in set(access.get("codes") or []):
            raise HTTPException(status_code=403, detail="Sem permissão para esta aprovação final.")


@router.get("/approvals/matrices")
async def final_matrices(client_id: str, month: str, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    await _final_matrix_access(cid, authorization)
    try:
        return {"matrices": await matrix.final_queue(cid, month)}
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/approvals/matrices/{matrix_id}")
async def read_final_matrix(client_id: str, matrix_id: UUID, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    await _final_matrix_access(cid, authorization)
    try:
        return {"matrix": await matrix.final_preview(cid, str(matrix_id))}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/approvals/matrices/{matrix_id}/decision")
async def decide_final_matrix(client_id: str, matrix_id: UUID, body: MatrixApprovalDecisionInput,
                              authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=("agency_admin", "client_admin", "viewer"))
    await _final_matrix_access(cid, authorization, edit=True)
    if body.version is None:
        raise HTTPException(status_code=422, detail="Informe a versão em aprovação.")
    uid = await require_user_id(authorization)
    try:
        await matrix.decide_approval(cid, str(matrix_id), decision=body.decision, comment=body.comment,
            actor_id=uid, actor_name=_matrix_actor(authorization, uid), expected_version=body.version, final=True)
        return {"ok": True}
    except StudioError as exc:
        raise _http(exc) from None


class CalendarPlanAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: date
    end: date
    version: int = Field(ge=0)
    action: Literal["submit","forward","internal_approve","internal_changes","final_approve","final_changes"]
    comment: Optional[str] = Field(default=None,max_length=1000)


@router.get("/calendar/plan-reviews/state")
async def calendar_plan_state(client_id: str, start: date, end: date, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    if not await is_agency_user(authorization,cid):
        raise HTTPException(status_code=403,detail="Somente a equipe pode preparar o calendário.")
    try:
        return await plan_review.state(cid,start,end)
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/calendar/plan-reviews")
async def internal_calendar_plans(client_id: str, month: str, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_read(client_id, authorization)
    await _matrix_approver(cid,authorization)
    try:
        return {"reviews":await plan_review.queue(cid,month)}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/calendar/plan-reviews")
async def internal_calendar_plan_action(client_id: str, body: CalendarPlanAction, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id,authorization,allowed_roles=("agency_admin","client_admin","viewer"))
    if body.action in ("submit","forward"):
        if not await is_agency_user(authorization,cid):
            raise HTTPException(status_code=403,detail="Somente a equipe pode encaminhar o calendário.")
    elif body.action in ("internal_approve","internal_changes"):
        await _matrix_approver(cid,authorization)
    else:
        raise HTTPException(status_code=403,detail="A decisão final usa outra fila.")
    uid=await require_user_id(authorization)
    try:
        return await plan_review.transition(cid,body.start,body.end,body.action,body.version,uid,
                                            _matrix_actor(authorization,uid),body.comment)
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/approvals/calendar-plans")
async def final_calendar_plans(client_id: str,month: str,authorization: Optional[str] = Header(default=None)):
    cid=await require_client_read(client_id,authorization)
    await _final_matrix_access(cid,authorization)
    try:
        return {"reviews":await plan_review.queue(cid,month,final=True)}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/approvals/calendar-plans")
async def final_calendar_plan_action(client_id: str,body: CalendarPlanAction,authorization: Optional[str] = Header(default=None)):
    cid=await require_client_role(client_id,authorization,allowed_roles=("agency_admin","client_admin","viewer"))
    await _final_matrix_access(cid,authorization,edit=True)
    if body.action not in ("final_approve","final_changes"):
        raise HTTPException(status_code=403,detail="A decisão deve corresponder à etapa final.")
    uid=await require_user_id(authorization)
    try:
        return await plan_review.transition(cid,body.start,body.end,body.action,body.version,uid,
                                            _matrix_actor(authorization,uid),body.comment)
    except StudioError as exc:
        raise _http(exc) from None


# ---------------------------------------------------------------- redação (editor de texto)

DocKind = Literal["livre", "post", "legenda", "roteiro", "artigo", "email", "release", "campanha"]


class DocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="Sem título", max_length=200)
    kind: DocKind = "livre"
    content_html: str = Field(default="", max_length=300_000)


class DocumentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Optional[str] = Field(default=None, max_length=200)
    kind: Optional[DocKind] = None
    content_html: Optional[str] = Field(default=None, max_length=300_000)
    status: Optional[Literal["rascunho", "arquivado"]] = None


class DocumentAIInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["escrever", "continuar", "reescrever", "encurtar", "expandir", "corrigir", "titulos"]
    kind: DocKind = "livre"
    title: str = Field(default="", max_length=200)
    instruction: str = Field(default="", max_length=1500)
    selection: str = Field(default="", max_length=12000)
    document_text: str = Field(default="", max_length=100_000)


class DocumentCalendarInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scheduled_at: Optional[str] = Field(default=None, max_length=40)
    channel: Platform = "instagram"
    format: MatrixFormat = "imagem"


@router.get("/documents")
async def read_documents(client_id: str, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    return {"documents": await documents.list_documents(cid), "kinds": documents.KINDS}


@router.post("/documents", status_code=201)
async def create_document(client_id: str, body: DocumentCreate, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    uid = await require_user_id(authorization)
    try:
        return {"document": await documents.create_document(cid, body.model_dump(), user_id=uid)}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/documents/ai")
async def document_ai(client_id: str, body: DocumentAIInput, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return await documents.ai_write(cid, body.model_dump())
    except StudioError as exc:
        raise _http(exc) from None


@router.get("/documents/{document_id}")
async def read_document(client_id: str, document_id: UUID, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    try:
        return {"document": await documents.get_document(cid, str(document_id))}
    except StudioError as exc:
        raise _http(exc) from None


@router.patch("/documents/{document_id}")
async def update_document(client_id: str, document_id: UUID, body: DocumentPatch, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    uid = await require_user_id(authorization)
    try:
        return {"document": await documents.update_document(cid, str(document_id), body.model_dump(exclude_none=True), user_id=uid)}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/documents/{document_id}/calendar")
async def document_to_calendar(client_id: str, document_id: UUID, body: DocumentCalendarInput,
                               authorization: Optional[str] = Header(default=None)):
    """O texto vira post em rascunho no Calendário. Repetir atualiza a mesma pauta (não duplica)."""
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    uid = await require_user_id(authorization)
    try:
        result = await documents.to_calendar(cid, str(document_id), body.model_dump(), user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None
    if result.get("created"):
        from routes.studio import _chat_author
        from services.studio_history import record
        await record(cid, result["calendar_item_id"], "criou a pauta pela Redação", actor_name=_chat_author(authorization, uid), actor_id=uid)
    return result


class DocumentFromTaskInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    mode: Literal["ia", "branco"] = "ia"
    deliverable: str = Field(default="", max_length=160)
    new_version: bool = False


@router.post("/documents/from-task/{task_id}", status_code=201)
async def document_from_task(client_id: str, task_id: UUID, body: DocumentFromTaskInput,
                             authorization: Optional[str] = Header(default=None)):
    """Kanban → Redação: documento escrito a partir do briefing da tarefa (ou em branco), ligado a ela."""
    from routes.crm import _task_scope
    from services import redacao_from_task
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    uid = await require_user_id(authorization)
    scope = await _task_scope(authorization, cid)
    try:
        return await redacao_from_task.document_from_task(cid, str(task_id), scope, user_id=uid, mode=body.mode,
                                                          deliverable=body.deliverable, new_version=body.new_version)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/documents/{document_id}/email", status_code=201)
async def document_to_email(client_id: str, document_id: UUID, authorization: Optional[str] = Header(default=None)):
    """Redação → E-mail Marketing: o texto vira rascunho de e-mail (quem cria e-mail: admin do cliente ou equipe)."""
    from services import redacao_from_task
    cid = await require_client_role(client_id, authorization, allowed_roles=SOCIAL_MEDIA)
    await require_client_role(cid, authorization, allowed_roles=("agency_admin", "client_admin"))
    uid = await require_user_id(authorization)
    try:
        return await redacao_from_task.document_to_email(cid, str(document_id), user_id=uid)
    except StudioError as exc:
        raise _http(exc) from None


# ---------------------------------------------------------------- saúde da marca
# Painel: quem lê o clipping lê o painel (cliente vê sem os alertas). Alertas e termos sensíveis: só a agência.

class BrandHealthSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sensitive_terms: Optional[List[str]] = Field(default=None, max_length=40)
    index_drop_points: Optional[int] = Field(default=None, ge=3, le=50)
    negative_day_pct: Optional[int] = Field(default=None, ge=5, le=80)


def _health_error(exc: StudioError) -> HTTPException:
    status = {"PERIOD_INVALID": 422, "ALERT_NOT_FOUND": 404, "MENTION_NOT_FOUND": 404, "REVIEW_UNAVAILABLE": 409}.get(exc.code, 502)
    return HTTPException(status, str(exc) or "Não foi possível carregar a saúde da marca agora.")


@router.get("/clipping/health")
async def brand_health_summary(client_id: str, start: date, end: date,
                               grain: Literal["day", "week", "month", "quarter", "year"] = "week",
                               sources: str = Query(default="news,comments,direct", max_length=40),
                               authorization: Optional[str] = Header(default=None)):
    from services import brand_health
    cid = await require_client_read(client_id, authorization)
    agency = await is_agency_user(authorization)
    try:
        return await brand_health.summary(cid, start=start, end=end, grain=grain,
                                          sources=[s.strip() for s in sources.split(",") if s.strip()], with_alerts=agency)
    except StudioError as exc:
        raise _health_error(exc) from None


@router.get("/clipping/health/alerts")
async def brand_health_alerts(client_id: str, authorization: Optional[str] = Header(default=None)):
    from services import brand_health
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    return {"alerts": await brand_health.list_alerts(cid), "settings": await brand_health.get_settings(cid)}


@router.post("/clipping/health/alerts/{alert_id}/resolve")
async def brand_health_resolve(client_id: str, alert_id: UUID, authorization: Optional[str] = Header(default=None)):
    from services import brand_health
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    try:
        return await brand_health.resolve_alert(cid, str(alert_id), user_id=await require_user_id(authorization))
    except StudioError as exc:
        raise _health_error(exc) from None


@router.post("/clipping/health/analyze")
async def brand_health_analyze(client_id: str, authorization: Optional[str] = Header(default=None)):
    from services import brand_health
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    try:
        return await brand_health.analyze_now(cid)
    except StudioError as exc:
        raise _health_error(exc) from None


@router.put("/clipping/health/settings")
async def brand_health_settings(client_id: str, body: BrandHealthSettings, authorization: Optional[str] = Header(default=None)):
    from services import brand_health
    cid = await require_client_role(client_id, authorization, allowed_roles=AGENCY_ONLY)
    return await brand_health.save_settings(cid, user_id=await require_user_id(authorization), **body.model_dump(exclude_unset=True))


class MentionReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sentiment: Optional[Literal["positivo", "neutro", "misto", "negativo"]] = None
    excluded: Optional[bool] = None
    reset: bool = False
    theme: Optional[str] = Field(default=None, max_length=80)


@router.get("/clipping/health/mentions")
async def brand_health_mentions(client_id: str, start: date, end: date, source: Literal["comments", "direct"] = "comments",
                                show: str = Query(default="todos", max_length=20), offset: int = Query(default=0, ge=0, le=5000),
                                limit: int = Query(default=30, ge=1, le=50), authorization: Optional[str] = Header(default=None)):
    """Comentários/Direct um a um, com a origem (o "!"). Quem lê o painel vê; quem pode editar os pesos revisa."""
    from services import brand_health
    cid = await require_client_read(client_id, authorization)
    try:
        result = await brand_health.list_mentions(cid, start=start, end=end, source=source, show=show, limit=limit, offset=offset)
    except StudioError as exc:
        raise _health_error(exc) from None
    return {**result, "can_review": result.get("review_enabled", False) and await _can_edit_weights(cid, authorization)}


@router.patch("/clipping/health/mentions/{source}/{mention_id}")
async def brand_health_review(client_id: str, source: Literal["comments", "direct"], mention_id: str, body: MentionReview,
                              authorization: Optional[str] = Header(default=None)):
    """Equipe corrige o sentimento da IA ou tira o comentário da avaliação da marca."""
    from services import brand_health
    cid = await require_client_role(client_id, authorization, allowed_roles=WEIGHT_EDITORS)
    try:
        return await brand_health.review_mention(cid, source=source, mention_id=mention_id[:64], user_id=await require_user_id(authorization),
                                                 sentiment=body.sentiment, excluded=body.excluded, reset=body.reset, theme=body.theme)
    except StudioError as exc:
        raise _health_error(exc) from None


# Índice de saúde MUGOVERSO: quem lê o painel vê a nota; pesos editáveis pela equipe Mugô e pelo admin do cliente.
WEIGHT_EDITORS = ("agency_admin", "client_admin")


class BrandHealthWeights(BaseModel):
    model_config = ConfigDict(extra="forbid")
    weights: Dict[str, int] = Field(max_length=10)


async def _can_edit_weights(client_id: str, authorization: Optional[str]) -> bool:
    try:
        await require_client_role(client_id, authorization, allowed_roles=WEIGHT_EDITORS)
        return True
    except HTTPException:
        return False


@router.get("/clipping/health/index")
async def brand_health_index(client_id: str, start: date, end: date, authorization: Optional[str] = Header(default=None)):
    from services import brand_health_index
    cid = await require_client_read(client_id, authorization)
    agency = await is_agency_user(authorization)
    try:
        result = await brand_health_index.compute(cid, start=start, end=end, with_alert_detail=agency)
    except StudioError as exc:
        raise _health_error(exc) from None
    return {**result, "can_edit_weights": await _can_edit_weights(cid, authorization)}


@router.put("/clipping/health/weights")
async def brand_health_weights(client_id: str, body: BrandHealthWeights, authorization: Optional[str] = Header(default=None)):
    from services import brand_health_index
    cid = await require_client_role(client_id, authorization, allowed_roles=WEIGHT_EDITORS)
    try:
        return await brand_health_index.save_weights(cid, body.weights, user_id=await require_user_id(authorization))
    except StudioError as exc:
        raise HTTPException(422 if exc.code == "WEIGHTS_INVALID" else 502, str(exc)) from None
