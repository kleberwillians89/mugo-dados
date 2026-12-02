"""Contrato dos adaptadores de fornecedor.

Cada adaptador é independente: conhece só a API do seu fornecedor, devolve itens no formato de
``models.make_item`` e traduz falhas em ``ProviderError``. Roteamento, cache, crédito e fallback
ficam no ``engine``. Nenhum adaptador grava, loga ou devolve a chave.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List, Optional

import httpx

from ..models import IntelQuery

AUTH = "auth"            # chave inválida/revogada
QUOTA = "quota"          # sem crédito / limite do fornecedor
RATE = "rate_limited"    # excesso por segundo/minuto
UPSTREAM = "upstream"    # 5xx do fornecedor
TIMEOUT = "timeout"
NETWORK = "network"
BAD_RESPONSE = "bad_response"
UNSUPPORTED = "unsupported"


class ProviderError(Exception):
    def __init__(self, provider: str, code: str, *, status: Optional[int] = None, charged: bool = False) -> None:
        super().__init__(f"{provider}:{code}" + (f":{status}" if status else ""))
        self.provider = provider
        self.code = code
        self.status = status
        # A chamada pode ter sido cobrada? (timeout: talvez → conta como usada, por segurança)
        self.charged = charged


@dataclass
class FetchResult:
    items: List[Dict[str, Any]]
    units_used: int
    quota: Dict[str, Any] = field(default_factory=dict)  # ex.: {"remaining": 1234}


@dataclass
class AccountStatus:
    provider: str
    ok: bool
    limit: Optional[int] = None
    used: Optional[int] = None
    remaining: Optional[int] = None
    renews_at: Optional[str] = None
    unit: str = "request"
    detail: Optional[str] = None


def raise_for_status(provider: str, response: httpx.Response) -> None:
    status = response.status_code
    if status < 400:
        return
    if status in (401, 403):
        raise ProviderError(provider, AUTH, status=status)
    if status == 402 or (status == 429 and "quota" in response.text[:400].lower()):
        raise ProviderError(provider, QUOTA, status=status)
    if status == 429:
        raise ProviderError(provider, RATE, status=status)
    if status >= 500:
        raise ProviderError(provider, UPSTREAM, status=status)
    raise ProviderError(provider, BAD_RESPONSE, status=status)


class Provider:
    name: str = ""
    needs: FrozenSet[str] = frozenset()
    unit: str = "request"

    def __init__(self, api_key: str, *, timeout: float = 12.0) -> None:
        self._key = api_key
        self.timeout = timeout

    def __repr__(self) -> str:  # nunca mostra a chave
        return f"<{type(self).__name__} provider={self.name}>"

    def supports(self, query: IntelQuery) -> bool:
        return query.need in self.needs

    def units(self, query: IntelQuery) -> int:
        return 1

    async def fetch(self, query: IntelQuery, client: httpx.AsyncClient) -> FetchResult:
        raise NotImplementedError

    async def account(self, client: httpx.AsyncClient) -> AccountStatus:
        return AccountStatus(self.name, ok=True, detail="fornecedor não expõe saldo por API")

    async def _call(self, client: httpx.AsyncClient, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            response = await client.request(method, url, timeout=self.timeout, follow_redirects=False, **kwargs)
        except httpx.TimeoutException as exc:
            raise ProviderError(self.name, TIMEOUT, charged=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(self.name, NETWORK) from exc
        raise_for_status(self.name, response)
        return response

    @staticmethod
    def _json(provider: str, response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderError(provider, BAD_RESPONSE, status=response.status_code) from exc
