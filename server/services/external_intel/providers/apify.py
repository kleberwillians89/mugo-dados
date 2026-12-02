"""Apify (sinais públicos de redes por hashtag). Chave: APIFY_API_TOKEN (alias APIFY_TOKEN). Opt-in.

Custo é por execução de actor, em dólar: a unidade aqui é CENTAVO de dólar estimado
(``INTEL_APIFY_ESTIMATED_RUN_CENTS``, padrão 25). Só roda quando incluído em EXTERNAL_INTEL_PROVIDERS.
Não traz perfil pessoal nem contato: só post público com link, data e autor exibido na rede.
"""
from __future__ import annotations

import re
from typing import Any, Dict

import httpx

from .. import config
from ..models import NEED_SOCIAL, IntelQuery, compact, make_item
from .base import AccountStatus, FetchResult, Provider

BASE = "https://api.apify.com/v2"


def hashtags(query: str) -> list:
    words = re.findall(r"[0-9A-Za-zÀ-ÿ_]+", query or "")
    return [w.lower() for w in words if len(w) >= 3][:3]


def parse(rows: Any) -> list:
    items = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        caption = row.get("caption") or ""
        items.append(make_item(title=(caption[:140] or row.get("url")), url=row.get("url"), provider="apify",
                               need=NEED_SOCIAL, source_name="Instagram",
                               author=row.get("ownerUsername") and f"@{row.get('ownerUsername')}",
                               published_at=row.get("timestamp"), snippet=caption))
    return compact(items)


class ApifyProvider(Provider):
    name = "apify"
    unit = "usd_cent"
    needs = frozenset({NEED_SOCIAL})

    def __init__(self, api_key: str, *, timeout: float = 90.0) -> None:
        super().__init__(api_key, timeout=timeout)

    def units(self, query: IntelQuery) -> int:
        return config.int_env("INTEL_APIFY_ESTIMATED_RUN_CENTS", 25, minimum=1, maximum=10_000)

    async def fetch(self, query: IntelQuery, client: httpx.AsyncClient) -> FetchResult:
        tags = hashtags(query.query)
        actor = (config._env("APIFY_INSTAGRAM_HASHTAG_ACTOR") or "apify~instagram-hashtag-scraper")
        body: Dict[str, Any] = {"hashtags": tags, "resultsLimit": min(20, max(1, query.max_results))}
        response = await self._call(client, "POST", f"{BASE}/acts/{actor}/run-sync-get-dataset-items",
                                    params={"timeout": 80, "memory": 1024}, json=body,
                                    headers={"Authorization": f"Bearer {self._key}"})
        return FetchResult(parse(self._json(self.name, response)), self.units(query))

    async def account(self, client: httpx.AsyncClient) -> AccountStatus:
        response = await self._call(client, "GET", f"{BASE}/users/me/limits",
                                    headers={"Authorization": f"Bearer {self._key}"})
        data = (self._json(self.name, response) or {}).get("data") or {}
        limit_usd = (data.get("limits") or {}).get("maxMonthlyUsageUsd")
        used_usd = (data.get("current") or {}).get("monthlyUsageUsd")
        cycle = data.get("monthlyUsageCycle") or {}
        to_cents = lambda v: int(round(float(v) * 100)) if isinstance(v, (int, float)) else None  # noqa: E731
        limit, used = to_cents(limit_usd), to_cents(used_usd)
        return AccountStatus(self.name, ok=True, limit=limit, used=used,
                             remaining=(limit - used) if limit is not None and used is not None else None,
                             renews_at=cycle.get("endAt"), unit=self.unit)
