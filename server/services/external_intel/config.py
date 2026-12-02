"""Variáveis de ambiente do motor de inteligência externa (somente backend/Render).

Nomes oficiais (Render) e aliases aceitos para não quebrar o que já existe:

  Brave      BRAVE_SEARCH_API_KEY        (alias: BRAVE_API_KEY)
  Tavily     TAVILY_API_KEY
  SerpAPI    SERPAPI_API_KEY             (alias: SERPAPI_KEY)
  Firecrawl  FIRECRAWL_API_KEY
  Apify      APIFY_API_TOKEN             (alias: APIFY_TOKEN, já usado por Criadores e Prospecção)

Interruptores:
  EXTERNAL_INTEL_ENGINE=off               desliga o motor (padrão: ligado; volta ao Brave direto).
  EXTERNAL_INTEL_PROVIDERS=brave,tavily   restringe fornecedores (padrão: todos os que têm chave).
  EXTERNAL_INTEL_BUDGET=supabase|memory   controle de consumo (padrão: supabase, migration 000186).
  INTEL_<FORNECEDOR>_MONTHLY_UNITS=N      franquia mensal (só usada pelo controle em memória).

Nenhum valor aqui é exposto ao frontend (não use ``VITE_*``).
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional, Tuple

PROVIDERS: Tuple[str, ...] = ("brave", "tavily", "serpapi", "firecrawl", "apify")

ENV_KEYS: Dict[str, Tuple[str, ...]] = {
    "brave": ("BRAVE_SEARCH_API_KEY", "BRAVE_API_KEY"),
    "tavily": ("TAVILY_API_KEY",),
    "serpapi": ("SERPAPI_API_KEY", "SERPAPI_KEY"),
    "firecrawl": ("FIRECRAWL_API_KEY",),
    "apify": ("APIFY_API_TOKEN", "APIFY_TOKEN"),
}

# Nenhum fornecedor fica de fora por ambiente: quem decide quem usa é a tabela intel_providers
# (enabled, franquia e allowed_client_ids — ex.: Apify só na Mugô até o plano pago).
OPT_IN_ONLY: set = set()

_ON = {"1", "on", "true", "yes", "sim"}


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def engine_enabled() -> bool:
    """Ligado por padrão; ``EXTERNAL_INTEL_ENGINE=off`` desliga tudo (rollback sem deploy de código).

    Ligado não gasta nada sozinho: cada fornecedor só é chamado com ``enabled`` e franquia na tabela."""
    return _env("EXTERNAL_INTEL_ENGINE").lower() not in {"0", "off", "false", "no", "nao", "não"}


def tenant_ai_fallback() -> bool:
    """IA da empresa (chave própria) busca quando os fornecedores de pesquisa não puderam. ``off`` desliga."""
    return _env("EXTERNAL_INTEL_TENANT_AI_FALLBACK").lower() not in {"0", "off", "false", "no", "nao", "não"}


def credential(provider: str) -> Optional[str]:
    for name in ENV_KEYS.get(provider, ()):
        value = _env(name)
        if value:
            return value
    return None


def credential_source(provider: str) -> Optional[str]:
    """Nome da variável que forneceu a chave (para o painel; nunca o valor)."""
    for name in ENV_KEYS.get(provider, ()):
        if _env(name):
            return name
    return None


def enabled_providers() -> List[str]:
    raw = _env("EXTERNAL_INTEL_PROVIDERS")
    if raw:
        wanted = [p.strip().lower() for p in raw.split(",") if p.strip()]
        return [p for p in PROVIDERS if p in wanted and credential(p)]
    return [p for p in PROVIDERS if p not in OPT_IN_ONLY and credential(p)]


def budget_backend() -> str:
    value = _env("EXTERNAL_INTEL_BUDGET").lower()
    return value if value in {"supabase", "memory"} else "supabase"


def monthly_units(provider: str) -> Optional[int]:
    raw = _env(f"INTEL_{provider.upper()}_MONTHLY_UNITS")
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value >= 0 else None


def int_env(name: str, default: int, *, minimum: int = 0, maximum: int = 10**9) -> int:
    try:
        value = int(_env(name) or default)
    except ValueError:
        value = default
    return max(minimum, min(maximum, value))


def describe() -> Dict[str, Dict[str, object]]:
    """Diagnóstico sem segredos: qual variável existe para cada fornecedor e se está habilitado."""
    active = set(enabled_providers())
    return {
        p: {
            "configured": bool(credential(p)),
            "env": credential_source(p),
            "expected_env": ENV_KEYS[p][0],
            "enabled": p in active,
            "opt_in_only": p in OPT_IN_ONLY,
        }
        for p in PROVIDERS
    }
