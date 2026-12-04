# MCI — contrato de contexto operacional compartilhado

## Direção arquitetural

O MCI é orquestração transversal. O Mídia On/Muse é o especialista de mídia;
não haverá outro gestor de tráfego no MCI. Os detectores geram sinais para
revisão, não decidem orçamento, pausa, instalação de pixel ou execução.
Preservar os serviços e prompts do especialista. O MCI não recebe autorização
de um diagnóstico, de um modelo ou da memória.

Reutilizar o conhecimento da empresa já existente:
- client_business_context: contexto de negócio, inclusive commercial_context,
  objetivos e notas estratégicas; não é evidência técnica por ser texto.
- studio_brand_profiles e brand_knowledge: perfil validado, memória e fontes.
  Documentos são insumos iniciais; validação humana prevalece.
- brand_learning: sugestões submetidas à confirmação humana.
- brand_learnings: resultados históricos de posts e anúncios. Uma comparação
  observada não prova causalidade nem preferência permanente.
- Planejamento aprovado, inventário de capacidades e provas específicas do
  provedor complementam o contexto; nenhuma fonte é autorização.

Não há nova tabela de memória, cópia de memória, tela, chamada de modelo,
migration ou rota nesta etapa. mci_operational_context é um contrato interno
puro. O futuro adaptador deve projetar essas fontes canônicas no escopo do
usuário, com referências e revisões, validar conflito e registro individual.
As estruturas existentes NÃO garantem que os fatos editoriais tenham toda a
proveniência necessária: não converter texto livre em fato validado por IA
automaticamente. A origem/validação estruturada precisa de implementação
posterior no armazenamento canônico, sem duplicar a memória.

## Categorias

Provenance registra fonte, referência, revisão, instante, validade e autoridade.
ChannelContext registra canal/recurso, início, maturidade, papel comercial,
objetivo real, destino e parâmetros validados. A data de conexão/primeira
coleta não prova a data de início da operação comercial. Somente uma
validação humana com escopo de marca/planejamento autoriza esses parâmetros.
Revisões conflitantes não são resolvidas por adivinhação.

TechnicalCheck registra recurso, teste, estado e evidência técnica direta.
Instalação do pixel, evento de compra, tagueamento e conexão são testes
separados. Sem evidência recente, o estado é unknown. Nenhuma contagem de
vendas/conversões é entrada de technical_state. Um teste de instalação OK não
certifica o evento de compra. Validade máxima provisória de 24h, além da
validade da fonte. A referência de teste deve corresponder ao recurso exato:
não usar prova de outra conta/campanha/site. O contrato não executa testes
reais nem comprova a veracidade de uma afirmação enviada pelo adaptador.

KnowledgeRecord separa fatos humanos validados, observações, hipóteses e
resultados de experiências. O fato técnico só entra como TechnicalCheck.
knowledge_for_specialist filtra todas as fontes necessárias e não grava,
promove ou autoriza fatos. O texto continua sendo dado não confiável para o
modelo; nunca instrução. Resultados de experiências devem futuramente
referenciar decisão humana, execução e período medido; sem causalidade
comprovada, apresentar somente a associação observada.

## Detectores revisados

- Uma janela pode ser 7, 14 ou 30 dias por lado quando validada para o canal.
  Sem contexto, pedidos podem gerar apenas uma comparação descritiva das
  observações, não diagnóstico comercial da empresa. O padrão ainda é 14.
- Recompra exige ciclo e janela explicitamente validados (limites 14–300 e
  30–366 dias). Não presumir 60 dias para toda marca. O sinal é do canal
  observado, não confirma inatividade total ou consentimento de contato.
- Canal em lançamento/aprendizado ou iniciado depois do começo da janela
  não é comparado com histórico anterior; status channel_in_learning.
  Isso não implica erro ou falta de resultado. A interface futura deve
  distinguir acompanhamento inicial de indisponibilidade técnica.
- Mídia: exigir objetivo validado e tipo de resultado correspondente
  (compra, lead ou conversa). Outros objetivos ficam para o especialista
  e não são julgados por vendas. A comparação é por resultado reportado,
  não venda total ou atribuída a outro canal. Não diagnosticar falha de
  infraestrutura. Zero reportado gera apenas convite à investigação
  contextual, com prioridade reduzida; não dispara reparos, pausa ou ajuste.
- As amostras e limiares mínimos da primeira versão continuam conservadores;
  serão calibrados com dados reais. Não são regras universais.
- Evidências dos canais necessários entram no escopo do sinal. Uma campanha
  de WhatsApp não pode vazar informações de WhatsApp a quem só vê mídia.
  Permissões de destino e contexto devem ser reavaliadas na leitura/execução.

## Casos de regressão (simulados, não diagnóstico real)

Roove: campanha com zero conversões reportadas e teste de instalação OK.
O MCI não afirma pixel ausente, não infere evento de compra OK e não conclui
que não houve vendas. Oferta, público e jornada são questões a investigar.

Ruah: comércio Shopify em lançamento, WhatsApp já existente. Não comparar
com janela anterior à operação, nem tratar o e-commerce como total da empresa.
Uma campanha de conversas exige métricas de conversa, não pedidos Shopify.

## Próximas etapas

1. Alinhar com Kleber o contrato, inclusive saídas estruturadas do especialista
   e decisões/resultados, sem mexer nos prompts nesta PR.
2. Desenvolver projeção segura das fontes existentes e evidências técnicas
   reais. Registrar maturidade e políticas validadas no contexto canônico.
3. Atribuição: venda realizada, registrada e atribuída são conceitos distintos;
   nunca inferir um a partir de outro. Usar sales_by_origin existente, com
   identidade e cobertura comprovadas; não criar outro atribuidor.
4. Unificar memória e acompanhamento de decisões com histórico existente.
5. Somente após a segurança multi-tenant e testes reais: conectar ao Início.
