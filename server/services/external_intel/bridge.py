"""Ponte com a interface que o motor de IA já consome (``external_research.ExternalResearchProvider``).

Com ``EXTERNAL_INTEL_ENGINE=on``, ``external_research.get_provider()`` devolve esta ponte no lugar do
adaptador Brave direto. Snapshot de inteligência, Mugô IA (pesquisa no chat) e Projetos passam a usar o
motor (roteamento, crédito, cache, fallback) sem mudar uma linha deles. Formato de saída idêntico ao do
Brave atual, para nada quebrar na tela nem nos prompts.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from . import engine
from .models import NEED_MARKET, NEED_REFERENCES, IntelQuery


def _brand(value: Any) -> str:
    name = re.sub(r"\s+", " ", str(value or "")).strip()
    return name[:80] if 2 <= len(name) <= 120 else ""


async def public_brand_name(client_id: str) -> str:
    from ..ig_supabase import sb_select
    rows = await sb_select("clients", select="id,name", filters={"id": f"eq.{client_id}"}, limit=1)
    return _brand(rows[0].get("name")) if rows else ""


def to_reference(item: Dict[str, Any], category: str) -> Dict[str, Any]:
    """Item do motor → item do contrato antigo (CONTENT_REFERENCE com source_url e researched_at)."""
    return {
        "kind": "CONTENT_REFERENCE",
        "handle": None,
        "platform": "web",
        "profile_url": None,
        "category": category,
        "reason_relevant": item.get("title"),
        "observed_format": "resultado de pesquisa",
        "public_signal": item.get("snippet") or item.get("title"),
        "source_url": item.get("url"),
        "researched_at": item.get("collected_at"),
    }


class EngineResearchProvider:
    name = "mugoverso_intel"

    async def _search(self, client_id: str, need: str, suffix: str, category: str) -> List[Dict[str, Any]]:
        brand = await public_brand_name(client_id)
        if not brand:
            return []
        result = await engine.search(IntelQuery(need=need, query=f'"{brand}" {suffix}', client_id=client_id,
                                                feature="snapshot_inteligencia", max_results=6))
        return [to_reference(i, category) for i in result.get("items") or []]

    async def search_public(self, query: str, category: str) -> List[Dict[str, Any]]:
        """Consulta pública escrita pela equipe (Projetos). Mesmo formato do Brave atual."""
        need = NEED_MARKET if category in ("market", "mercado") else NEED_REFERENCES
        result = await engine.search(IntelQuery(need=need, query=query, client_id=None, feature="projetos", max_results=6))
        if result["status"] in (engine.STATUS_BLOCKED, engine.STATUS_UNAVAILABLE, engine.STATUS_INVALID):
            raise RuntimeError(result["status"])
        return [to_reference(i, category) for i in result.get("items") or []]

    async def research_brand_context(self, *, client_id: str, query: Dict[str, Any]) -> List[Dict[str, Any]]:
        return await self.find_market_signals(client_id=client_id, query=query)

    async def find_market_signals(self, *, client_id: str, query: Dict[str, Any]) -> List[Dict[str, Any]]:
        return await self._search(client_id, NEED_MARKET, "mercado tendências setor notícias", "market")

    async def find_creators(self, *, client_id: str, query: Dict[str, Any]) -> List[Dict[str, Any]]:
        return []  # busca web não comprova identidade nem métricas de criador

    async def find_content_references(self, *, client_id: str, query: Dict[str, Any]) -> List[Dict[str, Any]]:
        return await self._search(client_id, NEED_REFERENCES, "campanhas marketing conteúdo referências", "references")
