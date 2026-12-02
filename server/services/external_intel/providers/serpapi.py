"""SerpAPI (Google Notícias e Google). Chave: SERPAPI_API_KEY. 1 busca = 1 unidade.

A chave vai em ``api_key`` na query string (exigência da SerpAPI); o motor nunca loga URL de chamada.
"""
from __future__ import annotations

from typing import Any, Dict, List

import httpx

from ..models import (NEED_COMPETITORS, NEED_MARKET, NEED_NEWS, NEED_REFERENCES, NEED_TRENDS,
                      IntelQuery, compact, make_item)
from .base import AccountStatus, FetchResult, Provider

SEARCH_URL = "https://serpapi.com/search.json"
ACCOUNT_URL = "https://serpapi.com/account.json"


def _news_rows(rows: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if row.get("link"):
            out.append(row)
        for story in row.get("stories") or []:  # blocos "Destaques" agrupam matérias
            if isinstance(story, dict) and story.get("link"):
                out.append(story)
    return out


def parse_news(data: Any) -> List[Dict[str, Any]]:
    rows = _news_rows(data.get("news_results") if isinstance(data, dict) else None)
    items = []
    for row in rows:
        source = row.get("source") if isinstance(row.get("source"), dict) else {}
        authors = source.get("authors") or row.get("authors") or []
        author = ", ".join(a for a in authors if isinstance(a, str)) if isinstance(authors, list) else None
        items.append(make_item(title=row.get("title"), url=row.get("link"), provider="serpapi", need=NEED_NEWS,
                               source_name=source.get("name") or (row.get("source") if isinstance(row.get("source"), str) else None),
                               author=author, published_at=row.get("iso_date") or row.get("date"),
                               snippet=row.get("snippet")))
    return compact(items)


def parse_web(data: Any, *, need: str) -> List[Dict[str, Any]]:
    rows = data.get("organic_results") if isinstance(data, dict) else None
    return compact([
        make_item(title=r.get("title"), url=r.get("link"), provider="serpapi", need=need,
                  source_name=r.get("source"), published_at=None,  # "date" orgânico é texto livre ("3 dias atrás")
                  snippet=r.get("snippet"))
        for r in rows or [] if isinstance(r, dict)
    ])


class SerpApiProvider(Provider):
    name = "serpapi"
    unit = "search"
    needs = frozenset({NEED_NEWS, NEED_MARKET, NEED_TRENDS, NEED_COMPETITORS, NEED_REFERENCES})

    async def fetch(self, query: IntelQuery, client: httpx.AsyncClient) -> FetchResult:
        news = query.need == NEED_NEWS
        params: Dict[str, Any] = {"engine": "google_news" if news else "google", "q": query.query,
                                  "gl": query.country.lower(), "hl": "pt-br" if query.lang == "pt" else query.lang,
                                  "api_key": self._key}
        if not news:
            params["num"] = min(20, max(1, query.max_results))
            if query.freshness_days:
                params["tbs"] = "qdr:d" if query.freshness_days <= 1 else "qdr:w" if query.freshness_days <= 7 else "qdr:m"
        response = await self._call(client, "GET", SEARCH_URL, params=params)
        data = self._json(self.name, response)
        items = parse_news(data) if news else parse_web(data, need=query.need)
        return FetchResult(items[: query.max_results * 2], 1)

    async def account(self, client: httpx.AsyncClient) -> AccountStatus:
        response = await self._call(client, "GET", ACCOUNT_URL, params={"api_key": self._key})
        data = self._json(self.name, response) or {}

        def num(key: str):
            try:
                return int(data.get(key)) if data.get(key) is not None else None
            except (TypeError, ValueError):
                return None
        return AccountStatus(self.name, ok=True, limit=num("searches_per_month"), used=num("this_month_usage"),
                             remaining=num("plan_searches_left") if num("plan_searches_left") is not None else num("total_searches_left"),
                             unit=self.unit)
