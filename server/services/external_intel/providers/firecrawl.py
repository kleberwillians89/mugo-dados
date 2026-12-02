"""Firecrawl (leitura do texto principal de uma URL pública). Chave: FIRECRAWL_API_KEY. 1 página = 1 crédito.

Só lê URL que já veio de outra fonte ou que a equipe colou; nunca rastreia site inteiro (crawl).
"""
from __future__ import annotations

from typing import Any

import httpx

from ..models import NEED_PAGE, IntelQuery, compact, make_item
from ..safety import safe_https_url
from .base import BAD_RESPONSE, AccountStatus, FetchResult, Provider, ProviderError

SCRAPE_URL = "https://api.firecrawl.dev/v1/scrape"
CREDITS_URL = "https://api.firecrawl.dev/v1/team/credit-usage"


def parse(data: Any, *, url: str) -> list:
    if not isinstance(data, dict) or not data.get("success"):
        return []
    body = data.get("data") or {}
    meta = body.get("metadata") or {}
    final_url = safe_https_url(meta.get("sourceURL") or meta.get("url") or url) or url
    return compact([make_item(
        title=meta.get("title") or meta.get("ogTitle"), url=final_url, provider="firecrawl", need=NEED_PAGE,
        source_name=meta.get("ogSiteName"), author=meta.get("author"),
        published_at=meta.get("publishedTime") or meta.get("article:published_time"),
        snippet=meta.get("description") or meta.get("ogDescription"), content=body.get("markdown"),
    )])


class FirecrawlProvider(Provider):
    name = "firecrawl"
    unit = "credit"
    needs = frozenset({NEED_PAGE})

    def __init__(self, api_key: str, *, timeout: float = 30.0) -> None:
        super().__init__(api_key, timeout=timeout)

    async def fetch(self, query: IntelQuery, client: httpx.AsyncClient) -> FetchResult:
        url = safe_https_url(query.url)
        if not url:
            raise ProviderError(self.name, BAD_RESPONSE)
        response = await self._call(
            client, "POST", SCRAPE_URL,
            json={"url": url, "formats": ["markdown"], "onlyMainContent": True, "blockAds": True, "timeout": 25000},
            headers={"Authorization": f"Bearer {self._key}"},
        )
        return FetchResult(parse(self._json(self.name, response), url=url), 1)

    async def account(self, client: httpx.AsyncClient) -> AccountStatus:
        response = await self._call(client, "GET", CREDITS_URL, headers={"Authorization": f"Bearer {self._key}"})
        data = (self._json(self.name, response) or {}).get("data") or {}
        try:
            remaining = int(data.get("remaining_credits")) if data.get("remaining_credits") is not None else None
        except (TypeError, ValueError):
            remaining = None
        plan = data.get("plan_credits")
        return AccountStatus(self.name, ok=True, remaining=remaining, unit=self.unit,
                             limit=int(plan) if isinstance(plan, (int, float)) else None,
                             renews_at=data.get("billing_period_end"))
