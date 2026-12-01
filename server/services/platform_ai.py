"""Interruptor geral da IA do MUGOVERSO (todas as empresas).

Desligada: nenhuma chamada a provedores de IA sai (ai_runtime.resolve e o Claude do WhatsApp checam aqui) e as telas
seguem no modo manual. A leitura tem cache curto para não consultar o banco a cada chamada; trocar o interruptor
limpa o cache na hora. Se a configuração não puder ser lida (ex.: migration ainda não aplicada), a IA continua
como estava (ligada), para o interruptor nunca derrubar a plataforma por engano.
"""
from __future__ import annotations

import time
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Dict, Optional

TABLE = "platform_settings"
KEY = "ai"
CACHE_SECONDS = 20.0
DISABLED_MESSAGE = ("A IA do MUGOVERSO está desligada para todas as empresas. Siga no modo manual; "
                    "um administrador religa em Configurações > IA da plataforma.")

_cache: Optional[tuple[float, Dict[str, Any]]] = None

# Marca da requisição: quando ela esbarra na IA desligada, o middleware troca um eventual erro genérico da rota
# pela mensagem do interruptor (as rotas têm mapas de erro próprios e não conhecem AI_DISABLED).
REQUEST_HIT: ContextVar[Optional[Dict[str, bool]]] = ContextVar("platform_ai_request_hit", default=None)


def mark_hit() -> None:
    holder = REQUEST_HIT.get()
    if holder is not None:
        holder["hit"] = True


def disabled_error():
    """Erro de IA desligada, compatível com quem já trata falta de IA (AiRuntimeError) ou erro de estúdio (StudioError)."""
    from .ai_runtime import AiRuntimeError
    from .studio_calendar import StudioError

    class AiDisabledError(AiRuntimeError, StudioError):
        def __init__(self) -> None:
            RuntimeError.__init__(self, DISABLED_MESSAGE)
            self.code = "AI_DISABLED"
            self.message = DISABLED_MESSAGE
            self.status_code = 409

    mark_hit()
    return AiDisabledError()


async def status(*, fresh: bool = False) -> Dict[str, Any]:
    global _cache
    if not fresh and _cache and time.monotonic() - _cache[0] < CACHE_SECONDS:
        return _cache[1]
    from .ig_supabase import sb_select
    try:
        rows = await sb_select(TABLE, select="value,updated_at,updated_by", filters={"key": f"eq.{KEY}"}, limit=1)
    except Exception as exc:  # noqa: BLE001 — sem a tabela, mantém o comportamento anterior (IA ligada)
        print(f"[platform_ai] status_unavailable error_type={type(exc).__name__}")
        rows = []
    row = rows[0] if rows else {}
    value = row.get("value") if isinstance(row.get("value"), dict) else {}
    result = {"enabled": value.get("enabled", True) is not False, "updated_at": row.get("updated_at"),
              "updated_by": row.get("updated_by")}
    _cache = (time.monotonic(), result)
    return result


async def enabled() -> bool:
    return bool((await status())["enabled"])


async def set_enabled(value: bool, *, user_id: str) -> Dict[str, Any]:
    global _cache
    from .ig_supabase import sb_upsert
    now = datetime.now(timezone.utc).isoformat()
    await sb_upsert(TABLE, [{"key": KEY, "value": {"enabled": bool(value)}, "updated_at": now, "updated_by": user_id}],
                    on_conflict="key")
    _cache = None
    print(f"[platform_ai] switched enabled={bool(value)} user_id={user_id}")
    return await status(fresh=True)


def reset_cache() -> None:
    """Somente para testes."""
    global _cache
    _cache = None
