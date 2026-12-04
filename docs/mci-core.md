# Motor Central de Inteligência — núcleo v1 (prévia interna)

## Produto
Mais inteligência, menos interface. O motor identifica o que deveria ser feito;
o Kanban organiza aquilo que foi decidido fazer. Não é um módulo novo, outro
chatbot, outro gerenciador de campanhas nem um sistema paralelo de autorização.

## Fases
1. Núcleo determinístico de prévia interna: contratos, evidências, classificação,
   validade, prioridade e deduplicação. Reutilizar sinais do monitor existente.
2. Integrar detecção por fonte com cobertura e qualidade suficientes, começando
   pelo monitor existente. Separar falha de coleta de ausência de atividade.
3. Interpretação com Contexto da Marca e metas validados por humanos, usando
   BYOK e limites existentes; acionar modelo apenas por alteração material ou
   demanda. Armazenar contexto e decisão estruturados, não treinar outro modelo.
4. Integrar ao componente existente Recomendações e alertas no Início e à Mugô IA,
   sem menu adicional. Exibir até três prioritárias; preservar alertas/pendências.
5. Preparar propostas nos módulos existentes; somente decisão explícita cria
   tarefa ou autoriza execução, via fluxo vigente. Mídia On usará aprovação
   versionada; nenhuma recomendação significa autorização.
6. Persistir histórico de decisões, alterações, resultados e medidas, com
   retenção e escopo definidos; reavaliar validade em mudanças relevantes.

## Entrega v1
services.mci_core.preview recebe um AuthorizedSnapshot criado exclusivamente
por um consumidor backend confiável. Não há endpoint, job, migration, cache,
leitura de produção, IA, publicação, disparo ou tarefa nesta PR. O módulo é
puro; não conecta ao Início ainda. O objeto não é uma autorização. A PR #724
é inventário, não grant. A fonte brand_context é referência estratégica quando
existe e o usuário pode consultá-la; a versão é um campo opcional, não uma
certificação de leitura nem interpretação. Sem contexto verificado não afirmar
alinhamento estratégico. A primeira versão não produz campanha pronta.

O futuro adaptador deve usar o inventário v1 no escopo exato de usuário,
empresa e período; obter avisos ativos já autorizados individualmente, incluindo
restrições de registros e permissões de destino; usar última observação real
(last_seen_at), não primeira observação; carregar dispensas do próprio usuário.
Não chamar for_user como única guarda, pois a implementação atual tem escopo
por papel e não verifica todas as permissões granulares. Não usar dados
fornecidos pelo browser, cache entre usuários, service_role sem escopo ou
inferência de permissões por papel. Conectar só após revisão multi-tenant
e testes autenticados. A geração agendada precisará de identidade de serviço
específica, projeção por usuário e revalidação na leitura; não inventar usuário.

## Contrato
- Empresa explícita, principal explícito, versão do inventário e instante
  de verificação; fonte comercialmente disponível e visível, destino autorizado.
- Cada item: identidade estável por tenant/sinal, tipo (alert/pending/
  recommendation), estado suggested, prioridade, severidade, evidência,
  observação, validade, versão do contexto quando fornecida e ação review.
- ID deduplica; versão distingue revisão dos fatos e contexto autorizado,
  sem mudar só pela renovação de last_seen_at; prioridade
  conservadora derivada do detector existente. Sem promessa de impacto financeiro.
- Evidência signal_only: o motor reutiliza sinal existente, não certifica
  cobertura ou causalidade. Exige observação de dados para recomendação e
  pendências; alerta operacional explícito pode existir sem métricas.
- Não expõe mensagens brutas, contatos, valores, payload de ações ou envio.
  A referência interna do sinal não deve ser enviada ao cliente sem autorização.
- A aprovação exige o executor real; a saída tem execution=not_authorized e
  proposal=null. Nenhuma chamada externa, escrita ou mudança de tarefa.
- Notificação observada há 2h ou mais, resolvida ou futura é descartada.
  Inventário com mais de 2h é unavailable (não zero). Limite de 2h segue a
  cadência de 1h do detector atual; provisório, não política final de segurança.
  Na integração real, verificar autorização a cada acesso e antes de executar.
- Fontes independentes. Estado desconhecido não equivale a zero; ausência de
  sugestões não significa empresa saudável. Dispensar por usuário/empresa e
  severidade, seguindo regra existente: volta se piorar.
- Prévia vazia não representa ausência de problemas. Um adapter deverá
  distinguir leitura parcial/indisponível e sinalizar fontes não avaliadas.
  A regra existente resolve avisos quando há erro de leitura tratado como vazio;
  corrigir antes de utilizar esse resultado como evidência de normalidade.

## Kanban
Reaproveitar o WorkKanban existente; começar recolhido no Início e demais
telas de operação já cobertas (respeitar preferência por usuário). Incluir
Mugô IA, Biblioteca e Valor do Cliente entre as telas operacionais cobertas.
Não mudar Dashboard, Configurações, páginas públicas, páginas com quadro
dedicado, permissões ou endpoints. A recomendação nunca gera tarefa automática.
A integração com o Início será posterior; nesta etapa só ajuste da faixa.

## Aceite desta PR
Testes determinísticos por tenant e usuário, fontes independentes, sem edição
necessária para recomendar, indisponibilidade, validade, deduplicação,
dispensa por pessoa, ordenação e escopo. Testar preferência do Kanban e
regressão de tela dedicada. Revisar autorização definitiva, dados reais,
cobertura e integração visual antes de habilitar o motor.
