"""Roteamento, fallback, timeout, cache, deduplicação e reserva de crédito.

Fluxo de ``search``:
  1. motor desligado → ``disabled`` (quem chama segue como antes);
  2. consulta validada (só termos públicos; URL HTTPS pública para leitura de página);
  3. cache (mesma consulta pública → mesmo resultado, para qualquer empresa) e chamada única por chave;
  4. fornecedores na ordem da necessidade, UM POR VEZ: pula quem está sem chave, com circuito aberto
     ou sem crédito reservado; o próximo só é chamado se o anterior falhar;
  5. resultado deduplicado, com fonte e data reais; nada é completado por inferência.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional

import httpx

from . import budget, cache, config, providers
from .dedupe import merge
from .models import NEED_NEWS, NEED_PAGE, NEEDS, IntelQuery
from .providers.base import AUTH, QUOTA, RATE, ProviderError
from .safety import UnsafeQuery, public_query, safe_https_url

STATUS_OK = "ok"
STATUS_NO_RESULTS = "no_results"
STATUS_DISABLED = "disabled"
STATUS_INVALID = "invalid_query"
STATUS_BLOCKED = "blocked"          # sem crédito disponível/limite desconhecido em todos os fornecedores
STATUS_UNAVAILABLE = "unavailable"  # todos falharam ou nenhum fornecedor ativo para a necessidade

ROUTES: Dict[str, List[str]] = {
    # Notícias: Google Notícias via SerpAPI traz veículo, autor e data; Tavily/Brave como reserva.
    "news": ["serpapi", "tavily", "brave"],
    "market": ["brave", "tavily", "serpapi"],
    "trends": ["brave", "serpapi", "tavily"],
    "competitors": ["brave", "serpapi", "tavily"],
    "references": ["brave", "tavily", "serpapi"],
    "page": ["firecrawl", "tavily"],
    "social": ["apify"],
}

COOLDOWN_SECONDS = {AUTH: 1800, QUOTA: 6 * 3600, RATE: 60}
DEFAULT_COOLDOWN = 120
EMPTY_TTL = 3600
_circuit: Dict[str, float] = {}
Listener = Callable[[Dict[str, Any]], Awaitable[None]]
_listeners: List[Listener] = []


def route(need: str) -> List[str]:
    raw = config._env(f"EXTERNAL_INTEL_ROUTE_{need.upper()}")
    if raw:
        return [p.strip().lower() for p in raw.split(",") if p.strip().lower() in config.PROVIDERS]
    return list(ROUTES.get(need, []))


def preferred_route(query: IntelQuery) -> List[str]:
    """Ordem da consulta: a pedida pelo chamador (``extra["route"]``) ou a padrão da necessidade.

    Serve para poupar fornecedor de franquia pequena (ex.: SerpAPI só para marca/concorrentes no Clipping)."""
    wanted = (query.extra or {}).get("route")
    if isinstance(wanted, (list, tuple)):
        names = [str(n).lower() for n in wanted if str(n).lower() in config.PROVIDERS]
        if names:
            return list(dict.fromkeys(names))
    return route(query.need)


def circuit_open(provider: str) -> bool:
    until = _circuit.get(provider)
    if until and until > time.monotonic():
        return True
    _circuit.pop(provider, None)
    return False


def trip(provider: str, code: str) -> None:
    _circuit[provider] = time.monotonic() + COOLDOWN_SECONDS.get(code, DEFAULT_COOLDOWN)


def reset_state() -> None:
    _circuit.clear()
    cache.clear()


def add_listener(listener: Listener) -> None:
    """Quem quiser registrar histórico (PR 2) se inscreve aqui; falha do ouvinte nunca derruba a busca."""
    if listener not in _listeners:
        _listeners.append(listener)


async def _notify(event: Dict[str, Any]) -> None:
    for listener in list(_listeners):
        try:
            await listener(event)
        except Exception as exc:  # noqa: BLE001
            print(f"[external_intel] listener_failed error_type={type(exc).__name__}")


def _result(status: str, **extra: Any) -> Dict[str, Any]:
    base = {"status": status, "items": [], "provider": None, "providers_tried": [], "cached": False}
    base.update(extra)
    return base


async def search(query: IntelQuery, *, deadline_seconds: float = 25.0,
                 client: Optional[httpx.AsyncClient] = None) -> Dict[str, Any]:
    if not config.engine_enabled():
        return _result(STATUS_DISABLED)
    if query.need not in NEEDS:
        return _result(STATUS_INVALID, reason="necessidade desconhecida")
    try:
        if query.need == NEED_PAGE:
            target = safe_https_url(query.url)
            if not target:
                raise UnsafeQuery("URL inválida ou não pública")
            subject = target
        else:
            subject = public_query(query.query)
    except UnsafeQuery as exc:
        return _result(STATUS_INVALID, reason=str(exc))
    params = {"max": query.max_results, "fresh": query.freshness_days, "c": query.country, "l": query.lang}
    key = cache.query_hash(query.need, subject, params)
    cache_result = not (query.need == NEED_PAGE and query.extra.get("transient"))
    hit = cache.get(key) if cache_result else None
    if hit is not None:
        return {**hit, "cached": True, "query_hash": key}
    if config.budget_backend() == "supabase":
        from . import store
        add_listener(store.record_run)
    if config.budget_backend() == "supabase" and query.need != NEED_PAGE:
        from . import store
        persisted = await store.cached_public(key)
        if persisted is not None:
            cache.put(key, persisted, cache.DEFAULT_TTL.get(query.need, 3600))
            return {**persisted, "query_hash": key}
    normalized = IntelQuery(**{**query.__dict__, "query": subject if query.need != NEED_PAGE else query.query,
                               "url": subject if query.need == NEED_PAGE else query.url})

    async def load() -> Dict[str, Any]:
        return await _run(normalized, key, deadline_seconds, client, cache_result=cache_result)
    result = await cache.single_flight(key, load) if cache_result else await load()
    return {**result, "query_hash": key}


async def _run(query: IntelQuery, key: str, deadline_seconds: float,
               client: Optional[httpx.AsyncClient], *, cache_result: bool = True) -> Dict[str, Any]:
    started = time.monotonic()
    registry = providers.active()
    tried: List[Dict[str, Any]] = []
    gate = budget.get_gate()
    denied_budget = False
    own_client = client is None
    http = client or httpx.AsyncClient()
    try:
        for name in preferred_route(query):
            provider = registry.get(name)
            if provider is None or not provider.supports(query):
                continue
            if circuit_open(name):
                tried.append({"provider": name, "outcome": "circuit_open"})
                continue
            remaining = deadline_seconds - (time.monotonic() - started)
            if remaining <= 1:
                tried.append({"provider": name, "outcome": "deadline"})
                break
            units = provider.units(query)
            decision = await gate.reserve(provider=name, units=units, client_id=query.client_id,
                                          feature=query.feature, need=query.need, query_hash=key)
            if not decision.ok:
                denied_budget = True
                tried.append({"provider": name, "outcome": f"blocked:{decision.reason}"})
                continue
            reservation = decision.reservation
            try:
                fetched = await asyncio.wait_for(provider.fetch(query, http), timeout=remaining)
            except asyncio.TimeoutError:
                await gate.settle(reservation, units_used=units, ok=False, error_code="timeout")
                trip(name, "timeout")
                tried.append({"provider": name, "outcome": "timeout"})
                continue
            except ProviderError as exc:
                await gate.settle(reservation, units_used=units if exc.charged else 0, ok=False, error_code=exc.code)
                trip(name, exc.code)
                tried.append({"provider": name, "outcome": exc.code, "status": exc.status})
                continue
            except Exception as exc:  # noqa: BLE001 — adaptador com bug não derruba a plataforma
                await gate.settle(reservation, units_used=units, ok=False, error_code="internal")
                trip(name, "internal")
                tried.append({"provider": name, "outcome": f"internal:{type(exc).__name__}"})
                continue
            await gate.settle(reservation, units_used=fetched.units_used, ok=True)
            items = merge(fetched.items, limit=max(1, query.max_results))
            tried.append({"provider": name, "outcome": "ok", "items": len(items), "quota": fetched.quota})
            status = STATUS_OK if items else STATUS_NO_RESULTS
            result = _result(status, items=items, provider=name, providers_tried=tried)
            ttl = cache.DEFAULT_TTL.get(query.need, 3600) if items else EMPTY_TTL
            if cache_result:
                cache.put(key, result, ttl)
            await _notify({"query": query, "query_hash": key, "result": result,
                           "elapsed_ms": int((time.monotonic() - started) * 1000)})
            return result
    finally:
        if own_client:
            await http.aclose()
    if config.tenant_ai_fallback() and query.client_id and query.need not in (NEED_PAGE, "social"):
        fallback = await _tenant_ai(query, tried)
        if fallback is not None:
            cache.put(key, fallback, cache.DEFAULT_TTL.get(query.need, 3600))
            await _notify({"query": query, "query_hash": key, "result": fallback,
                           "elapsed_ms": int((time.monotonic() - started) * 1000)})
            return fallback
    attempted = any(t["outcome"] not in ("circuit_open", "deadline") and not str(t["outcome"]).startswith("blocked")
                    for t in tried)
    status = STATUS_BLOCKED if denied_budget and not attempted else STATUS_UNAVAILABLE
    result = _result(status, providers_tried=tried)
    await _notify({"query": query, "query_hash": key, "result": result,
                   "elapsed_ms": int((time.monotonic() - started) * 1000)})
    print(f"[external_intel] need={query.need} feature={query.feature} status={status} "
          f"tried={[t['provider'] + ':' + str(t['outcome']) for t in tried]}")
    return result


async def _tenant_ai(query: IntelQuery, tried: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Última reserva: a IA da própria empresa busca (só chave própria; custo na conta dela)."""
    from ..ai_runtime import AiRuntimeError, resolve
    from .tenant_ai import TenantSearchUnavailable, provider_label, search_items, supports
    try:
        runtime = await resolve(query.client_id)
    except (AiRuntimeError, Exception):  # noqa: BLE001 — IA desligada/sem chave: só não usa a reserva
        return None
    if runtime.mode != "byok" or not supports(runtime):
        return None
    name = provider_label(runtime)
    try:
        items = await search_items(runtime, query=query.query, need=query.need, feature=query.feature,
                                   max_results=query.max_results)
    except TenantSearchUnavailable as exc:
        tried.append({"provider": name, "outcome": str(exc)})
        return None
    items = merge(items, limit=max(1, query.max_results))
    tried.append({"provider": name, "outcome": "ok", "items": len(items)})
    return _result(STATUS_OK if items else STATUS_NO_RESULTS, items=items, provider=name, providers_tried=tried)


async def read_page(url: str, *, client_id: Optional[str] = None, feature: str = "leitura",
                    title: Optional[str] = None, transient: bool = False) -> Dict[str, Any]:
    extra = {"title": title} if title else {}
    if transient:
        extra["transient"] = True
    return await search(IntelQuery(need=NEED_PAGE, url=url, client_id=client_id, feature=feature, max_results=1,
                                   extra=extra))


async def news(query: str, *, client_id: Optional[str], feature: str, days: int = 7, max_results: int = 10) -> Dict[str, Any]:
    return await search(IntelQuery(need=NEED_NEWS, query=query, client_id=client_id, feature=feature,
                                   freshness_days=days, max_results=max_results))


async def check_accounts() -> Dict[str, Any]:
    """Valida chave e saldo em cada fornecedor configurado (não consome busca). Para o painel/admin."""
    out: Dict[str, Any] = {}
    async with httpx.AsyncClient() as http:
        for name in config.PROVIDERS:
            provider = providers.build(name, require_enabled=False)
            info: Dict[str, Any] = {**config.describe()[name], "circuit_open": circuit_open(name)}
            if provider is None:
                out[name] = {**info, "status": "not_configured"}
                continue
            try:
                acct = await provider.account(http)
                out[name] = {**info, "status": "ok", "limit": acct.limit, "used": acct.used,
                             "remaining": acct.remaining, "renews_at": acct.renews_at, "unit": acct.unit,
                             "detail": acct.detail}
            except ProviderError as exc:
                out[name] = {**info, "status": exc.code, "http_status": exc.status}
    return out
