"""Administração da inteligência externa (somente super admin da plataforma).

PR 1: diagnóstico dos fornecedores — qual variável está configurada, se a chave responde e o saldo
informado pelo fornecedor. Nunca devolve chave nem trecho dela.
"""
from __future__ import annotations

from fastapi import APIRouter, Header

from services.external_intel import config as intel_config
from services.external_intel import engine
from services.platform_admin import require_platform_admin

router = APIRouter(prefix="/api/platform/intel", tags=["platform-admin"])


@router.get("/providers")
async def intel_providers(authorization: str | None = Header(default=None), live: bool = False):
    await require_platform_admin(authorization, allow_agency_admin=False)
    payload = {"engine_enabled": intel_config.engine_enabled(), "budget_backend": intel_config.budget_backend()}
    if live:
        # Consulta de saldo/conta: não consome busca nos fornecedores que expõem esse endpoint.
        return {**payload, "providers": await engine.check_accounts()}
    return {**payload, "providers": intel_config.describe()}
