# MCI — detectores v1, prévia interna

Complemento à #741. Nenhuma rota, job, chamada de IA, migration, criação de tarefa,
disparo, publicação ou alteração em produção. O núcleo usa observações fornecidas
por um adaptador backend confiável (ainda não conectado). Não há coleta automática
nem recomendação real entregue ao cliente nesta etapa.

## Regras iniciais, ajustáveis após homologação

Revisão de contexto operacional: ver [mci-operational-context.md](mci-operational-context.md). As janelas podem ser ajustadas por validação humana; recompra exige ciclo específico e mídia exige resultado compatível com o objetivo. Canais em aprendizagem não são comparados com histórico anterior.

| Detector | Janela local (São Paulo), dias completos | Critério |
|---|---|---|
| Pedidos reconhecidos Shopify ou Wake (FBITS) | 14 dias vs 14 anteriores | Pelo menos 20 pedidos na base anterior, variação de 25% e 5 pedidos; crescimento/queda |
| Recompra CRM + comércio | Janela e ciclo validados (sem padrão automático) | Pelo menos 5 compradores com 2 compras reconhecidas na janela e sem nova compra no ciclo validado; não é prova de churn ou consentimento |
| Conversões Meta ou Google | 7 dias vs 7 anteriores | Mesma campanha, evento, objetivo, BRL; >= R$100 em cada janela, >=10 conversões anteriores; zero observado ou custo >=30% maior com >=5 conversões recentes |

São hipóteses conservadoras, não verdades universais nem metas do cliente. Não
calcular ROAS, receita, causalidade, alocação de orçamento ou projeção de vendas.
Comparar apenas o mesmo recurso (loja/conta/campanha) e definição; nunca somar
Shopify com Wake ou Meta com Google. Uma fonte independente pode operar sem as
demais; recompra é cruzamento explícito e exige ambas as permissões. Um detector
CRM sem e-commerce precisará de outra definição baseada em eventos verificáveis.

## Contrato de observação

mci_detectors.Observation é interno: tenant, usuário, detector, provedor, recurso
opaco, definição, início/fim, instante da leitura, completude verificada, linhas
normalizadas. Não aceitar conteúdo do navegador. O adaptador deve revalidar
autorização, inclusive escopo por registro, e comprovar que leu todas as páginas,
sem truncamento ou mistura de recursos. Cada linha deve trazer client_id e
resource explícitos. O sinal fica indisponível se não houver cobertura ou
sincronização atual confirmada no inventário. O inventário sozinho não certifica
o dataset real. O contrato de complete=True depende de evidência externa ao
detector e não deve ser preenchido por conveniência.

- Pedidos: utilizar _is_recognized_order de shopify_reporting ou
  _counts_as_revenue de fbits_reporting, com situações de receita validadas
  da conexão Wake. Não usar bruto/receita como contagem; não inferir loja pelo
  tenant se múltiplas conexões ou dados antigos forem ambíguos.
- CRM: utilizar a identidade canônica do Customer 360; só pedidos reconhecidos
  e identidades verificadas, chaves opacas sem telefone/e-mail/nome; qualquer
  pedido sem identidade ou repetido impede a avaliação da coorte.
- Mídia: campaign_daily_stats e google_ads_daily_stats existentes. Confirmar
  conta, campanha, moeda, status e definição estável da conversão, inclusive
  quando não presentes nas tabelas diárias. Não transformar clicks em conversões.
  O status no último dia é histórico, não autorização nem prova de entrega atual.
- Datas: todos os dias explicitamente presentes nos comparativos, inclusive
  zeros certificados; não preencher lacunas a partir de ausência de linhas.
- A fonte sem cobertura integral, com falha, desatualizada, sem permissão ou
  com configuração ambígua não produz recomendação. no_signal é resultado
  do detector, não garantia de saúde. A ausência de observações também não
  indica normalidade. Estados internos distinguem falta de cobertura e dados
  inválidos; não divulgar detalhes de escopos negados.

## Integração com o núcleo

AuthorizedSnapshot.observations é opcional e mantém a compatibilidade do núcleo.
O motor escolhe a observação mais recente por detector/provedor/recurso; rejeita
conflito no mesmo instante, não usa uma observação antiga se a mais recente
falhou. IDs são estáveis por tipo de sinal e recurso; versão muda por janela,
fatos e contexto autorizado, não por nova leitura dos mesmos fatos. A evidência
verified_window significa validação das condições fornecidas pelo adaptador,
não homologação independente do provedor. Não retorna dados brutos ou IDs de
compradores; não prepara proposta ou autoriza execução. Dispensas usam ID
determinístico, respeitam tenant/usuário e severidade. Persistência de decisões
ainda não implementada. Alertas legados não foram alterados (inclusive WhatsApp
e tarefas automáticas preexistentes do monitor de mídia).

## Antes da conexão real

Validar segurança multi-tenant e desenvolver os adaptadores de leitura canônica,
provas de completude/escopo, ausência versus zero, moeda/evento e vínculo de
contas; validar com dados reais autorizados e calibrar limiares. Integrar à
interpretação contextual e ao componente existente após essas etapas. A PR
não altera Kanban, UI, autorização central nem #731.
