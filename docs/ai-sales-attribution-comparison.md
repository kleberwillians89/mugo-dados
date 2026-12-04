# Comparação de atribuição de pedidos a IA

Leitura agregada em `GET /api/clients/{client_id}/sales-by-origin/ai-comparison?start=2026-01-01&end=2026-12-04`.
A consulta usa a autorização e o conjunto de pedidos do relatório de origem atual.
A janela explícita começa a partir de 01/01/2026 e tem até 366 dias. Se o limite
de leitura for alcançado, a resposta indica resultado parcial. Uma fonte
desconectada ou colunas de atribuição indisponíveis não retornam contagens zero.

Campos disponíveis para a comparação:

- Shopify: `origin_detail` preserva o `source_name` recebido na ingestão, e a
  projeção guarda UTM, domínio de referência e origem da classificação. O
  classificador reconhece só valores exatos. Não presume que um identificador
  numérico de app ou canal desconhecido represente um agente.
- Wake/FBITS: metadados e UTMs, origem e suborigem do pedido, canal e, como fallback,
  origem de contato projetada em `origin_detail`. Esse último campo também pode
  conter origem de contato sem proveniência suficiente para comprovação.
- GA4: fonte e mídia persistidas vinculadas por ID de transação, apenas nos
  pedidos que a atribuição atual já enriquece com GA4.

| Evidência | Regra aplicada |
|---|---|
| verified | Canal reconhecido registrado pelo Shopify no próprio pedido com proveniência de plataforma. |
| estimated | UTM ou referência de uma IA reconhecida, origem legada da Wake sem proveniência suficiente ou atribuição do GA4 vinculada pelo fluxo atual. |
| declared | Declaração explícita quando a projeção a identificar como tal. O importador atual não preenche esse marcador automaticamente. |
| unidentified | Sinais ausentes ou conflitantes. |

O tipo de tráfego é `organic`, `paid` ou `undetermined`. Um domínio de referência
por si só não distingue os tipos. Mídia paga só é indicada por fonte reconhecida
com mídia paga explícita. Isso não confirma que a conta tenha ChatGPT Ads nem
que a venda tenha sido causada exclusivamente pelo canal.

A resposta compara o canal atual com plataforma, tráfego e evidência propostos.
Cada ID do provedor conta uma vez. A resposta indica duplicatas e linhas sem ID
excluídas. Nenhum identificador de pedido é devolvido e nenhuma origem histórica
é recalculada ou escrita. O relatório existente continua com o mesmo contrato.
