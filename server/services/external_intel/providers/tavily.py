"""Tavily (busca para IA e extração de página). Chave: TAVILY_API_KEY.

Crédito: busca ``basic`` = 1; extração ``basic`` = 1 a cada 5 URLs. Usamos sempre ``basic``.
"""
from __future__ import annotations

from typing import Any, Dict, List

import httpx

from ..models import (NEED_COMPETITORS, NEED_MARKET, NEED_NEWS, NEED_PAGE, NEED_REFERENCES, NEED_TRENDS,
                      IntelQuery, compact, make_item)
from ..safety import safe_https_url
from .base import BAD_RESPONSE, AccountStatus, FetchResult, Provider, ProviderError

SEARCH_URL = "https://api.tavily.com/search"
EXTRACT_URL = "https://api.tavily.com/extract"
USAGE_URL = "https://api.tavily.com/usage"


def parse_search(data: Any, *, need: str) -> List[Dict[str, Any]]:
    rows = data.get("results") if isinstance(data, dict) else None
    return compact([
        make_item(title=r.get("title"), url=r.get("url"), provider="tavily", need=need,
                  published_at=r.get("published_date"), snippet=r.get("content"))
        for r in rows or [] if isinstance(r, dict)
    ])


class TavilyProvider(Provider):
    name = "tavily"
    unit = "credit"
    needs = frozenset({NEED_NEWS, NEED_MARKET, NEED_TRENDS, NEED_COMPETITORS, NEED_REFERENCES, NEED_PAGE})

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}

    async def fetch(self, query: IntelQuery, client: httpx.AsyncClient) -> FetchResult:
        if query.need == NEED_PAGE:
            return await self._extract(query, client)
        body: Dict[str, Any] = {"query": query.query, "search_depth": "basic", "include_answer": False,
                                "include_raw_content": False, "max_results": min(20, max(1, query.max_results))}
        if query.need == NEED_NEWS:
            body["topic"] = "news"
            if query.freshness_days:
                body["days"] = int(query.freshness_days)
        else:
            body["topic"] = "general"
            body["country"] = "brazil" if query.country.upper() == "BR" else None
            body = {k: v for k, v in body.items() if v is not None}
        response = await self._call(client, "POST", SEARCH_URL, json=body, headers=self._headers())
        return FetchResult(parse_search(self._json(self.name, response), need=query.need), 1)

    async def _extract(self, query: IntelQuery, client: httpx.AsyncClient) -> FetchResult:
        url = safe_https_url(query.url)
        if not url:
            raise ProviderError(self.name, BAD_RESPONSE)
        response = await self._call(client, "POST", EXTRACT_URL, json={"urls": [url], "extract_depth": "basic"},
                                    headers=self._headers())
        data = self._json(self.name, response)
        rows = data.get("results") if isinstance(data, dict) else None
        items = compact([
            make_item(title=(query.extra or {}).get("title") or r.get("url"), url=r.get("url"), provider=self.name,
                      need=NEED_PAGE, content=r.get("raw_content"))
            for r in rows or [] if isinstance(r, dict)
        ])
        return FetchResult(items, 1)

    async def account(self, client: httpx.AsyncClient) -> AccountStatus:
        response = await self._call(client, "GET", USAGE_URL, headers=self._headers())
        data = self._json(self.name, response)
        acct = data.get("account") if isinstance(data, dict) else None
        key = data.get("key") if isinstance(data, dict) else None
        limit = used = None
        if isinstance(acct, dict) and acct.get("plan_limit") is not None:
            limit, used = acct.get("plan_limit"), acct.get("plan_usage")
        elif isinstance(key, dict) and key.get("limit") is not None:
            limit, used = key.get("limit"), key.get("usage")
        try:
            limit = int(limit) if limit is not None else None
            used = int(used) if used is not None else None
        except (TypeError, ValueError):
            limit = used = None
        remaining = limit - used if limit is not None and used is not None else None
        return AccountStatus(self.name, ok=True, limit=limit, used=used, remaining=remaining, unit=self.unit,
                             detail=None if limit is not None else "saldo não informado pela API")
