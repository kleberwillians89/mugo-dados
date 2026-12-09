# Integração da evidência final à inteligência existente

Base d9cbf3ac020e462ebe46deada3aad48133d8b73e (#900). Graphify architecture aprovado, SOURCE_COMMIT conferido, dependências verificadas. Migration 000226 aplicada e conferida em produção com autorização; a tabela estava vazia após aplicação. Não há backfill nem nova migration nesta entrega.

## Autoridade e consumidores

Perfil da Marca, Contexto Estratégico e conhecimento corrigido/validado manualmente continuam soberanos. Biblioteca é referência; aprovação final é evidência editorial complementar; pedido de ajuste não é peça aprovada; desempenho informa eficácia e não valida posicionamento. Não interpretar preços, promoções ou condições antigas como atuais. Não modificar o fluxo de confirmação humana, a memória histórica, o perfil salvo ou o contexto salvo.

Substitui a inferência por status de peça em studio_intelligence.approval_learnings, brand_signals.usage_signals e studio_brand_brain._validations. Reutiliza a captura versionada existente, com tenant e revisão, autoridade autenticada ou delegada, data, status não invalidado, deduplicação por peça e projeção restrita de texto. Não transmite identidade do aprovador, tokens, URL da arte ou instruções internas. Texto livre passa pelo filtro pessoal existente (não é garantia geral de anonimização). Planejamento de Matriz e Calendário tem seção própria e não é contado como peça aprovada. Consulta limitada a 24 decisões de peças e até dois registros de cada tipo de planejamento. Compara snapshots e reconsulta registros para reduzir risco de mudança concorrente; não é transação única até a geração. Sem fallback a status históricos quando a fonte falha ou não existe evidência.

A seção de aprovações não fica no cache compartilhado do pacote de inteligência: cada nova montagem lê as decisões vigentes. Outros campos mantêm o cache existente. Regras explícitas nos prompts de governança e aprendizado. Comentários, reescritas, WhatsApp e desempenho permanecem fontes contextuais nos consumidores existentes; não são evidência de aprovação. Não introduz chamadas LLM, cron, alteração de franquia, cobrança, novas telas ou novas permissões. As chamadas existentes e os custos de tokens continuam sujeitos aos mecanismos existentes; não é garantia de consumo igual em cada execução.

## Escopo e próximos passos

Somente o caminho de inteligência legado, operado pela agência, já autorizado pelos consumidores existentes. A nova fonte verifica tenant da requisição quando presente, configuração de operação e piloto antes de consultar e revalida configuração após leitura. Configuração ausente mantém o legado; configuração inválida/inacessível, tenant independente ou selecionado para piloto não recebe a nova fonte. Não cria autorização de módulo ou direito individual para o modelo independente. O escopo mais amplo de dados dos consumidores legados permanece como antes; não é revisão de todas as fontes da IA, nem certificação de privacidade universal. Ainda é necessário concluir o escopo individual e o controle de consumo para o piloto, revisar sugestões/memória históricas sem apagar dados e homologar uma decisão real com sua leitura pelos consumidores. Nenhuma aprovação, dado, configuração de produção ou operação de IA real alterados nesta entrega.

## Testes

Seis novos testes unitários da integração: projeção e isolamento, rejeição de evidência inválida e separação de ajustes, bloqueio independente, mudança de escopo/falha, cache sem aprovação obsoleta e consumidores sem inferência de status. Regressão dos testes de Matriz/Calendário e do fluxo de aprendizado existente. Suíte backend 4051 executados, 4050 aprovados, 1 ignorado; 22 testes pytest de marca que aprende aprovados. Sem frontend modificado.
