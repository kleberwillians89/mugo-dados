"""Interruptor geral da IA do MUGOVERSO (Configurações > IA da plataforma)."""
from __future__ import annotations

from fastapi import APIRouter, Header
from pydantic import BaseModel, ConfigDict

from services import platform_ai
from services.platform_admin import require_platform_admin
from services.tenant import require_user_id

router = APIRouter(prefix="/api/platform/ai", tags=["platform-ai"])


class SwitchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


@router.get("")
async def get_switch(authorization: str | None = Header(default=None)):
    """Qualquer pessoa logada vê se a IA está ligada (as telas escondem/avisam os botões de IA)."""
    await require_user_id(authorization)
    current = await platform_ai.status()
    return {"enabled": current["enabled"], "updated_at": current.get("updated_at"),
            "message": None if current["enabled"] else platform_ai.DISABLED_MESSAGE}


@router.put("")
async def put_switch(body: SwitchInput, authorization: str | None = Header(default=None)):
    """Só o administrador da plataforma (e a equipe da agência) liga ou desliga a IA de todas as empresas."""
    user_id = await require_platform_admin(authorization)
    current = await platform_ai.set_enabled(body.enabled, user_id=user_id)
    return {"enabled": current["enabled"], "updated_at": current.get("updated_at"),
            "message": None if current["enabled"] else platform_ai.DISABLED_MESSAGE}
