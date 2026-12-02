"""Motor de inteligência externa do MUGOVERSO.

Camada única entre a plataforma e os fornecedores de pesquisa pública (Brave, Tavily, SerpAPI,
Firecrawl e Apify). Não é uma segunda IA: só busca, normaliza e entrega evidência com fonte; quem
interpreta continua sendo o motor de IA existente (``ai_runtime``/``studio_llm``/``mugo_ia``).

Regras que valem para tudo aqui dentro:
  * nada é inventado: item sem URL HTTPS e título reais é descartado; campo ausente fica ``None``;
  * só termo público sai para o fornecedor (nome da marca, segmento, concorrentes, temas);
    pergunta crua, documento, métrica, cliente final ou dado pessoal nunca;
  * nenhuma chamada paga sai sem reserva de crédito aprovada (``budget``); limite desconhecido = bloqueado;
  * um fornecedor por vez, na ordem definida para a necessidade; o próximo só entra se o anterior falhar;
  * conteúdo externo é dado não confiável: entra no prompt marcado e neutralizado (``safety``);
  * tudo atrás de ``EXTERNAL_INTEL_ENGINE``: desligado, a plataforma segue exatamente como antes.
"""
from .models import (  # noqa: F401
    NEED_COMPETITORS,
    NEED_MARKET,
    NEED_NEWS,
    NEED_PAGE,
    NEED_REFERENCES,
    NEED_SOCIAL,
    NEED_TRENDS,
    NEEDS,
)
