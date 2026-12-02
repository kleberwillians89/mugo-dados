"""Brave Search API (web e notícias). Chave: BRAVE_SEARCH_API_KEY."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx

from ..models import (NEED_COMPETITORS, NEED_MARKET, NEED_NEWS, NEED_REFERENCES, NEED_TRENDS,
                      IntelQuery, compact, make_item)
from .base import FetchResult, Provider

WEB_URL = "https://api.search.brave.com/res/v1/web/search"
NEWS_URL = "https://api.search.brave.com/res/v1/news/search"


def freshness(days: Optional[int]) -> Optional[str]:
    if not days:
        return None
    return "pd" if days <= 1 else "pw" if days <= 7 else "pm" if days <= 31 else "py"


def search_lang(lang: str, country: str) -> str:
    """A Brave não aceita "pt" (422): português precisa ser "pt-br" ou "pt-pt"."""
    lang = (lang or "").lower()
    if lang == "pt":
        return "pt-pt" if (country or "").upper() == "PT" else "pt-br"
    return lang or "pt-br"


def _monthly(headers: httpx.Headers, name: str) -> Optional[int]:
    parts = [p.strip() for p in (headers.get(name) or "").split(",") if p.strip()]
    try:
        return int(parts[-1]) if len(parts) >= 2 else None
    except ValueError:
        return None


def monthly_remaining(headers: httpx.Headers) -> Optional[int]:
    """``X-RateLimit-Remaining: 1, 1999`` → 1999 (segunda janela = mês).

    No plano por créditos a Brave manda limite mensal 0 e restante 0 mesmo com saldo: aí o cabeçalho não diz nada
    sobre o saldo e é ignorado (vale a franquia configurada em intel_providers)."""
    limit = _monthly(headers, "x-ratelimit-limit")
    if not limit or limit <= 0:
        return None
    return _monthly(headers, "x-ratelimit-remaining")


def parse(data: Any, *, news: bool, need: str) -> List[Dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    rows = data.get("results") if news else (data.get("web") or {}).get("results")
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        meta = row.get("meta_url") or {}
        profile = row.get("profile") or {}
        out.append(make_item(
            title=row.get("title"), url=row.get("url"), provider="brave", need=need,
            source_name=profile.get("name") or (meta.get("hostname") if isinstance(meta, dict) else None),
            published_at=row.get("page_age"),  # "age" é texto relativo ("2 dias"): não vira data
            snippet=row.get("description"),
        ))
    return compact(out)


class BraveProvider(Provider):
    name = "brave"
    needs = frozenset({NEED_NEWS, NEED_MARKET, NEED_TRENDS, NEED_COMPETITORS, NEED_REFERENCES})

    async def fetch(self, query: IntelQuery, client: httpx.AsyncClient) -> FetchResult:
        news = query.need == NEED_NEWS
        params: Dict[str, Any] = {"q": query.query, "count": min(20, max(1, query.max_results)),
                                  "country": query.country, "search_lang": search_lang(query.lang, query.country),
                                  "safesearch": "moderate"}
        fresh = freshness(query.freshness_days)
        if fresh:
            params["freshness"] = fresh
        response = await self._call(client, "GET", NEWS_URL if news else WEB_URL, params=params,
                                    headers={"X-Subscription-Token": self._key, "Accept": "application/json"})
        items = parse(self._json(self.name, response), news=news, need=query.need)
        remaining = monthly_remaining(response.headers)
        return FetchResult(items, 1, {"remaining": remaining} if remaining is not None else {})
