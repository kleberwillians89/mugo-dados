# B2.6f — identidade do recurso editorial

Base ba5de06a5ae83cb5327ed1efd61027d56cefc835. Graphify architecture e SOURCE_COMMIT conferidos; dependências de Studio/Matrix/Projects confirmadas no código.

Escopo exclusivamente de segurança, sem alteração de UI, fluxo de trabalho, payload público, cálculo, prompt ou motor de IA. Nenhuma migration.

- Oito rotas de projeto (editar, excluir, gerar, listar/ler versões, restaurar, conversar e enviar ao Briefing) verificam tenant, ID e tipo efetivo do projeto antes de ler o conteúdo ou chamar o serviço. A consulta de autorização recupera somente id, client_id, kind. Tipo ou identidade incompatível: 404. Pesquisa já tinha a sua própria verificação de tipo. Não conceder o módulo Evento por meio de Planejamento.
- Consultas de versões mais recente, lista e detalhe filtram por tenant e projeto no banco, além de verificar o resultado. Detalhe também confere número. Resultado incompatível falha fechado. Chamadores de latest passam o tenant explicitamente; preservam numeração, deduplicação e histórico.
- Três rotas da Matriz (editar oportunidade, refinar, gerar conteúdo) passam a validar o ID da matriz pai na consulta da oportunidade. Tenant, ID e pai devem coincidir antes de ler conteúdo para IA, gravar ou invalidar a revisão. Remoção já verificava pai. Fluxos internos que chamam o serviço sem parâmetro de matriz não são alterados. A identidade do pai e tipo de projeto não são editáveis nas operações ordinárias; a verificação não constitui proteção transacional contra alteração privilegiada concorrente.
- Nenhuma nova rota é incluída na allowlist comercial. Aplicam-se as proteções às operações existentes; o piloto continua bloqueado para as rotas ainda não revisadas.

## Acervo editorial: próximo critério de autorização

> Revisão posterior aprovada: a proposta de exigir proveniência da criação do acervo foi substituída pela autorização por empresa, módulo e ação. Ver [B2.6g](independent-editorial-acervo.md). As ressalvas sobre fontes consultadas pela IA e informações explicitamente restritas permanecem.

A auditoria confirmou que documentos históricos, planos e matrizes podem conter resultados derivados de fontes amplas, mas não registram uma proveniência confiável por versão. Não deduzir origem manual de created_by, data, estado de aprovação ou ausência de vínculo. A existência do conteúdo na própria empresa não demonstra que o usuário atual está autorizado a todas as fontes que o originaram.

Para o piloto, registrar a proveniência na fronteira das criações autorizadas e da produção de novas versões, conservando o acervo e o caminho legado. Marcação deve ser controlada pelo servidor, vinculada a empresa, artefato e versão; alteração por fluxo não revisado não pode manter uma prova antiga como válida. Leitura de conteúdo histórico sem prova exige uma política explícita de liberação do acervo; não apagar, migrar, rotular retrospectivamente ou ocultar conteúdo de clientes atuais. Edição de documentos ligados a tarefas pode reabrir revisões (000178), portanto requer revisão da autorização indireta. Calendário, aprovação, IA e homologação autenticada permanecem pendentes. Este documento não autoriza mudança de esquema ou de funcionamento das páginas.

## Testes

Seis novos casos com handlers HTTP e consultas simuladas: 8 rotas de projeto e 3 de oportunidade, identidade incompatível antes de chamadas, identidade correta preservada, consultas de versão tenant-scoped e rejeição de resultados inconsistentes. A suíte completa do backend também é executada. Sem chamadas reais de IA, dados de clientes ou alteração de produção.
