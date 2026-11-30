"""Governador das chamadas à Graph/Marketing API da Meta (Mídia On e leituras ao vivo).

Por que existe: a Meta limita chamadas por conta de anúncios, por usuário (token) e por app. Antes, cada tela e cada
card fazia a sua chamada, por usuário, sem cache; com vários usuários numa marca grande o limite estourava e a conta
ficava bloqueada por minutos. Aqui:

* **Freio**: lemos os cabeçalhos de uso que a Meta devolve em toda resposta (x-business-use-case-usage,
  x-ad-account-usage, x-app-usage). Perto do limite, ou bloqueado, paramos de chamar até liberar, em vez de insistir
  e renovar o bloqueio.
* **Cache compartilhado + chamada única**: a mesma leitura (GET) feita por vários usuários/cards ao mesmo tempo vira
  uma chamada só, reaproveitada por alguns segundos. Qualquer escrita limpa o cache para não mostrar dado velho.

Tudo em memória do processo (o backend roda num processo só). Sem token em chave de cache nem em log.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

GET_TTL = 90.0               # segundos que uma leitura idêntica é reaproveitada (escritas limpam antes)
NEAR_LIMIT_PCT = 90.0        # a partir daqui seguramos novas chamadas por um tempo curto
NEAR_LIMIT_PAUSE = 60.0      # segundos de pausa quando perto do limite
DEFAULT_BLOCK = 5 * 60.0     # bloqueio sem previsão da Meta
APP_KEY = "app"

_ACT_RE = re.compile(r"act_(\d+)")

_blocked_until: Dict[str, float] = {}
_cache: Dict[str, Tuple[float, Any]] = {}
_inflight: Dict[str, "asyncio.Future[Any]"] = {}


def _now() -> float:
    return time.monotonic()


def account_key(path: str) -> Optional[str]:
    """Conta de anúncios citada no caminho (act_123 → 'act_123'), se houver."""
    match = _ACT_RE.search(path or "")
    return f"act_{match.group(1)}" if match else None


def blocked_for(path: str) -> float:
    """Segundos restantes de pausa para esta chamada (conta ou app). 0 = pode chamar."""
    now = _now()
    keys = [APP_KEY]
    act = account_key(path)
    if act:
        keys.append(act)
    left = max((_blocked_until.get(k, 0.0) - now for k in keys), default=0.0)
    return max(0.0, left)


def block(key: str, seconds: float) -> None:
    until = _now() + max(1.0, seconds)
    if until > _blocked_until.get(key, 0.0):
        _blocked_until[key] = until


def _pct(entry: Dict[str, Any]) -> float:
    return max(float(entry.get(k) or 0) for k in ("call_count", "total_cputime", "total_time", "acc_id_util_pct")) \
        if entry else 0.0


def _parse(value: Optional[str]) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return None


def observe(path: str, headers: Any) -> None:
    """Lê os cabeçalhos de uso da resposta e aplica o freio quando necessário."""
    get = getattr(headers, "get", None)
    if not callable(get):
        return
    act = account_key(path)
    buc = _parse(get("x-business-use-case-usage"))
    if isinstance(buc, dict):
        for account_id, entries in buc.items():
            key = f"act_{account_id}" if str(account_id).isdigit() else (act or APP_KEY)
            for entry in entries if isinstance(entries, list) else []:
                if not isinstance(entry, dict):
                    continue
                minutes = float(entry.get("estimated_time_to_regain_access") or 0)
                if minutes > 0:
                    block(key, minutes * 60)
                elif _pct(entry) >= NEAR_LIMIT_PCT:
                    block(key, NEAR_LIMIT_PAUSE)
    acct = _parse(get("x-ad-account-usage"))
    if isinstance(acct, dict) and act:
        reset = float(acct.get("reset_time_duration") or 0)
        if float(acct.get("acc_id_util_pct") or 0) >= NEAR_LIMIT_PCT:
            block(act, reset if reset > 0 else NEAR_LIMIT_PAUSE)
    app = _parse(get("x-app-usage"))
    if isinstance(app, dict) and _pct(app) >= NEAR_LIMIT_PCT:
        block(APP_KEY, NEAR_LIMIT_PAUSE)


def rate_limited(path: str, err: Dict[str, Any]) -> None:
    """A Meta recusou por limite: pausa a conta (ou o app, no limite de app) pelo tempo informado ou padrão."""
    code = str((err or {}).get("code") or "")
    key = APP_KEY if code == "4" else (account_key(path) or APP_KEY)
    block(key, DEFAULT_BLOCK)


def cache_key(method: str, path: str, token: str, params: Optional[Dict[str, Any]]) -> str:
    clean = sorted((str(k), json.dumps(v, sort_keys=True, default=str)) for k, v in (params or {}).items() if k != "access_token")
    token_hash = hashlib.sha256((token or "").encode()).hexdigest()[:16]  # separa tokens sem guardar o token
    return f"{method}|{path}|{token_hash}|{json.dumps(clean)}"


def invalidate() -> None:
    """Uma escrita na Meta pode mudar o que as leituras mostram: descarta o cache de leituras."""
    _cache.clear()


async def shared_get(key: str, fetch: Callable[[], Awaitable[Any]]) -> Any:
    """Leitura reaproveitada: cache curto e uma única chamada em andamento por chave."""
    hit = _cache.get(key)
    if hit and _now() - hit[0] < GET_TTL:
        return hit[1]
    running = _inflight.get(key)
    if running is not None:
        return await asyncio.shield(running)
    loop = asyncio.get_running_loop()
    future: "asyncio.Future[Any]" = loop.create_future()
    _inflight[key] = future
    try:
        value = await fetch()
    except BaseException as exc:
        if not future.done():
            future.set_exception(exc)
            future.exception()  # marca como lida: sem aviso de exceção não recuperada se ninguém aguardava
        raise
    else:
        _cache[key] = (_now(), value)
        if not future.done():
            future.set_result(value)
        return value
    finally:
        _inflight.pop(key, None)


def reset() -> None:
    """Somente para testes."""
    _blocked_until.clear()
    _cache.clear()
    _inflight.clear()
