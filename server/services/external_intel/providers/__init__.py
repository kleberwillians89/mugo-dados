"""Registro dos adaptadores. Instancia só os fornecedores habilitados e com chave."""
from __future__ import annotations

from typing import Dict, Optional, Type

from .. import config
from .apify import ApifyProvider
from .base import Provider
from .brave import BraveProvider
from .firecrawl import FirecrawlProvider
from .serpapi import SerpApiProvider
from .tavily import TavilyProvider

CLASSES: Dict[str, Type[Provider]] = {
    "brave": BraveProvider,
    "tavily": TavilyProvider,
    "serpapi": SerpApiProvider,
    "firecrawl": FirecrawlProvider,
    "apify": ApifyProvider,
}

_override: Optional[Dict[str, Provider]] = None


def set_override(providers: Optional[Dict[str, Provider]]) -> None:
    """Para testes: substitui o registro inteiro."""
    global _override
    _override = providers


def build(name: str, *, require_enabled: bool = True) -> Optional[Provider]:
    if _override is not None:
        return _override.get(name)
    if require_enabled and name not in config.enabled_providers():
        return None
    key = config.credential(name)
    cls = CLASSES.get(name)
    return cls(key) if key and cls else None


def active() -> Dict[str, Provider]:
    if _override is not None:
        return dict(_override)
    return {name: p for name in config.enabled_providers() if (p := build(name))}
