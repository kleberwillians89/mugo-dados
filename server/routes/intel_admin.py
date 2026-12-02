"""Administração da inteligência externa (somente super admin da plataforma).

Diagnóstico dos fornecedores, consumo global e por empresa, histórico, erros, frequência, ligar/desligar por
empresa e limites por plano. Nunca devolve chave nem trecho dela.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from services.external_intel import admin
from services.external_intel import config as intel_config
from services.external_intel import engine
from services.platform_admin import require_platform_admin

router = APIRouter(prefix="/api/platform/intel", tags=["platform-admin"])


class ProviderPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: Optional[bool] = None
    monthly_limit_units: Optional[int] = Field(default=None, ge=0, le=100_000_000)
    safety_reserve_pct: Optional[int] = Field(default=None, ge=20, le=100)
    cycle_anchor_day: Optional[int] = Field(default=None, ge=1, le=28)
    min_interval_ms: Optional[int] = Field(default=None, ge=0, le=600_000)
    allowed_client_ids: Optional[List[str]] = Field(default=None, max_length=200)
    clear_allowed_client_ids: Optional[bool] = None
    clear_monthly_limit: Optional[bool] = None
    allow_persist: Optional[bool] = None
    allow_cross_tenant: Optional[bool] = None


class TenantPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: Optional[bool] = None
    plan: Optional[str] = Field(default=None, max_length=40)
    limits: Optional[Dict[str, Optional[int]]] = None
    monthly_unit_cap: Optional[int] = Field(default=None, ge=0, le=100_000_000)
    clear_monthly_unit_cap: Optional[bool] = None


class PlanInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limits: Dict[str, int]


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc) or "Dados inválidos.")


@router.get("/providers")
async def intel_providers(authorization: str | None = Header(default=None), live: bool = False):
    await require_platform_admin(authorization, allow_agency_admin=False)
    payload = {"engine_enabled": intel_config.engine_enabled(), "budget_backend": intel_config.budget_backend()}
    if live:
        # Consulta de saldo/conta: não consome busca nos fornecedores que expõem esse endpoint.
        return {**payload, "providers": await engine.check_accounts()}
    return {**payload, "providers": intel_config.describe()}


@router.get("/overview")
async def intel_overview(authorization: str | None = Header(default=None)):
    await require_platform_admin(authorization, allow_agency_admin=False)
    return await admin.overview()


@router.patch("/providers/{provider}")
async def intel_update_provider(provider: str, body: ProviderPatch, authorization: str | None = Header(default=None)):
    uid = await require_platform_admin(authorization, allow_agency_admin=False)
    patch: Dict[str, Any] = {k: v for k, v in body.model_dump(exclude_none=True).items()
                             if k not in ("clear_allowed_client_ids", "clear_monthly_limit")}
    if body.clear_allowed_client_ids:
        patch["allowed_client_ids"] = None
    if body.clear_monthly_limit:
        patch["monthly_limit_units"] = None
    try:
        return await admin.update_provider(provider, patch, user_id=uid)
    except admin.AdminInputError as exc:
        raise _bad(exc) from None


@router.put("/tenants/{client_id}")
async def intel_update_tenant(client_id: str, body: TenantPatch, authorization: str | None = Header(default=None)):
    uid = await require_platform_admin(authorization, allow_agency_admin=False)
    patch: Dict[str, Any] = {k: v for k, v in body.model_dump(exclude_none=True).items() if k != "clear_monthly_unit_cap"}
    if body.clear_monthly_unit_cap:
        patch["monthly_unit_cap"] = None
    try:
        return await admin.update_tenant(client_id, patch, user_id=uid)
    except admin.AdminInputError as exc:
        raise _bad(exc) from None


@router.put("/plans/{plan}")
async def intel_update_plan(plan: str, body: PlanInput, authorization: str | None = Header(default=None)):
    await require_platform_admin(authorization, allow_agency_admin=False)
    try:
        return await admin.update_plan(plan, body.limits)
    except admin.AdminInputError as exc:
        raise _bad(exc) from None


@router.post("/sync")
async def intel_sync(authorization: str | None = Header(default=None)):
    """Lê saldo/franquia de cada fornecedor agora (sem gastar busca)."""
    await require_platform_admin(authorization, allow_agency_admin=False)
    from services.external_intel.store import sync_quotas
    return await sync_quotas()
