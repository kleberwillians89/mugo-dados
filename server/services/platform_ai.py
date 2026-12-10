"""Interruptores da IA do MUGOVERSO: geral (todas as empresas) e por empresa.

Desligada (no geral ou para a empresa): nenhuma chamada a provedores de IA sai para aquela empresa
(ai_runtime.resolve e o Claude do WhatsApp checam aqui) e as telas seguem no modo manual. O geral é a chave
mestra: desligado, vale para todas, independentemente do botão de cada empresa.

Tudo fica numa linha só de `platform_settings` (key "ai"): {"enabled": bool, "disabled_clients": [ids]}.
A leitura tem cache curto; trocar um interruptor limpa o cache na hora. Se a configuração não puder ser lida
(ex.: migration ainda não aplicada), a IA continua ligada, para o interruptor nunca derrubar a plataforma.
"""
from __future__ import annotations

import time
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

TABLE = "platform_settings"
KEY = "ai"
CACHE_SECONDS = 20.0
DISABLED_MESSAGE = ("A IA do MUGOVERSO está desligada para todas as empresas. Siga no modo manual; "
                    "um administrador religa em Configurações > Consumo de IA.")
CLIENT_DISABLED_MESSAGE = ("A IA está desligada para esta empresa. Siga no modo manual; "
                           "um administrador religa em Configurações > Consumo de IA.")

_cache: Optional[tuple[float, Dict[str, Any]]] = None

# Marca da requisição: quando ela esbarra na IA desligada, o middleware troca um eventual erro genérico da rota
# pela mensagem do interruptor (as rotas têm mapas de erro próprios e não conhecem AI_DISABLED).
REQUEST_HIT: ContextVar[Optional[Dict[str, Any]]] = ContextVar("platform_ai_request_hit", default=None)


def mark_hit(message: str = DISABLED_MESSAGE) -> None:
    holder = REQUEST_HIT.get()
    if holder is not None:
        holder["hit"] = True
        holder["message"] = message


def disabled_error(message: str = DISABLED_MESSAGE):
    """Erro de IA desligada, compatível com quem já trata falta de IA (AiRuntimeError) ou erro de estúdio (StudioError)."""
    from .ai_runtime import AiRuntimeError
    from .studio_calendar import StudioError

    class AiDisabledError(AiRuntimeError, StudioError):
        def __init__(self) -> None:
            RuntimeError.__init__(self, message)
            self.code = "AI_DISABLED"
            self.message = message
            self.status_code = 409

    mark_hit(message)
    return AiDisabledError()


MANUAL_MESSAGE = ("A IA não ajudou nesta (desligada, sem crédito ou fora do ar). "
                  "Criamos no modo manual: preencha à mão.")


def is_ai_failure(exc: BaseException) -> bool:
    """A falha veio da IA (desligada, sem crédito, limite, fora do ar, resposta ruim)? Então a ação segue no manual.

    Toda falha de IA vira StudioError com código AI_* (studio_llm) ou AiRuntimeError (ai_runtime); timeouts e erros
    de rede do provedor também contam. Erro de negócio (ex.: pauta já exportada) não é falha de IA e continua subindo."""
    from .ai_runtime import AiRuntimeError
    if isinstance(exc, AiRuntimeError):
        return True
    code = str(getattr(exc, "code", "") or "")
    if code.startswith("AI_"):
        return True
    try:
        import httpx
        if isinstance(exc, httpx.HTTPError):
            return True
    except ImportError:  # pragma: no cover
        pass
    return isinstance(exc, TimeoutError)


def manual_reason(exc: BaseException) -> str:
    """Aviso para a tela: o do interruptor quando a IA está desligada; senão, o genérico do modo manual."""
    code = str(getattr(exc, "code", ""))
    if code == "AI_DISABLED":
        text = str(getattr(exc, "message", "") or exc or "")
        return text if text and text != code else DISABLED_MESSAGE
    return MANUAL_MESSAGE


def release_hit() -> None:
    """A ação seguiu no modo manual: a requisição não deve virar erro 409 no middleware do interruptor."""
    holder = REQUEST_HIT.get()
    if holder is not None:
        holder["hit"] = False


def _clean_ids(values: Any) -> List[str]:
    out: List[str] = []
    for value in values if isinstance(values, list) else []:
        text = str(value or "").strip()
        if text and text not in out:
            out.append(text)
    return out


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
    result = {"enabled": value.get("enabled", True) is not False, "disabled_clients": _clean_ids(value.get("disabled_clients")),
              "updated_at": row.get("updated_at"), "updated_by": row.get("updated_by")}
    _cache = (time.monotonic(), result)
    return result


async def enabled(client_id: Optional[str] = None) -> bool:
    """IA liberada no geral e, quando informada, para a empresa."""
    return (await reason(client_id)) is None


async def reason(client_id: Optional[str] = None) -> Optional[str]:
    """Mensagem de por que a IA está desligada (geral ou da empresa); None quando está ligada."""
    from .rede_shopping_demo import is_demo
    if is_demo(str(client_id or "").strip()):
        return "IA desativada para a demonstração Rede Shopping. Use os dados fictícios e o modo manual."
    current = await status()
    if not current["enabled"]:
        return DISABLED_MESSAGE
    cid = str(client_id or "").strip()
    if cid and cid in current["disabled_clients"]:
        return CLIENT_DISABLED_MESSAGE
    return None


async def _save(value: Dict[str, Any], user_id: str) -> Dict[str, Any]:
    global _cache
    from .ig_supabase import sb_upsert
    now = datetime.now(timezone.utc).isoformat()
    await sb_upsert(TABLE, [{"key": KEY, "value": value, "updated_at": now, "updated_by": user_id}], on_conflict="key")
    _cache = None
    return await status(fresh=True)


async def set_enabled(value: bool, *, user_id: str) -> Dict[str, Any]:
    current = await status(fresh=True)
    print(f"[platform_ai] switched enabled={bool(value)} user_id={user_id}")
    return await _save({"enabled": bool(value), "disabled_clients": current["disabled_clients"]}, user_id)


async def set_client_enabled(client_id: str, value: bool, *, user_id: str) -> Dict[str, Any]:
    cid = str(client_id or "").strip()
    from .rede_shopping_demo import is_demo
    current = await status(fresh=True)
    if is_demo(cid):
        return current
    disabled = [c for c in current["disabled_clients"] if c != cid]
    if not value:
        disabled.append(cid)
    print(f"[platform_ai] client_switched client_id={cid} enabled={bool(value)} user_id={user_id}")
    return await _save({"enabled": current["enabled"], "disabled_clients": disabled}, user_id)


async def clients_view() -> List[Dict[str, Any]]:
    """Empresas da plataforma com o estado da IA de cada uma (para a tela de Consumo de IA)."""
    from .ig_supabase import sb_select
    from .rede_shopping_demo import is_demo
    current = await status()
    rows = await sb_select("clients", select="id,name,trade_name,status", order="name.asc")
    out = []
    for row in rows:
        cid = str(row.get("id") or "")
        if not cid:
            continue
        out.append({"client_id": cid, "name": row.get("trade_name") or row.get("name") or cid,
                    "status": row.get("status"), "enabled": not is_demo(cid) and cid not in current["disabled_clients"]})
    return out


def reset_cache() -> None:
    """Somente para testes."""
    global _cache
    _cache = None
