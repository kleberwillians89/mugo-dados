"""Dormant organization administration API. Not an operational tenant resolver."""
from __future__ import annotations

import os
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from services.auth import get_user_from_bearer
from services.ig_supabase import sb_rpc

router = APIRouter(prefix="/api/organizations", tags=["organizations"])
# Deliberately no wildcard, global enable switch or fallback to X-Client-Id.
PILOT_ENV = "ORGANIZATION_ADMIN_PILOT_IDS"


class MemberChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_version: int = Field(ge=0, le=9007199254740991)
    role: Literal["organization_admin", "organization_manager", "organization_member"]
    status: Literal["active", "inactive"]


class ClientChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_version: int = Field(ge=0, le=9007199254740991)
    status: Literal["active", "inactive"]


async def pilot_actor(organization_id: UUID, authorization: str | None = Header(default=None)) -> str:
    allowed = {value.strip() for value in os.getenv(PILOT_ENV, "").split(",") if value.strip()}
    if str(organization_id) not in allowed:
        raise HTTPException(404, "Recurso indisponível.")
    # Fresh, verified identity; never require_user_id's development fallback.
    try:
        user = await get_user_from_bearer(authorization)
    except Exception:
        raise HTTPException(503, "Não foi possível validar o acesso.") from None
    if not user:
        raise HTTPException(401, "Autenticação obrigatória.")
    try:
        return str(UUID(user["id"]))
    except (KeyError, ValueError, TypeError):
        raise HTTPException(401, "Autenticação obrigatória.") from None


async def _call(function: str, args: dict) -> dict:
    try:
        result = await sb_rpc(function, args)
    except httpx.HTTPStatusError as exc:
        try:
            code = exc.response.json().get("code")
        except (ValueError, AttributeError):
            code = None
        if code == "42501":
            raise HTTPException(403, "Acesso não autorizado.") from None
        if code in ("40001", "55P03", "23505", "23503"):
            raise HTTPException(409, "Estado alterado ou vínculo indisponível. Atualize o Cadastro.") from None
        if code == "22023":
            raise HTTPException(422, "Alteração inválida.") from None
        raise HTTPException(503, "Operação organizacional indisponível.") from None
    except Exception:
        raise HTTPException(503, "Operação não confirmada. Consulte o Cadastro antes de repetir.") from None
    if not isinstance(result, dict):
        raise HTTPException(503, "Operação organizacional não confirmada.")
    return result


@router.get("/{organization_id}/overview")
async def overview(organization_id: UUID, actor: str = Depends(pilot_actor)):
    return await _call("read_organization_overview_scope", {
        "p_organization_id": str(organization_id), "p_actor_id": actor,
    })


@router.get("/{organization_id}/roster")
async def roster(organization_id: UUID, actor: str = Depends(pilot_actor)):
    return await _call("read_organization_roster", {
        "p_org": str(organization_id), "p_actor_id": actor,
    })


@router.patch("/{organization_id}/members/{user_id}")
async def change_member(organization_id: UUID, user_id: UUID, body: MemberChange,
                        actor: str = Depends(pilot_actor)):
    return await _call("change_organization_member", {
        "p_org": str(organization_id), "p_actor_id": actor, "p_target_id": str(user_id),
        "p_expected_version": body.expected_version, "p_role": body.role, "p_status": body.status,
    })


@router.patch("/{organization_id}/clients/{client_id}")
async def change_client(organization_id: UUID, client_id: str, body: ClientChange,
                        actor: str = Depends(pilot_actor)):
    return await _call("change_organization_client", {
        "p_org": str(organization_id), "p_actor_id": actor, "p_client_id": client_id,
        "p_expected_version": body.expected_version, "p_status": body.status,
    })
