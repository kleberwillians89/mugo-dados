"""Inteligência externa nos módulos (Mídia On, Social Media, Prospecção, E-commerce) e leitura reaproveitada.

Gerar recomendação consome pesquisa (limite gratuito da empresa); ler as recomendações guardadas não pesquisa.
Rascunho é sempre rascunho: nada é publicado, enviado nem alterado em campanha.
"""
from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from services import intel_digest, intel_modules
from services.studio_calendar import StudioError
from services.tenant import require_client_read, require_client_role, require_user_id
from services.error_status import fallback as _fallback_status

router = APIRouter(prefix="/api/clients/{client_id}/intel", tags=["intel-modules"])
WRITERS = ("agency_admin", "client_admin")
ERRORS = {
    "INTEL_LIMIT": (429, "O limite gratuito desta ação no período acabou. As recomendações anteriores continuam disponíveis."),
    "INTEL_UNAVAILABLE": (503, "Novas pesquisas externas estão temporariamente indisponíveis. O histórico continua disponível."),
    "INTEL_MODULE_INVALID": (400, "Módulo inválido."),
    "INTEL_INSIGHT_NOT_FOUND": (404, "Recomendação não encontrada."),
    "INTEL_PROSPECT_UNAVAILABLE": (503, "As oportunidades da Prospecção ainda não estão ativas neste ambiente (falta a migração da Prospecção)."),
    "AI_PROVIDER_QUOTA": (503, "A IA está sem crédito no provedor desta empresa."),
    "AI_DISABLED": (409, "A IA está desligada para esta empresa. Siga no modo manual."),
}


def _http(exc: StudioError, fallback: str = "Não foi possível gerar as recomendações agora. Tente de novo.") -> HTTPException:
    status, detail = ERRORS.get(exc.code) or _fallback_status(exc.code, (502, fallback))
    print(f"[intel_modules] error code={exc.code}")
    return HTTPException(status_code=status, detail=detail)


DRAFT_FAIL = "Não foi possível criar o rascunho agora. Tente de novo."


class GenerateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Optional[str] = Field(default=None, max_length=100)
    location: Optional[str] = Field(default=None, max_length=100)


@router.get("/insights")
async def read_insights(client_id: str, module: Optional[str] = None, limit: int = Query(default=1, ge=1, le=20),
                        authorization: Optional[str] = Header(default=None)):
    """Últimas recomendações guardadas (sem nova pesquisa). Base do reaproveitamento nos demais módulos."""
    cid = await require_client_read(client_id, authorization)
    try:
        return {"items": await intel_modules.latest(cid, module, limit=limit)}
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/insights/{module}")
async def generate_insights(client_id: str, module: str, body: GenerateInput, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    if module == "prospeccao" and not (body.category and body.category.strip()):
        raise HTTPException(status_code=422, detail="Informe o segmento das empresas que quer prospectar.")
    from services.studio_engines import throttle
    try:
        throttle(cid)
        return await intel_modules.generate(cid, module, user_id=uid,
                                            extra={"category": body.category or "", "location": body.location or ""})
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/insights/{insight_id}/recommendations/{index}/draft")
async def recommendation_to_draft(client_id: str, insight_id: UUID, index: int, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    try:
        return await intel_modules.to_draft(cid, str(insight_id), index, user_id=uid, author="Equipe Mugô")
    except StudioError as exc:
        raise _http(exc, DRAFT_FAIL) from None


class DraftInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origin: str = Field(pattern=r"^(insight|clipping)$")
    item_id: UUID
    index: Optional[int] = Field(default=None, ge=0, le=50)


@router.get("/digest/{consumer}")
async def read_digest(client_id: str, consumer: str, authorization: Optional[str] = Header(default=None)):
    """Inteligência já coletada para a tela (Dashboard, CRM, WhatsApp, E-mail, Calendário, LPs, Biblioteca). Sem pesquisa."""
    cid = await require_client_read(client_id, authorization)
    try:
        return await intel_digest.digest(cid, consumer)
    except StudioError as exc:
        raise _http(exc) from None


@router.post("/digest/{consumer}/draft")
async def digest_to_draft(client_id: str, consumer: str, body: DraftInput, authorization: Optional[str] = Header(default=None)):
    cid = await require_client_role(client_id, authorization, allowed_roles=WRITERS)
    uid = await require_user_id(authorization)
    try:
        return await intel_digest.to_draft(cid, consumer, origin=body.origin, item_id=str(body.item_id), index=body.index,
                                           user_id=uid, author="Equipe Mugô")
    except StudioError as exc:
        raise _http(exc, DRAFT_FAIL) from None
