# Motor de inteligência externa — MUGOVERSO

Entrega em seis PRs. Este documento cresce a cada PR.

| PR | Conteúdo | Depende de | Migration | Status |
|----|----------|-----------|-----------|--------|
| 1 | Motor: adaptadores, roteamento, fallback, timeout, cache, dedup, ponte com a IA existente | — | não | este PR |
| 2 | Banco, RLS, reserva atômica de crédito, limites por empresa, histórico, agendamento | PR 1 | `000186_external_intel` | próximo |
| 3 | Clipping + Mugô IA | PR 2 | — | a fazer |
| 4 | Mídia On, Social Media, Prospecção, E-commerce | PR 3 | — | a fazer |
| 5 | Dashboard, CRM, WhatsApp, E-mail, Calendário, LPs, Biblioteca | PR 4 | — | a fazer |
| 6 | Painel do super admin e experiência gratuita | PR 2 | — | a fazer |

## Auditoria (o que já existia e foi reaproveitado)

- `services/external_research.py` — contrato `ExternalResearchProvider` consumido pelo snapshot de
  inteligência (`intelligence.calculate_intelligence_snapshot`), pela pesquisa do chat da Mugô IA
  (`mugo_ia_web`) e por Projetos. **O motor entra por aqui**, sem mudar esses consumidores.
- `services/external_research_brave.py` — adaptador Brave direto. Continua sendo o caminho quando o
  motor está desligado (comportamento atual preservado).
- `services/web_research.py` / `market_research.py` — pesquisa via ferramenta `web_search` da OpenAI,
  dentro do motor de IA do Danilo. Não foi substituída; consome tokens de IA (já medidos em
  `ai_usage_events`), não créditos dos fornecedores de busca.
- `services/news_engine.py` + `studio_clipping.py` — Clipping atual (RSS/Google Notícias grátis),
  catálogo público `news_articles` e análise por empresa em `studio_clippings`. Reaproveitado no PR 3.
- `services/creators_providers.py`, `routes/prospecting.py`, `routes/radar.py` — já usam Apify com
  `APIFY_TOKEN` e orçamento próprio. **Não foram alterados.**

## Variáveis de ambiente (Render, serviço `mugo-dados`)

| Fornecedor | Nome esperado | Alias aceito | Observação |
|---|---|---|---|
| Brave | `BRAVE_SEARCH_API_KEY` | `BRAVE_API_KEY` | já existente |
| Tavily | `TAVILY_API_KEY` | — | |
| SerpAPI | `SERPAPI_API_KEY` | `SERPAPI_KEY` | |
| Firecrawl | `FIRECRAWL_API_KEY` | — | |
| Apify | `APIFY_API_TOKEN` | `APIFY_TOKEN` | opt-in no motor |

⚠️ **Divergência encontrada:** Criadores, Prospecção e Radar leem `APIFY_TOKEN`, não `APIFY_API_TOKEN`.
O motor aceita os dois; os módulos atuais não foram mudados para não ligar gasto novo neles sem
autorização. Se a intenção é usar a mesma conta Apify nesses módulos, crie também `APIFY_TOKEN`.

Interruptores: `EXTERNAL_INTEL_ENGINE` (off), `EXTERNAL_INTEL_PROVIDERS`, `EXTERNAL_INTEL_BUDGET`,
`EXTERNAL_INTEL_ROUTE_<NECESSIDADE>` (ex.: `EXTERNAL_INTEL_ROUTE_NEWS=tavily,serpapi`).

## Como o motor decide

| Necessidade | Ordem | Por quê |
|---|---|---|
| `news` | SerpAPI → Tavily → Brave | Google Notícias traz veículo, autor e data |
| `market`, `references` | Brave → Tavily → SerpAPI | busca web barata primeiro |
| `trends`, `competitors` | Brave → SerpAPI → Tavily | |
| `page` (ler uma URL) | Firecrawl → Tavily extract | texto principal, sem crawl |
| `social` | Apify (opt-in) | custo por execução |

- **Um fornecedor por vez.** O seguinte só é chamado se o anterior falhar (erro, timeout, sem crédito).
  Resultado vazio é resposta válida e não dispara o próximo.
- **Timeout** por fornecedor e prazo total por busca (25 s padrão).
- **Circuito**: chave inválida pausa o fornecedor 30 min; sem cota 6 h; limite por segundo 1 min; erro 5xx 2 min.
- **Cache** por consulta pública normalizada (3 h notícias, 24 h mercado, 7 dias páginas) e chamada única
  para requisições simultâneas iguais. Mesma consulta pública → mesmo resultado para qualquer empresa.
- **Deduplicação** por URL canônica (sem www/utm/fragmento) e por título.
- **Crédito**: reserva antes da chamada; limite desconhecido bloqueia; 20% da franquia nunca é usado;
  erro HTTP devolve a reserva; timeout conta como consumido (pode ter sido cobrado).

## Segurança

- Sai para o fornecedor só termo público; consultas com e-mail, telefone ou CPF são recusadas antes da rede.
- Leitura de página só em URL HTTPS pública (bloqueia localhost, IP interno, porta fora do padrão).
- Item sem URL HTTPS ou sem título é descartado. Autor e data só quando o fornecedor informa —
  "há 2 dias" não vira data.
- Conteúdo externo vai para a IA dentro de `<dados_externos_nao_confiaveis>`, com padrões de prompt
  injection neutralizados (`safety.prompt_block`).
- Chaves só no backend; o diagnóstico (`GET /api/platform/intel/providers`) mostra o nome da variável, nunca o valor.

## Ativação (PR 1)

1. Merge e deploy normais. Com `EXTERNAL_INTEL_ENGINE` ausente/off nada muda.
2. Super admin: `GET /api/platform/intel/providers?live=true` — confirma chave e saldo de SerpAPI,
   Tavily, Firecrawl e Apify (consulta de conta, sem gastar busca). Brave não tem endpoint de saldo.
3. Para homologar no PR 1: `EXTERNAL_INTEL_BUDGET=memory` + `INTEL_<FORNECEDOR>_MONTHLY_UNITS` com a
   franquia real e `EXTERNAL_INTEL_ENGINE=on`. Sem a franquia, o fornecedor fica bloqueado.
4. Rollback: `EXTERNAL_INTEL_ENGINE=off` (volta ao Brave direto, como hoje).

## Testes

`PYTHONPATH=server python3 -m unittest server.tests.test_external_intel`
