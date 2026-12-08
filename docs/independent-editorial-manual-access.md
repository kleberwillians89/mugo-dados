# B2.6e — autorização das criações manuais existentes

Escopo: apenas autorização, sem alterar páginas, editor, payloads, motores de IA, persistência funcional, fluxos ou aprovação. Base e689317e156896b0a602a7543b6f9f3043e877ff; Graphify architecture aprovado, SOURCE_COMMIT conferido, dependências de Studio e commercial_access confirmadas no código.

Dois POSTs existentes recebem autorização comercial exata:

- /api/clients/{client_id}/studio/documents: social_media contratado + social_media.view/edit. O serviço create_document continua criando manualmente o documento, com tenant e autor do servidor; sem Briefing, Planejamento ou IA.
- /api/clients/{client_id}/studio/projects/{kind}: planning contratado + tasks.view/edit, exclusivamente kind=planejamento no piloto local. A guarda adicional usa método/path/handler e path_params efetivos, não um prefixo. O guard legado _brief_team_only ligava a criação a tasks.approve, cuja delegação exige Social Media; a exceção local específica revalida contrato e vínculo frescos para a criação manual, sem conceder papel Mugô, tasks.approve ou outras rotas. O serviço create_project permanece intacto. Não conceder Evento automaticamente: o catálogo atual só define planning; a modalidade evento usa a mesma rota e tem dependências distintas. Legado e equipe interna preservam autorização anterior.

Ambos os serviços criam registros a partir dos dados informados pelo usuário, sem consultar documentos históricos, Briefings, relatórios ou consumir IA. A autorização canônica precede a persistência. A rechecagem de Planejamento não é uma garantia transacional contra revogação simultânea. Nenhum módulo ou código de permissão novo, nenhuma migration.

**Bloqueios para homologação editorial completa**:
- Redação: list/get devolvem conteúdo de registros preexistentes sem marca confiável das fontes usadas. Não liberar histórico automaticamente. PATCH pode acionar trigger 000178 para reabrir revisão de tarefa; autorização indireta precisa ser revisada.
- Matriz: leituras incluem estratégia gerada, oportunidades, eventos de aprovação e vínculos; alterações podem reabrir revisão e refletir no Calendário. Não autorizar somente pelo prefixo.
- Calendário: criação tem guarda de equipe, leitura do cliente oculta rascunhos, edição do cliente tem efeitos de aprovação, tarefas e mensagens. A identidade local não deve virar identidade Mugô. Revisar direitos específicos de operação, sem alterar os fluxos atuais.
- Planejamento: listagens retornam planos, chat e pesquisa histórica; atualizações/remoções aceitam ID de projeto e precisam verificar tipo/tenant, além dos efeitos de versão e dependências. Não liberar pela rota genérica. Evento requer definição de enquadramento comercial.
- IA: o contexto amplo atual pode ler fontes não contratadas; #869 fornece contexto mínimo autorizado, mas não está ligado aos motores. Revisar escopo e franquia antes de autorizar geração; não modificar comandos editoriais.
- As duas autorizações de criação são parciais; não tornam Redação ou Planejamento operacionais de ponta a ponta no piloto. Não liberar navegação nem ativar empresas. Nenhuma migração de conteúdo existente, nenhum acesso a dados reais. #846 e homologação autenticada permanecem pendentes.

Testes HTTP sintéticos com middleware real e os serviços manuais existentes, persistência/identidade simuladas: sete novos casos (criação independente sem Briefing, separação dos produtos, direitos view/edit, ausência/inatividade, tenant alheio, configuração indisponível, Evento, operações não revisadas, legado e revogação no segundo check). Nenhuma chamada paga ou serviço externo. Suíte completa do backend antes de publicar.
