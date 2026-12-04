"""Interruptores da IA do MUGOVERSO: geral e por empresa (Configurações > Consumo de IA)."""
from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict

from services import platform_ai
from services.platform_admin import require_platform_admin
from services.tenant import require_user_id

router = APIRouter(prefix="/api/platform/ai", tags=["platform-ai"])


class SwitchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


def _public(current: dict) -> dict:
    return {"enabled": current["enabled"], "updated_at": current.get("updated_at"),
            "message": None if current["enabled"] else platform_ai.DISABLED_MESSAGE}


@router.get("")
async def get_switch(authorization: str | None = Header(default=None)):
    """Qualquer pessoa logada vê se a IA geral está ligada."""
    await require_user_id(authorization)
    return _public(await platform_ai.status())


@router.put("")
async def put_switch(body: SwitchInput, authorization: str | None = Header(default=None)):
    """Chave mestra: desligada, a IA para em todas as empresas. Só admin da plataforma e equipe da agência."""
    user_id = await require_platform_admin(authorization)
    return _public(await platform_ai.set_enabled(body.enabled, user_id=user_id))


@router.get("/clients")
async def list_client_switches(authorization: str | None = Header(default=None)):
    """Estado da IA de cada empresa."""
    await require_platform_admin(authorization)
    current = await platform_ai.status()
    return {**_public(current), "clients": await platform_ai.clients_view()}


@router.put("/clients/{client_id}")
async def put_client_switch(client_id: str, body: SwitchInput, authorization: str | None = Header(default=None)):
    """Liga/desliga a IA de uma empresa (o geral continua valendo por cima)."""
    user_id = await require_platform_admin(authorization)
    cid = str(client_id or "").strip()
    known = {c["client_id"] for c in await platform_ai.clients_view()}
    if cid not in known:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    current = await platform_ai.set_client_enabled(cid, body.enabled, user_id=user_id)
    return {**_public(current), "client_id": cid, "client_enabled": cid not in current["disabled_clients"]}


@router.post("/muse/diagnostic")
async def muse_diagnostic(authorization: str | None = Header(default=None)):
    """Admin-only diagnostic; never return provider bodies or credentials."""
    await require_platform_admin(authorization)
    import os
    import httpx
    from services.platform_ai import reason
    if await reason():
        raise HTTPException(409, "IA da plataforma desligada.")
    key = os.getenv("META_MODEL_API_KEY", "").strip()
    model = os.getenv("META_MUSE_MODEL", "").strip()
    result = {"configured": bool(key and model), "expected_model": model == "muse-spark-1.3"}
    if not result["configured"]:
        return result
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
            headers = {"Authorization": f"Bearer {key}"}
            response = await client.get("https://api.meta.ai/v1/models", headers=headers)
            result["models_status"] = response.status_code
            if response.status_code != 200:
                return result
            models = response.json().get("data", [])
            result["available_models"] = [m["id"] for m in models if isinstance(m, dict) and isinstance(m.get("id"), str) and len(m["id"]) <= 100 and all(c.isalnum() or c in "-_." for c in m["id"])][:100]
            result["model_available"] = model in result["available_models"]
            if not result["model_available"]:
                return result
            response = await client.post("https://api.meta.ai/v1/chat/completions", headers=headers, json={"model": model, "messages": [{"role": "user", "content": "Responda apenas OK"}], "max_tokens": 4096})
            result["generation_status"] = response.status_code
            if response.status_code == 200:
                result["has_content"] = bool(response.json()["choices"][0]["message"].get("content"))
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        result["diagnostic_failed"] = True
    return result
