"""Resolucao unica de credencial/modelo de IA por empresa.

Sem linha persistida, clientes existentes continuam em ``platform_managed``.
Em ``byok`` a chave global nunca e consultada.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict

import httpx

from .crypto import decrypt_secret, encrypt_secret
from .ig_supabase import sb_get_one_by, sb_insert, sb_update

TABLE = "client_ai_settings"
DEFAULT_MODEL = "gpt-4.1-mini"
ALLOWED_MODELS: Dict[str, Dict[str, int]] = {
    "gpt-4.1-mini": {"max_output_tokens": 32768},
    "gpt-4.1": {"max_output_tokens": 32768},
    "gpt-4o-mini": {"max_output_tokens": 16384},
    "gpt-4o": {"max_output_tokens": 16384},
    "gpt-5": {"max_output_tokens": 32768},
    "gpt-5-mini": {"max_output_tokens": 32768},
    "claude-sonnet-5-5": {"max_output_tokens": 32768},
    "claude-haiku-5-5": {"max_output_tokens": 32768},
    "gemini-3.6-flash": {"max_output_tokens": 32768},
    "gemini-3.5-flash-lite": {"max_output_tokens": 32768},
}
OPERATION_LIMITS = {
    "default": 8192,
    "chat": 4096,
    "mugo_ia": 14000,
    "summary": 4096,
    "strategic_report": 8192,  # Explicit editorial report, not other summaries.
    "calendar": 8192,
    "matrix": 16384,
}


class AiRuntimeError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 409):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class AiRuntime:
    client_id: str
    mode: str
    provider: str
    model: str
    api_key: str = field(repr=False)


def model_provider(model: str) -> str:
    return "anthropic" if model.startswith("claude-") else "google" if model.startswith("gemini-") else "openai"


def model_catalog() -> list[Dict[str, Any]]:
    return [{"provider": model_provider(model), "model": model, **limits} for model, limits in ALLOWED_MODELS.items()]


def validate_model(model: str, provider: str | None = None) -> str:
    selected = str(model or "").strip()
    if selected not in ALLOWED_MODELS or (provider is not None and model_provider(selected) != provider):
        raise AiRuntimeError("AI_MODEL_UNAVAILABLE", "O modelo selecionado nao esta liberado.", 422)
    return selected


def bounded_output_tokens(operation: str, requested: int | None, model: str) -> int:
    operation_limit = OPERATION_LIMITS.get(operation, OPERATION_LIMITS["default"])
    provider_limit = ALLOWED_MODELS[validate_model(model)]["max_output_tokens"]
    if requested is None:
        return min(operation_limit, provider_limit)
    if int(requested) <= 0:
        raise AiRuntimeError("AI_TOKEN_LIMIT_INVALID", "O limite de saida e invalido.", 422)
    return min(int(requested), operation_limit, provider_limit)


async def _row(client_id: str) -> Dict[str, Any] | None:
    # Testes/unitarios e ferramentas locais sem Supabase preservam o modo legado.
    # Em producao SUPABASE_URL e obrigatoria e a consulta continua fail-closed.
    if not (os.getenv("SUPABASE_URL") or "").strip():
        if (os.getenv("APP_ENV") or "").strip().lower() in {"prod", "production"}:
            raise AiRuntimeError("AI_SETTINGS_UNAVAILABLE", "Nao foi possivel verificar a configuracao de IA da empresa.", 503)
        return None
    return await sb_get_one_by(TABLE, filters={"client_id": f"eq.{client_id}"})


async def public_settings(client_id: str) -> Dict[str, Any]:
    row = await _row(client_id)
    if not row:
        return {
            "client_id": client_id, "mode": "platform_managed", "provider": "openai",
            "model": (os.getenv("OPENAI_MODEL") or DEFAULT_MODEL).strip(),
            "credential_status": "platform", "has_credential": False,
            "credential_updated_at": None, "validated_at": None,
        }
    return {
        "client_id": client_id,
        "mode": row.get("mode") or "platform_managed",
        "provider": row.get("provider") or "openai",
        "model": row.get("model") or DEFAULT_MODEL,
        "credential_status": row.get("credential_status") or "missing",
        "has_credential": bool(row.get("encrypted_api_key")),
        "credential_updated_at": row.get("credential_updated_at"),
        "validated_at": row.get("validated_at"),
    }


async def resolve(client_id: str | None, requested_model: str | None = None) -> AiRuntime:
    cid = str(client_id or "").strip()
    if not cid:
        try:
            from .tenant import _REQUEST_CLIENT
            cid = str(_REQUEST_CLIENT.get() or "").strip()
        except Exception:  # noqa: BLE001 -- a ausencia do contexto e tratada abaixo
            cid = ""
    if not cid:
        environment = (os.getenv("APP_ENV") or "").strip().lower()
        if environment in {"production", "prod"}:
            raise AiRuntimeError("AI_TENANT_REQUIRED", "Empresa nao identificada.", 400)
        cid = "local-test"
    from .platform_ai import disabled_error, reason as platform_ai_reason
    off = await platform_ai_reason(cid)
    if off:
        raise disabled_error(off)
    row = await _row(cid)
    mode = str((row or {}).get("mode") or "platform_managed")
    configured_model = str((row or {}).get("model") or os.getenv("OPENAI_MODEL") or DEFAULT_MODEL)
    provider = str((row or {}).get("provider") or "openai")
    if provider not in {"openai", "anthropic", "google"} or (mode == "platform_managed" and provider != "openai"):
        raise AiRuntimeError("AI_PROVIDER_INVALID", "Configuracao de provedor invalida.", 503)
    model = validate_model(configured_model if mode == "byok" else (requested_model or configured_model), provider)
    if mode == "byok":
        encrypted = str((row or {}).get("encrypted_api_key") or "")
        if not encrypted:
            raise AiRuntimeError("AI_BYOK_CREDENTIAL_MISSING", "Cadastre uma chave do provedor para esta empresa.")
        try:
            key = decrypt_secret(encrypted)
        except RuntimeError as exc:
            raise AiRuntimeError("AI_BYOK_CREDENTIAL_INVALID", "A credencial desta empresa nao pode ser utilizada.", 503) from exc
        if not key:
            raise AiRuntimeError("AI_BYOK_CREDENTIAL_MISSING", "Cadastre uma chave do provedor para esta empresa.")
        return AiRuntime(cid, mode, provider, model, key)
    if mode != "platform_managed":
        raise AiRuntimeError("AI_MODE_INVALID", "A configuracao de IA desta empresa e invalida.", 503)
    key = (os.getenv("OPENAI_API_KEY") or "").strip()
    if not key:
        raise AiRuntimeError("AI_PROVIDER_NOT_CONFIGURED", "A IA da plataforma nao esta configurada.", 503)
    return AiRuntime(cid, mode, provider, model, key)


async def validate_openai_key(api_key: str, model: str, *, timeout: float = 15) -> None:
    selected = validate_model(model)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(
                f"https://api.openai.com/v1/models/{selected}",
                headers={"Authorization": f"Bearer {api_key}"},
            )
    except httpx.TimeoutException as exc:
        raise AiRuntimeError("AI_PROVIDER_TIMEOUT", "A OpenAI demorou para validar a chave.", 504) from exc
    except httpx.HTTPError as exc:
        raise AiRuntimeError("AI_PROVIDER_ERROR", "Nao foi possivel validar a chave agora.", 502) from exc
    if response.status_code == 401:
        raise AiRuntimeError("AI_PROVIDER_AUTH", "A chave OpenAI e invalida.", 422)
    if response.status_code == 403:
        raise AiRuntimeError("AI_PROVIDER_PERMISSION", "A chave nao possui acesso ao modelo selecionado.", 422)
    if response.status_code == 404:
        raise AiRuntimeError("AI_MODEL_UNAVAILABLE", "O modelo selecionado nao esta disponivel para esta chave.", 422)
    if response.status_code == 429:
        raise AiRuntimeError("AI_PROVIDER_RATE", "A OpenAI limitou as consultas. Aguarde e tente novamente.", 429)
    if response.status_code >= 400:
        raise AiRuntimeError("AI_PROVIDER_ERROR", "A OpenAI recusou a validacao da chave.", 502)


async def validate_credential(provider: str, api_key: str, model: str, *, timeout: float = 15) -> None:
    validate_model(model, provider)
    if provider == "openai":
        return await validate_openai_key(api_key, model, timeout=timeout)
    url = (f"https://api.anthropic.com/v1/models/{model}" if provider == "anthropic"
           else f"https://generativelanguage.googleapis.com/v1beta/models/{model}")
    headers = ({"x-api-key": api_key, "anthropic-version": "2023-06-01"} if provider == "anthropic"
               else {"x-goog-api-key": api_key})
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url, headers=headers)
    except httpx.TimeoutException:
        raise AiRuntimeError("AI_PROVIDER_TIMEOUT", "O provedor demorou para validar a chave.", 504) from None
    except httpx.HTTPError:
        raise AiRuntimeError("AI_PROVIDER_ERROR", "Nao foi possivel validar a chave.", 502) from None
    if response.status_code >= 400:
        code = {400: "AI_PROVIDER_AUTH", 401: "AI_PROVIDER_AUTH", 403: "AI_PROVIDER_PERMISSION",
                404: "AI_MODEL_UNAVAILABLE", 429: "AI_PROVIDER_RATE"}.get(response.status_code, "AI_PROVIDER_ERROR")
        raise AiRuntimeError(code, "Nao foi possivel validar a chave e o acesso ao modelo selecionado.",
                             429 if response.status_code == 429 else 422 if response.status_code < 500 else 502)


async def save_settings(*, client_id: str, user_id: str, mode: str, model: str, api_key: str | None, provider: str = "openai") -> Dict[str, Any]:
    selected_mode = str(mode or "").strip()
    if selected_mode not in {"platform_managed", "byok"}:
        raise AiRuntimeError("AI_MODE_INVALID", "Selecione um modo de IA valido.", 422)
    if provider not in {"openai", "anthropic", "google"} or (selected_mode == "platform_managed" and provider != "openai"):
        raise AiRuntimeError("AI_PROVIDER_INVALID", "O modo gerenciado utiliza OpenAI; escolha BYOK para outro provedor.", 422)
    selected_model = validate_model(model, provider)
    current = await _row(client_id)
    now = datetime.now(timezone.utc).isoformat()
    encrypted = (current or {}).get("encrypted_api_key")
    status = (current or {}).get("credential_status") or "missing"
    validated_at = (current or {}).get("validated_at")
    credential_updated_at = (current or {}).get("credential_updated_at")
    raw = str(api_key or "").strip()
    if provider != str((current or {}).get("provider") or "openai"):
        encrypted, status, validated_at, credential_updated_at = None, "missing", None, None
    if raw:
        await validate_credential(provider, raw, selected_model)
        encrypted = encrypt_secret(raw)
        status, validated_at, credential_updated_at = "valid", now, now
    elif selected_mode == "byok" and not encrypted:
        raise AiRuntimeError("AI_BYOK_CREDENTIAL_MISSING", "Cadastre e valide uma chave deste provedor.", 422)
    elif selected_mode == "byok" and encrypted and selected_model != str((current or {}).get("model") or ""):
        try:
            existing_key = decrypt_secret(str(encrypted))
        except RuntimeError as exc:
            raise AiRuntimeError("AI_BYOK_CREDENTIAL_INVALID", "A credencial desta empresa precisa ser cadastrada novamente.", 503) from exc
        await validate_credential(provider, existing_key, selected_model)
        status, validated_at = "valid", now
    payload = {
        "mode": selected_mode, "provider": provider, "model": selected_model,
        "encrypted_api_key": encrypted, "credential_status": status,
        "credential_updated_at": credential_updated_at, "validated_at": validated_at,
        "updated_by": user_id, "updated_at": now,
    }
    if current:
        await sb_update(TABLE, filters={"client_id": f"eq.{client_id}"}, patch=payload, returning="minimal")
    else:
        await sb_insert(TABLE, {"client_id": client_id, **payload}, returning="minimal")
    return await public_settings(client_id)


async def revoke_credential(*, client_id: str, user_id: str) -> Dict[str, Any]:
    current = await _row(client_id)
    if not current:
        return await public_settings(client_id)
    now = datetime.now(timezone.utc).isoformat()
    await sb_update(TABLE, filters={"client_id": f"eq.{client_id}"}, patch={
        # Preserva a escolha BYOK: revogar nunca autoriza usar a chave global.
        # O schema legado exige NOT NULL em BYOK; vazio não contém credencial.
        "mode": current.get("mode") or "platform_managed",
        "encrypted_api_key": "" if current.get("mode") == "byok" else None, "credential_status": "missing",
        "credential_updated_at": now, "validated_at": None, "updated_by": user_id, "updated_at": now,
    }, returning="minimal")
    return await public_settings(client_id)
