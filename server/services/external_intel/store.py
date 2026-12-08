"""Persistência do motor: histórico, saldo informado, cache público entre processos, resultados por empresa
e limites de uso por empresa (experiência gratuita).

Tudo aqui é "melhor esforço" para leitura/registro; o que protege o gasto é a reserva atômica.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

from . import cache
from .status import STATUS_BLOCKED, STATUS_OK, STATUS_UNAVAILABLE
from .safety import strip_internal

LIMIT_KEYS = {
    "clipping": "clipping_runs_per_week",
    "referencias": "references_per_week",
    "pesquisa_manual": "manual_searches_per_month",
    "concorrentes": "competitor_analyses_per_month",
    "recomendacoes": "recommendations_per_week",
}
_policy_cache: Optional[tuple[float, Dict[str, Dict[str, Any]]]] = None


async def provider_policies() -> Dict[str, Dict[str, Any]]:
    """allow_persist / allow_cross_tenant por fornecedor (cache de 60 s). Sem banco: nada é persistido."""
    global _policy_cache
    if _policy_cache and time.monotonic() - _policy_cache[0] < 60:
        return _policy_cache[1]
    from ..ig_supabase import sb_select
    try:
        rows = await sb_select("intel_providers", select="provider,allow_persist,allow_cross_tenant", limit=10)
        policies = {r["provider"]: r for r in rows or []}
    except Exception:  # noqa: BLE001
        policies = {}
    _policy_cache = (time.monotonic(), policies)
    return policies


async def record_run(event: Dict[str, Any]) -> None:
    """Ouvinte do motor: histórico, saldo da Brave pelo cabeçalho e cache público persistido."""
    from ..ig_supabase import sb_insert, sb_rpc, sb_upsert
    query, result = event["query"], event["result"]
    await sb_insert("intel_runs", {
        "client_id": query.client_id, "feature": query.feature[:80], "need": query.need,
        "query_hash": event.get("query_hash"), "status": result["status"], "provider": result.get("provider"),
        "providers_tried": result.get("providers_tried") or [], "items_count": len(result.get("items") or []),
        "elapsed_ms": event.get("elapsed_ms"),
    }, returning="minimal")
    for attempt in result.get("providers_tried") or []:
        remaining = (attempt.get("quota") or {}).get("remaining")
        if isinstance(remaining, int):
            await sb_rpc("intel_report_quota", {"p_provider": attempt["provider"], "p_remaining": remaining,
                                                "p_limit": None, "p_renews_at": None})
    provider = result.get("provider")
    policy = (await provider_policies()).get(provider or "") or {}
    if result["status"] == STATUS_OK and policy.get("allow_persist") and policy.get("allow_cross_tenant"):
        ttl = cache.DEFAULT_TTL.get(query.need, 3600)
        await sb_upsert("intel_query_cache", [{
            "query_hash": event.get("query_hash"), "need": query.need, "provider": provider, "status": result["status"],
            "items": [strip_internal(i) for i in result.get("items") or []],
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(seconds=ttl)).isoformat(),
        }], on_conflict="query_hash")


async def cached_public(query_hash: str) -> Optional[Dict[str, Any]]:
    """Resultado público ainda válido, gravado por outro processo/empresa (só fornecedor que permite)."""
    from ..ig_supabase import sb_select
    try:
        rows = await sb_select("intel_query_cache", select="provider,status,items,expires_at",
                               filters={"query_hash": f"eq.{query_hash}",
                                        "expires_at": f"gt.{datetime.now(timezone.utc).isoformat()}"}, limit=1)
    except Exception:  # noqa: BLE001
        return None
    if not rows:
        return None
    row = rows[0]
    return {"status": row["status"], "items": row.get("items") or [], "provider": row.get("provider"),
            "providers_tried": [], "cached": True}


async def save_results(client_id: str, feature: str, items: List[Dict[str, Any]]) -> int:
    """Guarda referências na empresa (RLS). Só metadados e trecho; texto integral da página não é guardado."""
    from ..ig_supabase import sb_upsert
    rows = []
    for item in items:
        if not item.get("url") or not item.get("title") or not item.get("url_hash"):
            continue
        rows.append({
            "client_id": client_id, "feature": feature[:80], "need": item.get("need") or "market",
            "url_hash": item["url_hash"], "title": item["title"][:300], "url": item["url"],
            "source_name": item.get("source_name"), "author": item.get("author"),
            "published_at": item.get("published_at"), "collected_at": item.get("collected_at"),
            "snippet": item.get("snippet"), "provider": item.get("provider") or "desconhecido",
        })
    if rows:
        await sb_upsert("intel_results", rows, on_conflict="client_id,feature,url_hash")
    return len(rows)


async def claim_feature(client_id: str, action: str, *, ref: Optional[str] = None) -> Dict[str, Any]:
    """Consome uma unidade do limite da empresa (ex.: ``clipping`` → 2x/semana). Sem banco = negado."""
    key = LIMIT_KEYS.get(action)
    if not key:
        return {"ok": False, "reason": "invalid_limit_key"}
    from ..ig_supabase import sb_rpc
    try:
        result = await sb_rpc("intel_claim_feature", {"p_client_id": client_id, "p_limit_key": key, "p_ref": ref})
    except Exception as exc:  # noqa: BLE001
        print(f"[external_intel] claim_failed action={action} error_type={type(exc).__name__}")
        return {"ok": False, "reason": "budget_unavailable"}
    if isinstance(result, list):
        result = result[0] if result else {}
    return result if isinstance(result, dict) else {"ok": False, "reason": "budget_unavailable"}


async def sync_quotas(check_accounts: Callable[[], Awaitable[Dict[str, Any]]]) -> Dict[str, Any]:
    """Job: consulta conta/saldo de cada fornecedor configurado e grava em ``intel_providers``.

    ``check_accounts`` vem de quem chama (o engine), para o store não importar o engine (ciclo)."""
    from ..ig_supabase import sb_rpc
    report = await check_accounts()
    for name, info in report.items():
        if info.get("status") == "ok" and isinstance(info.get("remaining"), int):
            await sb_rpc("intel_report_quota", {"p_provider": name, "p_remaining": info["remaining"],
                                                "p_limit": info.get("limit"), "p_renews_at": info.get("renews_at")})
    return {name: {k: info.get(k) for k in ("status", "remaining", "limit", "renews_at")} for name, info in report.items()}


async def sync_provider(name: str) -> bool:
    """Lê saldo/franquia de UM fornecedor e grava. True se o fornecedor informou a franquia."""
    from .. import ig_supabase
    from . import providers
    import httpx
    provider = providers.build(name, require_enabled=False)
    if provider is None:
        return False
    try:
        async with httpx.AsyncClient() as http:
            acct = await provider.account(http)
    except Exception as exc:  # noqa: BLE001
        print(f"[external_intel] quota_sync_failed provider={name} error_type={type(exc).__name__}")
        return False
    # Sem franquia informada (ex.: Firecrawl só devolve o saldo), o saldo vira o teto: nunca maior que o real.
    limit = acct.limit if acct.limit is not None else acct.remaining
    if limit is None:
        return False
    await ig_supabase.sb_rpc("intel_report_quota", {"p_provider": name, "p_remaining": acct.remaining,
                                                    "p_limit": limit, "p_renews_at": acct.renews_at})
    return True


UNAVAILABLE_MESSAGE = ("Novas pesquisas externas estão temporariamente indisponíveis (franquia do período "
                       "esgotada). Mostramos o histórico já coletado; a busca volta na renovação dos créditos.")


def user_message(status: str) -> Optional[str]:
    """Texto para o usuário quando o motor não pôde buscar (nunca expõe fornecedor nem saldo)."""
    if status in (STATUS_BLOCKED, STATUS_UNAVAILABLE):
        return UNAVAILABLE_MESSAGE
    return None
