# Dashboard Gerencial — carteira, rentabilidade e escopo

## Especificação aprovada em 10/12/2026

A gestão da organização mede a relação econômica e comercial da agência com
cada cliente. Não reproduz os dashboards operacionais individuais, nem
cria score de performance do cliente. O gestor decide se o contrato é
rentável, se a equipe está dimensionada, se a produção extrapola o escopo
e se o volume de refações sinaliza desgaste da relação.

- Consolidado mensal e comparação da carteira, com seleção de uma empresa
  para os boxes individuais; suportar dezenas de empresas sem multiplicar
  dashboards. Link para o dashboard operacional apenas se houver autorização
  operacional independente.
- Fee mensal, custo alocado de equipe, outros custos diretos, resultado
  direto e margem. Reutilizar competência mensal, alocações explícitas,
  FTE e histórico da #922. Não inferir dedicação a partir de acesso.
  Dados ausentes não são zero; não divulgar dados financeiros a quem não
  tiver autorização financeira expressa, inclusive administradores globais.
- Quantidade de pessoas, dedicação proporcional e custo por departamento
  quando a informação estiver disponível de forma autorizada. FTE é
  equivalente de dedicação, não contagem de funcionários.
- Investimento do cliente em mídia no período. Separado de fee e custo da
  agência. Reutilizar fontes de mídia existentes, respeitar moeda e
  cobertura; não somar moedas incompatíveis nem estimar gasto ausente.
- Escopo mensal opcional, configurado administrativamente, com competência
  histórica. Comparar trabalhos executados contra contratados quando houver
  um limite definido; não inferir escopo por histórico ou tarefas abertas.
- Trabalhos executados: unidades de trabalho concluídas no período, sem
  duplicar a peça e o cartão que a acompanha. Antes de substituir o
  indicador anterior, validar quais tipos de entregáveis representam uma
  unidade de trabalho, como tratar tarefas auxiliares e reaberturas.
- **Refações solicitadas pelo cliente**: contar o total de rodadas de pedidos
  de alteração de cliente no mês, e não o número de peças distintas.
  Cinco rodadas reais da mesma peça = cinco. Não contar refações internas,
  comentários, movimentos manuais ou simples edições. Não duplicar
  registros espelhados entre aprovação, calendário e Kanban. Verificar
  origem/ator e rastreabilidade em cada fluxo; quando não houver evidência
  confiável de equivalência ou autoria, indicar cobertura limitada.
  Validar explicitamente os eventos de links de aprovação, revisão final
  e de tarefas independentes, incluindo reenvio/idempotência.
- Não incluir alcance, engajamento, conversão, tarefas abertas, atrasos,
  aprovação interna ou outras métricas de gestão operacional no novo
  Dashboard Gerencial. As respectivas telas e serviços permanecem intactos.

## Navegação

Um seletor único apresenta somente os contextos recebidos do backend,
em grupos de organizações e empresas, preservando o seletor atual dos
usuários que não possuem contexto gerencial. Organização não é tenant
operacional; não altera a empresa ativa por inferência. A barra lateral
gerencial apresenta Dashboard e Configurações (Empresas e Cadastro);
Cadastro somente para administradores. Troca para uma empresa passa pelo
controle operacional já existente. O frontend nunca concede acesso.

## Entregas e dependências

Esta PR entrega a navegação e a entrada autorizada no dashboard individual.
Mantém o dashboard de tarefas anterior até a substituição por métricas
gerenciais validadas, sem representar tarefa concluída como trabalho
executado ou somar os eventos de alterações antigos como pedidos de
refação. A #922 continua draft e separada da publicação em produção.
A integração deverá preservar as restrições de acesso financeiro, a
privacidade, o histórico, a concorrência e as regras de dados ausentes.
Não habilitar flags financeiras ou operacionais sem o aceite correspondente.
