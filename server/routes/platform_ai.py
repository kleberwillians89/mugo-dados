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
    import hashlib
    from services.platform_ai import reason
    from services.meta_muse import generation_request, response_text
    if await reason():
        raise HTTPException(409, "IA da plataforma desligada.")
    key = os.getenv("META_MODEL_API_KEY", "").strip()
    model = os.getenv("META_MUSE_MODEL", "").strip()
    result = {"configured": bool(key and model), "expected_model": model == "muse-spark-1.3"}
    result["key_fingerprint"] = hashlib.sha256(key.encode()).hexdigest()[:16] if key else ""
    result["proxy_configured"] = any(os.getenv(n) for n in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"))
    if not result["configured"]:
        return result
    try:
        async with httpx.AsyncClient(timeout=25, follow_redirects=False, trust_env=False) as client:
            headers = {"Authorization": f"Bearer {key}"}
            response = await client.get("https://api.meta.ai/v1/models", headers=headers)
            result["models_status"] = response.status_code
            catalog = response.json() if response.status_code == 200 else {}
            models = catalog.get("data", [])
            result["catalog_count"] = len(models) if isinstance(models, list) else -1
            if not isinstance(models, list):
                models = []
            result["available_models"] = [m["id"] for m in models if isinstance(m, dict) and isinstance(m.get("id"), str) and len(m["id"]) <= 100 and all(c.isalnum() or c in "-_." for c in m["id"])][:100]
            result["model_available"] = model in result["available_models"]
            if not result["model_available"]:
                result["generation_skipped"] = True
            else:
                url, payload = generation_request(model, "Responda apenas OK")
                response = await client.post(url, headers=headers, json=payload)
                result["generation_status"] = response.status_code
                if response.status_code != 200:
                    try:
                        error = response.json().get("error", {})
                        code = error.get("code") if isinstance(error, dict) else None
                        allowed = {"invalid_api_key", "model_not_found", "not_found", "permission_denied", "unsupported_country_region_territory", "invalid_request_error", "rate_limit_exceeded", "insufficient_quota", "access_denied", "invalid_model", "model_not_available"}
                        result["provider_error"] = code if isinstance(code, str) and code in allowed else "unrecognized_error"
                    except (ValueError, AttributeError):
                        result["provider_error"] = "non_json_error"
                if response.status_code == 200:
                    result["has_content"] = bool(response_text(response.json()))
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        result["diagnostic_failed"] = True
    # Read-only catalog probe: no second paid generation request.
    import asyncio
    import json
    import shutil
    curl = shutil.which("curl")
    result["curl_available"] = bool(curl)
    if curl:
        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                curl, "-q", "--silent", "--noproxy", "*",
                "--connect-timeout", "8", "--max-time", "25",
                "--proto", "=https", "--header", "@-",
                "--write-out", "\n%{http_code}",
                "https://api.meta.ai/v1/models",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL)
            raw, _ = await asyncio.wait_for(proc.communicate(
                f"Authorization: Bearer {key}\n".encode()), 28)
            result["curl_exit_code"] = proc.returncode
            body, _, status = raw.rpartition(b"\n")
            if status.isdigit():
                result["curl_models_status"] = int(status)
            if proc.returncode != 0:
                result["curl_failed"] = True
                result["curl_error_kind"] = {
                    5: "proxy_dns", 6: "dns", 7: "connect",
                    28: "timeout", 35: "tls_handshake",
                    60: "tls_certificate", 77: "ca_certificate",
                }.get(proc.returncode, "curl_transport")
            elif result.get("curl_models_status") == 200:
                data = json.loads(body)
                models = data.get("data", [])
                result["curl_catalog_count"] = len(models) if isinstance(models, list) else -1
            else:
                result["curl_error_kind"] = "http_status"
        except asyncio.TimeoutError:
            if proc is not None and proc.returncode is None:
                proc.kill()
                await proc.communicate()
            result["curl_failed"] = True
            result["curl_error_kind"] = "timeout"
        except (OSError, ValueError, TypeError, AttributeError):
            result["curl_failed"] = True
            result["curl_error_kind"] = "process_or_parse"
    return result
