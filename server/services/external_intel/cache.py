"""Cache em processo com TTL e chamada única por chave (single-flight).

Chave = necessidade + consulta pública normalizada + parâmetros. Como a consulta só tem termos
públicos, o mesmo resultado pode ser reaproveitado por outra empresa sem vazar nada dela. A
persistência entre processos/reinícios fica na tabela ``intel_query_cache`` (PR 2).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections import OrderedDict
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

from .dedupe import fold

MAX_ENTRIES = 256

_entries: "OrderedDict[str, Tuple[float, Any]]" = OrderedDict()
_inflight: Dict[str, "asyncio.Future[Any]"] = {}

DEFAULT_TTL = {  # segundos
    "news": 3 * 3600,
    "market": 24 * 3600,
    "trends": 12 * 3600,
    "competitors": 24 * 3600,
    "references": 3 * 24 * 3600,
    "page": 7 * 24 * 3600,
    "social": 24 * 3600,
}


def query_hash(need: str, query: str, params: Optional[Dict[str, Any]] = None) -> str:
    payload = json.dumps({"n": need, "q": fold(query), "p": params or {}}, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:48]


def get(key: str) -> Optional[Any]:
    hit = _entries.get(key)
    if not hit:
        return None
    if hit[0] <= time.monotonic():
        _entries.pop(key, None)
        return None
    _entries.move_to_end(key)
    return hit[1]


def put(key: str, value: Any, ttl: int) -> None:
    _entries[key] = (time.monotonic() + max(1, ttl), value)
    _entries.move_to_end(key)
    while len(_entries) > MAX_ENTRIES:
        _entries.popitem(last=False)


def clear() -> None:
    _entries.clear()


async def single_flight(key: str, loader: Callable[[], Awaitable[Any]]) -> Any:
    """Duas requisições iguais ao mesmo tempo viram uma chamada externa só."""
    running = _inflight.get(key)
    if running is not None:
        return await asyncio.shield(running)
    future: "asyncio.Future[Any]" = asyncio.get_running_loop().create_future()
    _inflight[key] = future
    try:
        value = await loader()
    except BaseException as exc:
        if not future.done():
            future.set_exception(exc)
            future.exception()  # marca como consumida para quem não esperava
        raise
    else:
        if not future.done():
            future.set_result(value)
        return value
    finally:
        _inflight.pop(key, None)
