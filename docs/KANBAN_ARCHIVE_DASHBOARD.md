# Kanban: arquivo e indicadores

Base: main `4283d6e067f0a91863ec6533c634bdb337ac448e` do mugo-dados.

- Quadro e Arquivo são áreas do mesmo Kanban. Tarefas são paginadas no banco (50 por página), com busca por título/notas/área e filtros por prazo, departamento, responsável e status antes do limite. A contagem da página é identificada como tal; filtros são reiniciados na primeira página.
- `clients.task_archive_days`: 7 (padrão), 15, 30 ou 0 (nunca). Alterar a configuração recalcula a separação imediatamente; arquivamento manual permanece. Só gestores com escopo de todas as tarefas podem configurar a empresa.
- `studio_task_board` calcula `is_archived` somente para concluídas, pela data real `completed_at`; sem data permanecem no quadro. Aprovações internas/do cliente e versões pendentes nunca entram no arquivo. Nenhum job, exclusão ou mudança de status na leitura do arquivo.
- Arquivar manualmente grava `archived_at` e um comentário interno no histórico, na mesma transação. Repetir não duplica evento. Reabrir usa a transição existente para `in_progress`, com histórico e limpeza da marca. Histórico, datas anteriores de aprovação, entregáveis e vínculos permanecem.
- Reabertura marca a nova execução: uma decisão anterior do post ligado não a conclui novamente por reconciliação. Uma atualização posterior do post continua seguindo o fluxo existente.
- Dashboard e indicadores leem todas as páginas no mesmo escopo autorizado do Kanban. Andamento = Pendente + Em produção + Ajustes; aprovação = interna + cliente; atrasadas = abertas com prazo anterior ao dia de São Paulo. Próximas entregas incluem apenas abertas com prazo de hoje em diante. Contagens do calendário são identificadas separadamente como posts.
- Mutações de tarefa invalidam as contagens locais. A visão histórica de aprovações não depende do arquivo. Não foram introduzidas métricas de concluídas/no prazo que o contrato anterior não fornecia.

## Migration e validação

000185 / 20270201001300, apenas local, depende de 000178. Reservas conferidas nas PRs abertas: 000182 (#639/#630), 000183 (#630), 000184 (#642). Os SQLs dessas PRs não foram copiados. O teste de sequência aceita sua ausência e recusa nomes ou duplicações inesperados. Ledger remoto não consultado; aplicação futura exige preflight separado.

Typecheck e build; testes de componente, serviço e permissões; suíte completa frontend/backend; SQL em PostgreSQL 17 descartável e sintaxe de filtros no PostgREST 14 local. O workflow `task-archive-isolated.yml` repete o contrato SQL no CI sem Supabase remoto. A fixture usa migrations reais 000089, 000096, 000170 e 000174 e a relação mínima de versões do contrato 000175. Testa dados anteriores à migration, limites, configuração por empresa, idempotência, revisão pendente, reabertura, ACL/RLS e preservação de registros. Não comprova bootstrap integral do ambiente nem homologação autenticada em produção.

Sem migration remota, merge ou deploy. Para disponibilização futura: revisar reservas/ledger, aplicar o SQL autorizado antes do backend e frontend compatíveis. Reverter o frontend/backend não exige apagar os campos ou os dados de arquivo; não remover a migration aplicada.
