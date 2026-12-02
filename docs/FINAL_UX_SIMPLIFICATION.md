# Simplificação final de UX

Base: `main` em `4283d6e`. Escopo restrito a frontend; nenhuma migration ou mudança de contrato, permissão ou regra de aprovação.

- Briefing reutiliza o prazo existente e conserva responsável/prazo no encaminhamento seguinte. Os campos continuam editáveis.
- Kanban concentra a criação no cabeçalho e mantém o departamento filtrado no formulário. Busca sem resultado oferece limpeza dos filtros locais.
- Redação permite repetir o salvamento pendente sem reeditar o texto; seu atalho abre o Calendário diretamente.
- Encaminhamento Social Media mostra carregamento, falha e ausência de matrizes separadamente. A única matriz ativa vem selecionada; a confirmação e a operação idempotente existentes continuam obrigatórias.
- Matriz não apresenta ausência de conteúdo enquanto há erro. Falhas técnicas conhecidas usam mensagens da ação, preservando validações legíveis.
- Usuários e IA permitem repetir leituras que falharam e encerram o carregamento. Botões de IA usam o padrão visual existente. Dashboard evita dois avisos simultâneos da mesma atualização.

Sidebar, identidade, endpoints, autenticação, WhatsApp, e-mails e publicação automática preservados. Não foram feitas chamadas a provedores de IA ou operações em dados reais.

## Referências e integração futura

#611 e #628 já estão na base. #630, #639, #642 e #643 permanecem fora desta branch. Não aplicar suas migrations nem transportar seus commits como parte desta PR.

Sobreposições futuras: #630 (mensagens de Usuários), #642 (painel de IA), #643 (TaskBoard). Preservar a implementação funcional dessas entregas quando sua integração for autorizada, reaplicando apenas os ajustes de apresentação compatíveis. O botão de nova tentativa de leitura não deve repetir provisionamento, revogação ou qualquer gravação.

### Verificação obrigatória para #643

Inspeção somente leitura do HEAD `0c8b17bc13b8539e7e9ef56ed303fc44c6ec7b43`: o novo `listTaskBoard` consulta `/crm/task-board` com offset/filtros; `TaskBoard` substitui `tasks` pela página retornada. A exclusão de cartões de posts vinculados usa um conjunto de `calendar_item_id` derivado de `tasks`. Isso não comprova a deduplicação quando a tarefa vinculada estiver fora da página carregada. A mudança de contrato e a correção pertencem à integração autorizada da #643; não foram implementadas aqui.

Antes de aprovar essa integração, exigir testes com mais de 50 tarefas:

1. Post do Calendário ligado à tarefa na segunda/última página: ao navegar entre páginas, o mesmo trabalho não deve aparecer também como cartão independente de post.
2. Tarefa vinculada fora da página ou dos filtros de responsável, departamento, prazo e busca: reconciliar pelos vínculos canônicos no escopo autorizado, sem inferir ausência pela página atual nem expor tarefas ocultas.
3. Validar `Equipe e projetos`, `Tudo + Calendário` e `Conteúdo`, incluindo tarefas arquivadas, canceladas e concluídas. Preservar as regras existentes de visibilidade.
4. Conferir criação, alterações, aprovação, reabertura e atualização nas duas telas; aplicar respostas apenas à empresa e à consulta ainda ativas.
5. Comparar contagens e estados do Dashboard/Kanban com todas as páginas pertinentes, mantendo indicadores do Calendário identificados separadamente. Ao limpar filtros, reiniciar também offset e os novos filtros da #643.

Esses cenários são critérios futuros, não testes executados contra o endpoint paginado nesta PR.

## Validação

Testes de componentes cobrem conservação de preenchimentos, seleção da única matriz, recuperação de leitura, repetição de salvamento sem perda de título, criação única e limpeza de filtros, permissões e idempotência existentes. Executar suíte frontend, TypeScript, build e CI no HEAD da PR. Homologação visual autenticada permanece separada dos testes simulados e do build.
