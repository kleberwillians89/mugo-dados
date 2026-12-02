# Motor de inteligência externa — MUGOVERSO

Entrega em seis PRs. Este documento cresce a cada PR.

| PR | Conteúdo | Depende de | Migration | Status |
|----|----------|-----------|-----------|--------|
| 1 | Motor: adaptadores, roteamento, fallback, timeout, cache, dedup, ponte com a IA existente | — | não | pronto |
| 2 | Banco, RLS, reserva atômica de crédito, limites por empresa, histórico, agendamento | PR 1 | `000186_external_intel` | pronto |
| 3 | Clipping + Mugô IA | PR 2 | `000187_clipping_external_intel` | pronto |
| 4 | Mídia On, Social Media, Prospecção, E-commerce | PR 3 | `000188_intel_module_insights` | pronto |
| 5 | Dashboard, CRM, WhatsApp, E-mail, Calendário, LPs, Biblioteca | PR 4 | — | pronto |
| 6 | Painel do super admin e experiência gratuita | PR 2 | — | pronto |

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
| Apify | `APIFY_API_TOKEN` | `APIFY_TOKEN` | liberado por empresa na tabela |

⚠️ **Divergência encontrada:** Criadores, Prospecção e Radar leem `APIFY_TOKEN`, não `APIFY_API_TOKEN`.
O motor aceita os dois; os módulos atuais não foram mudados para não ligar gasto novo neles sem
autorização. Se a intenção é usar a mesma conta Apify nesses módulos, crie também `APIFY_TOKEN`.

Interruptores: `EXTERNAL_INTEL_ENGINE` (ligado; `off` desliga), `EXTERNAL_INTEL_PROVIDERS`, `EXTERNAL_INTEL_BUDGET`,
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

## IA da própria empresa também busca

- **Dossiê de mercado e concorrentes / benchmarking** (`web_research`): antes só com OpenAI; agora também com
  Claude (ferramenta de busca da Anthropic) e Gemini (busca do Google). Empresa com chave própria paga na conta dela; plataforma (OpenAI da
  Mugô) segue como antes.
- **Última reserva do motor**: se Brave/Tavily/SerpAPI falharem ou a franquia acabar, a IA da empresa busca —
  **só com chave própria** (Claude, OpenAI ou Gemini), nunca com a IA paga pela Mugô. Aparece em `intel_runs` como
  `claude_empresa`/`openai_empresa`/`gemini_empresa` e no Consumo de IA da empresa. `EXTERNAL_INTEL_TENANT_AI_FALLBACK=off` desliga.
- Gemini: o Google devolve links de redirecionamento; cada um é resolvido para a URL original (só o cabeçalho,
  sem baixar a página). Link que não resolve é descartado.
- Para o Claude buscar, a busca na web precisa estar permitida na organização da Anthropic da empresa
  (Console → Settings → Privacy/Web search). Se não estiver, a busca volta vazia e nada quebra.

## Segurança

- Sai para o fornecedor só termo público; consultas com e-mail, telefone ou CPF são recusadas antes da rede.
- Leitura de página só em URL HTTPS pública (bloqueia localhost, IP interno, porta fora do padrão).
- Item sem URL HTTPS ou sem título é descartado. Autor e data só quando o fornecedor informa —
  "há 2 dias" não vira data.
- Conteúdo externo vai para a IA dentro de `<dados_externos_nao_confiaveis>`, com padrões de prompt
  injection neutralizados (`safety.prompt_block`).
- Chaves só no backend; o diagnóstico (`GET /api/platform/intel/providers`) mostra o nome da variável, nunca o valor.

## Ativação (PR 1)

1. Merge e deploy normais. Só com o PR 1 (sem a migration), o motor usa o controle em memória e bloqueia quem não tem franquia em `INTEL_<FORNECEDOR>_MONTHLY_UNITS`.
2. Super admin: `GET /api/platform/intel/providers?live=true` — confirma chave e saldo de SerpAPI,
   Tavily, Firecrawl e Apify (consulta de conta, sem gastar busca). Brave não tem endpoint de saldo.
3. Para homologar só com o PR 1: `EXTERNAL_INTEL_BUDGET=memory` + `INTEL_<FORNECEDOR>_MONTHLY_UNITS` com a
   franquia real e `EXTERNAL_INTEL_ENGINE=on`. Sem a franquia, o fornecedor fica bloqueado.
4. Rollback: `EXTERNAL_INTEL_ENGINE=off` (volta ao Brave direto, como hoje).

## PR 2 — Banco e controle de consumo

Migration `supabase/migrations/20270201001400_000186_external_intel.sql` (idempotente; só cria tabelas `intel_*`
e funções novas; não altera nenhuma tabela existente).

| Tabela | Para quê | Quem lê |
|---|---|---|
| `intel_providers` | franquia, reserva (mín. 20%), saldo informado, renovação, frequência, permissão de guardar/compartilhar | backend |
| `intel_plan_limits` | limites por plano (`gratuito` já semeado com os limites iniciais) | backend |
| `intel_tenant_settings` | ligar/desligar por empresa, plano, limites próprios, teto mensal | empresa (RLS) e super admin |
| `intel_usage_ledger` | cada reserva/consumo por fornecedor, empresa, recurso e ciclo | backend |
| `intel_feature_usage` | uso dos limites da experiência gratuita | empresa (RLS) e super admin |
| `intel_runs` | histórico de requisições (fornecedores tentados, status, tempo) | backend |
| `intel_query_cache` | resultado de consulta pública reaproveitável entre empresas | backend |
| `intel_results` | referências guardadas por empresa (título, fonte, autor, datas, link) | empresa (RLS) e super admin |
| `intel_schedules` | agendamentos assíncronos por empresa/recurso | backend |

RPCs (só `service_role`):

- `intel_reserve` — trava a linha do fornecedor (`for update`) e só aprova se: fornecedor ligado, franquia
  conhecida, intervalo mínimo respeitado, consumo do ciclo + pedido ≤ franquia × (1 − reserva), saldo
  informado pelo fornecedor mantém a reserva, empresa ligada e dentro da parte justa
  (`utilizável ÷ empresas ativas`, limitada pelo teto individual). Reserva esquecida expira em 15 min.
- `intel_settle` — confirma o consumo real ou devolve a reserva.
- `intel_report_quota` — grava saldo/limite/renovação informados pelo fornecedor.
- `intel_claim_feature` — limite por empresa (semana ISO/mês no fuso de São Paulo), atômico.
- `intel_claim_due_schedules` — pega agendamentos vencidos sem disputa (`skip locked`).

Tokens do motor de IA continuam medidos à parte em `ai_usage_events` (não se misturam com créditos de busca).

**Cache entre empresas** só para fornecedor com `allow_persist` e `allow_cross_tenant` ligados (padrão:
desligados). Ligue apenas depois de conferir nos termos do fornecedor que guardar resultado é permitido.

**Job** `intel-quota-sync` (06:07 em SP) atualiza o saldo dos fornecedores. As chaves também precisam estar no
segredo `MUGO_JOBS_ENV` do GitHub, que é o ambiente dos jobs.

### Ativação (PR 2)

O motor vem **ligado** por padrão, mas não gasta nada até a tabela liberar cada fornecedor.

1. Aplicar a migration `000186_external_intel.sql` no Supabase.
2. Rodar `supabase/manual/external_intel_ativacao.sql`:
   - Brave com teto fixo de 1.000/mês (crédito grátis de US$ 5; acima disso a Brave cobra no cartão);
   - Tavily, SerpAPI e Firecrawl ligados com a franquia **informada pelo próprio fornecedor** (lida na primeira
     busca e pelo job diário; quando o fornecedor só informa saldo, o saldo vira o teto);
   - Apify ligado **só para a Mugô** (`allowed_client_ids`) até o plano pago.
3. Render: nenhuma variável nova obrigatória. As chaves já cadastradas bastam.
4. Rollback: `EXTERNAL_INTEL_ENGINE=off` no Render (volta ao Brave direto). Desligar um fornecedor:
   `enabled = false` na tabela.

## PR 3 — Clipping e Mugô IA

Migration `20270201001500_000187_clipping_external_intel.sql` (aditiva): `studio_clippings` ganha `author`,
`category`, `provider`, `recommended_action`, `deep_analysis`, `saved_reference_at`, `brief_id`; `news_articles`
ganha `author` e aceita os novos fornecedores. O código funciona antes e depois da migration (cai para os campos antigos).

**Coleta** (job diário `studio-clipping` e botão "Atualizar agora"): o RSS/Google Notícias grátis continua todo dia.
Por cima, a rodada ampliada do motor (até 5 consultas públicas: marca, concorrentes, mercado, tendências e
comportamento de consumo do segmento) roda **2x por semana por empresa** (`clipping_runs_per_week`). Notícias vão
pela SerpAPI (Google Notícias: veículo, autor e data); reserva Tavily/Brave.

**Cada notícia mostra**: título original, veículo, autor (quando houver), data de publicação (ou "sem data"), data
da coleta, link original, resumo da IA, por que importa, ação recomendada e categoria.

**Ações** (equipe Mugô): Ler original · Analisar com IA (Firecrawl lê o texto completo; limite
`recommendations_per_week` = 5) · Salvar referência (`references_per_week` = 10, vai para `intel_results`) ·
Gerar briefing (tela Briefing, com o link) · Virar pauta (encaminhar ao planejamento, como já existia).

**Mugô IA**: perguntas sobre notícias/imprensa usam a busca de notícias (SerpAPI) com o nome da marca — nunca a
pergunta crua.

## PR 4 — Mídia On, Social Media, Prospecção e E-commerce

Migration `20270201001600_000188_intel_module_insights.sql`: tabela `intel_insights` (recomendações por módulo,
RLS por empresa) e colunas de fonte/nota/justificativa em `prospecting_companies`.

Painel "Inteligência de mercado" em cada módulo (`IntelInsightsPanel`). Abre com a última recomendação guardada
(sem pesquisar). "Gerar/Atualizar" cruza o pacote de inteligência da marca (dados internos) com pesquisa pública
e o motor de IA existente escreve até 6 recomendações citando as fontes pelo número (URL nunca vem da IA).

| Módulo | Pesquisa | Vira rascunho em | Limite gratuito |
|---|---|---|---|
| Mídia On | concorrentes, criativos e palavras-chave do segmento | Briefing (não mexe em orçamento/campanha) | recomendações/semana |
| Social Media | tendências e conteúdo do segmento + Apify (só empresas liberadas: Mugô) | Calendário (rascunho) | recomendações/semana |
| Prospecção | empresas públicas do segmento/cidade pedidos | Oportunidades (sem duplicar; sem contato pessoal) | pesquisas manuais/mês |
| E-commerce | produtos em alta e lançamentos dos concorrentes | Briefing | análises de concorrentes/mês |

Correção junto: o salvamento manual da Prospecção quebrava sempre (chave de duplicidade com erro); agora usa a
mesma chave do fluxo novo (nome + cidade).
## PR 6 — Painel do super admin

Configurações → **Inteligência externa** (`/inteligencia-externa`, só platform_admin; API `/api/platform/intel/*`).

- **Fornecedores:** chave configurada (nome da variável, nunca o valor), ligado/desligado, franquia (configurada
  ou informada pelo fornecedor), uso do ciclo, saldo informado, renovação, último erro, intervalo mínimo
  (controle de frequência), reserva (mínimo 20%), empresas permitidas e permissão de guardar/compartilhar.
- **Empresas:** ligar/desligar, plano, consumo no ciclo por fornecedor, teto mensal e limites próprios.
- **Planos:** limites da experiência gratuita (e de outros planos) editáveis.
- **Histórico:** últimas requisições com fornecedores tentados; bloqueios e erros destacados.
- **Ler saldos agora:** consulta a conta de cada fornecedor sem gastar busca.

Experiência gratuita: toda empresa sem configuração própria (atuais e futuras) está no plano `gratuito`.
Quando a franquia acaba, as telas mostram o histórico e avisam que novas pesquisas estão temporariamente
indisponíveis.

## PR 5 — Demais módulos (sem nova pesquisa)

`GET /api/clients/{id}/intel/digest/{tela}` monta, só com o que já está guardado (`studio_clippings`,
`intel_insights`, `intel_results`), o bloco "Inteligência" de cada tela. Não chama fornecedor nem IA.

| Tela | O que aparece | Rascunho |
|---|---|---|
| Dashboard | principais recomendações (Mídia On, E-commerce, Social) + notícias relevantes | Briefing / Calendário |
| CRM (Origem das vendas) | oportunidades de prospecção e de e-commerce + mercado | Oportunidades / Briefing |
| WhatsApp | ofertas, coleções e pautas que viram mensagem | Briefing do canal (nada é disparado) |
| E-mail Marketing | ideias de e-mail | Briefing do canal (nada é enviado) |
| Calendário | pautas sugeridas (fora da Social Media) | Calendário (rascunho) |
| Landing Pages (Captação) | recomendações de LP/posicionamento + referências | Briefing de LP |
| Biblioteca | referências salvas pelo Clipping | — |

Sem nada coletado, o bloco não aparece.

## Testes

- `PYTHONPATH=server python3 -m unittest server.tests.test_external_intel server.tests.test_external_intel_store`
- `psql <banco vazio> -f server/tests/sql/external_intel.sql` (migration real, RLS, franquia, divisão justa, limites)
- `bash server/tests/sql/external_intel_concurrency.sh <conninfo>` (30 sessões simultâneas, franquia de 10 → exatamente 8)
- `psql <banco vazio> -f server/tests/sql/clipping_intel_187.sql` (migration do PR 3)
- `PYTHONPATH=server python3 -m unittest server.tests.test_clipping_intel` e `npx vitest run src/components/clipping`
- CI: `.github/workflows/external-intel-isolated.yml` roda os SQLs em PostgreSQL 17.
