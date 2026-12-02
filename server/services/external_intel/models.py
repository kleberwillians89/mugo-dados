"""Formato único de resultado externo e necessidades de pesquisa."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .safety import clean_text, parse_date, safe_https_url

NEED_NEWS = "news"                # notícias recentes (Clipping)
NEED_MARKET = "market"            # mercado, setor, comportamento de consumo
NEED_TRENDS = "trends"            # tendências do momento
NEED_COMPETITORS = "competitors"  # o que concorrentes estão comunicando
NEED_REFERENCES = "references"    # referências de campanha/conteúdo
NEED_PAGE = "page"                # leitura do texto de uma URL pública já conhecida
NEED_SOCIAL = "social"            # sinais públicos de redes (Apify, opt-in)
NEEDS = (NEED_NEWS, NEED_MARKET, NEED_TRENDS, NEED_COMPETITORS, NEED_REFERENCES, NEED_PAGE, NEED_SOCIAL)


@dataclass(frozen=True)
class IntelQuery:
    need: str
    query: str = ""                 # termos públicos já montados pelo chamador
    url: Optional[str] = None       # só para NEED_PAGE
    client_id: Optional[str] = None
    feature: str = "intel"          # quem consome (clipping, mugo_ia, prospeccao...)
    max_results: int = 8
    freshness_days: Optional[int] = None
    country: str = "BR"
    lang: str = "pt"
    extra: Dict[str, Any] = field(default_factory=dict)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_item(*, title: Any, url: Any, provider: str, need: str, source_name: Any = None, author: Any = None,
              published_at: Any = None, snippet: Any = None, content: Any = None,
              collected_at: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Item auditável ou ``None``. Nunca completa campo que o fornecedor não trouxe."""
    safe_url = safe_https_url(url)
    clean_title = clean_text(title, 300)
    if not safe_url or not clean_title:
        return None
    from urllib.parse import urlsplit
    host = (urlsplit(safe_url).hostname or "").removeprefix("www.")
    return {
        "title": clean_title,
        "url": safe_url,
        "source_name": clean_text(source_name, 120) or host or None,
        "author": clean_text(author, 160) or None,
        "published_at": parse_date(published_at),
        "collected_at": collected_at or now_iso(),
        "snippet": clean_text(snippet, 600) or None,
        "content": clean_text(content, 6000) or None,
        "provider": provider,
        "need": need,
    }


def compact(items: List[Optional[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    return [i for i in items if i]
