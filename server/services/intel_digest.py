"""Inteligência já coletada servida aos demais módulos (PR 5), sem nenhuma pesquisa nova.

Dashboard, CRM, WhatsApp, E-mail Marketing, Calendário, Landing Pages e Biblioteca leem o que o Clipping e os
módulos do PR 4 já guardaram (``studio_clippings``, ``intel_insights``, ``intel_results``). Nenhuma chamada sai
para fornecedor de pesquisa e nenhuma IA é chamada aqui.

Sugestões viram RASCUNHO só quando a equipe pede: pauta no Calendário (Social Media) ou Briefing para o canal
(WhatsApp, e-mail, landing page...). Nada é disparado, publicado ou enviado sem aprovação.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .ig_supabase import sb_select
from .studio_calendar import StudioError

CONSUMERS = ("dashboard", "crm", "whatsapp", "email", "calendario", "landing_pages", "biblioteca")
# De quais módulos e de quais tipos de recomendação cada tela se alimenta.
FEEDS: Dict[str, Dict[str, Any]] = {
    "dashboard": {"modules": ("midia_on", "ecommerce", "social_media"), "kinds": None, "news": 3, "references": 0},
    "crm": {"modules": ("prospeccao", "ecommerce"), "kinds": None, "news": 2, "references": 0},
    "whatsapp": {"modules": ("ecommerce", "social_media"), "kinds": ("oportunidade", "produto", "colecao", "preco", "pauta"), "news": 0, "references": 0},
    "email": {"modules": ("ecommerce", "social_media"), "kinds": ("oportunidade", "produto", "colecao", "pauta", "tendencia"), "news": 1, "references": 0},
    "calendario": {"modules": ("social_media",), "kinds": None, "news": 2, "references": 0},
    "landing_pages": {"modules": ("midia_on", "ecommerce"), "kinds": ("landing_page", "posicionamento", "oportunidade", "produto"), "news": 0, "references": 2},
    "biblioteca": {"modules": (), "kinds": None, "news": 0, "references": 12},
}
CHANNEL_LABEL = {"dashboard": "Dashboard", "crm": "CRM", "whatsapp": "WhatsApp", "email": "E-mail Marketing",
                 "calendario": "Calendário", "landing_pages": "Landing page", "biblioteca": "Biblioteca"}
MAX_ITEMS = 6


async def _safe(fn, default):
    try:
        return await fn()
    except Exception:  # noqa: BLE001 — migração pendente ou tabela vazia: a tela segue sem a seção
        return default


def _sources(insight: Dict[str, Any], numbers: List[int]) -> List[Dict[str, Any]]:
    by_n = {s.get("n"): s for s in insight.get("sources") or []}
    return [{"title": by_n[n].get("title"), "url": by_n[n].get("url"), "source_name": by_n[n].get("source_name"),
             "published_at": by_n[n].get("published_at")} for n in numbers if n in by_n and str(by_n[n].get("url") or "").startswith("https://")]


def compose(consumer: str, insights: List[Dict[str, Any]], news: List[Dict[str, Any]], references: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Monta o resumo da tela a partir do que já está guardado. Puro, para teste."""
    feed = FEEDS[consumer]
    items: List[Dict[str, Any]] = []
    newest: Dict[str, Dict[str, Any]] = {}
    for insight in sorted(insights, key=lambda r: str(r.get("created_at") or ""), reverse=True):
        newest.setdefault(insight.get("module"), insight)
    for module in feed["modules"]:
        insight = newest.get(module)
        if not insight:
            continue
        for idx, rec in enumerate(insight.get("recommendations") or []):
            if feed["kinds"] and rec.get("kind") not in feed["kinds"]:
                continue
            items.append({"origin": "insight", "insight_id": insight.get("id"), "index": idx, "module": module,
                          "kind": rec.get("kind"), "title": rec.get("company") or rec.get("title"),
                          "detail": rec.get("action") or rec.get("description"), "why": rec.get("why"),
                          "sources": _sources(insight, rec.get("sources") or []), "draft": rec.get("draft"),
                          "collected_at": insight.get("created_at")})
    for row in news[: feed["news"]]:
        items.append({"origin": "clipping", "clipping_id": row.get("id"), "module": "clipping", "kind": row.get("category") or "noticia",
                      "title": row.get("title"), "detail": row.get("recommended_action") or row.get("summary"),
                      "why": row.get("justification"),
                      "sources": [{"title": row.get("title"), "url": row.get("url"), "source_name": row.get("source"),
                                   "published_at": row.get("published_at")}] if str(row.get("url") or "").startswith("https://") else [],
                      "draft": {"kind": "briefing", "id": row["brief_id"]} if row.get("brief_id") else None,
                      "collected_at": row.get("created_at")})
    refs = [{"title": r.get("title"), "url": r.get("url"), "source_name": r.get("source_name"), "author": r.get("author"),
             "published_at": r.get("published_at"), "collected_at": r.get("collected_at")}
            for r in references[: feed["references"]] if str(r.get("url") or "").startswith("https://")]
    return {"consumer": consumer, "items": items[:MAX_ITEMS] if consumer != "biblioteca" else [], "references": refs,
            "searched": False}


async def digest(client_id: str, consumer: str) -> Dict[str, Any]:
    if consumer not in CONSUMERS:
        raise StudioError("INTEL_MODULE_INVALID")
    feed = FEEDS[consumer]
    since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    insights: List[Dict[str, Any]] = []
    if feed["modules"]:
        insights = await _safe(lambda: sb_select("intel_insights", select="id,module,recommendations,sources,created_at",
                                                 filters={"client_id": f"eq.{client_id}", "module": f"in.({','.join(feed['modules'])})",
                                                          "created_at": f"gte.{since}"},
                                                 order="created_at.desc", limit=10), [])
    news: List[Dict[str, Any]] = []
    if feed["news"]:
        news = await _safe(lambda: sb_select("studio_clippings",
                                             select="id,title,url,source,published_at,summary,justification,recommended_action,category,brief_id,created_at,relevance",
                                             filters={"client_id": f"eq.{client_id}", "relevant": "is.true", "status": "neq.arquivado",
                                                      "created_at": f"gte.{since}"},
                                             order="relevance.desc.nullslast,published_at.desc.nullslast", limit=feed["news"]), [])
    references: List[Dict[str, Any]] = []
    if feed["references"]:
        references = await _safe(lambda: sb_select("intel_results",
                                                   select="title,url,source_name,author,published_at,collected_at",
                                                   filters={"client_id": f"eq.{client_id}", "feature": "eq.referencias"},
                                                   order="collected_at.desc", limit=feed["references"]), [])
    return compose(consumer, insights, news, references)


async def to_draft(client_id: str, consumer: str, *, origin: str, item_id: str, index: Optional[int],
                   user_id: str, author: str) -> Dict[str, Any]:
    """Sugestão → rascunho para o canal da tela. Social Media vai ao Calendário; o resto vira Briefing do canal."""
    if consumer not in CONSUMERS:
        raise StudioError("INTEL_MODULE_INVALID")
    if origin == "clipping":
        from .clipping_intel import to_brief
        return {**(await to_brief(client_id, item_id, user_id=user_id, author=author)), "kind": "briefing"}
    if origin != "insight" or index is None:
        raise StudioError("INTEL_INSIGHT_NOT_FOUND")
    from . import intel_modules
    insight = await intel_modules._insight(client_id, item_id)
    recs = insight.get("recommendations") or []
    if not (0 <= index < len(recs)):
        raise StudioError("INTEL_INSIGHT_NOT_FOUND")
    if insight["module"] in ("social_media", "prospeccao") and consumer in ("calendario", "crm", "dashboard"):
        return await intel_modules.to_draft(client_id, item_id, index, user_id=user_id, author=author)
    rec = recs[index]
    from .studio_briefs import create_brief
    links = [s["url"] for s in _sources(insight, rec.get("sources") or [])]
    channel = CHANNEL_LABEL[consumer]
    request = (f"[{channel}] {rec.get('company') or rec.get('title')}\n{rec.get('description') or ''}\n"
               f"Por quê: {rec.get('why') or ''}\nAção sugerida: {rec.get('action') or ''}\n"
               f"Rascunho para {channel}: nada é enviado, disparado ou publicado sem aprovação da equipe.")
    from .intel_modules import brief_from
    brief = await create_brief(client_id, request=request, links=links, user_id=user_id, author=author, team=True,
                               prebuilt=brief_from(rec, consumer, channel))
    return {"kind": "briefing", "id": brief.get("id"), "already": False}
