# Reservas de migrations do Mugoverso

| Número lógico | Versão Supabase | Escopo | Branch ou PR | Dependências | Estado |
|---|---|---|---|---|---|
| 000167 | 20270131000000 | Landing Pages | main, #622 | `lead_capture_sources` | SQL executado manualmente, ledger pendente |
| 000173–000178 | 20270201000100–20270201000600 | Briefing, Kanban e Redação | #611 | Cadeia 000168–000172 e ordem interna da #611 | Exclusivo da #611 |
| 000179 | 20270201000700 | Agendamento direto TikTok | main, #622 | `studio_calendar_items` | SQL executado manualmente, ledger pendente |
| 000180 | 20270201000800 | Interruptor geral da IA (`platform_settings`) | feat/interruptor-ia-plataforma | Nenhuma | Reservado, não aplicado |
| 000181 | 20270201000900 | Prospecção | main, #632 | Nenhuma | Versionada |
| 000182 | 20270201001000 | Permissões de tarefas | #639 (extraída da #630) | client_member_permissions | Integrada localmente; aplicação pendente |
| 000183 | 20270201001100 | Último administrador | #630 | client_memberships | Reservada; fora desta entrega |
| 000184 | 20270201001200 | BYOK Anthropic e Google | #642 | client_ai_settings (000122) | Integrada localmente; aplicação pendente |
| 000185 | 20270201001300 | Arquivo do Kanban | #643 | 000178 | Integrada localmente; aplicação pendente |
| 000186–000189 | A atribuir por arquivo | LinkedIn e Pinterest | A atribuir | Declarar na reserva individual | Faixa preferencial |
| 000228 | 20270202003400 | Fundação de organizações | #905 (rascunho) | Ver PR | Reservada pela #905 |
| 000230 | 20270202003600 | Dashboard organizacional somente leitura | feat/organization-dashboard | 000228, studio_tasks, eventos de aprovação | Reservada; não aplicada |
| 000231 | 20270202003700 | Fundação financeira privada, sem API | feat/organization-finance-core | 000228 | Reservada; não aplicada |
| 000232 | 20270202003800 | Leitura gerencial de entregas e refações registradas | feat/organization-finance-core | 000230 | Reservada; não aplicada |
| 000229 | 20270202003500 | Pesquisa de mercado da Mugô IA | feat/mugo-ia-revisao-e-dados | clients | Aplicação pendente; o código funciona sem ela |
| 000190 em diante | A atribuir por arquivo | Próximas funcionalidades | A atribuir | Declarar na reserva individual | Faixa planejada |
| 000228 | 20270202003400 | organization_foundation | feat/organization-foundation | clients, auth.users | Reservada em draft; não aplicada |

## Coordenação entre Claude e Codex

1. Antes do SQL, atualizar a referência da main e conferir este registro, as PRs abertas e o ledger do ambiente alvo. Registrar uma linha por arquivo com número lógico, prefixo de 14 dígitos, nome, branch ou PR, responsável, dependências e status. Um responsável integra as reservas em sequência para evitar alocações simultâneas.
2. Desenvolver em branches paralelas. Integrar na ordem lógica e respeitar as dependências SQL. O contrato aceita a exceção histórica do bloco da #611 e a reserva individual da 000183, mantida fora desta entrega. Se houver lacuna em 000180–000189, atribuir o próximo número contíguo antes de integrar novas migrations, ou aprovar uma mudança explícita no contrato antes de pular a faixa.
3. Antes do merge, testar o resultado combinado com a main e verificar separadamente a unicidade do prefixo Supabase e do número lógico para os novos arquivos. Preservar as exceções históricas e as versões publicadas. Registrar os testes de bootstrap e de atualização incremental quando houver mudanças de schema.
4. Antes de aplicar, comparar arquivos, dependências, schema e ledger. Validar em staging e revisar o dry-run do lote exato. Versões aplicadas ficam congeladas.

## Reconciliação de Landing Pages e TikTok

A auditoria de 1º de dezembro de 2026 confirmou os objetos, constraints e RLS esperados. As versões 20270131000000 e 20270201000700 estavam ausentes do ledger. A função `increment_capture_landing_metric(uuid,text)` tinha grants diretos de EXECUTE a `anon` e `authenticated`. A tabela `capture_landing_daily` concedia a `service_role` privilégios adicionais a SELECT, INSERT e UPDATE.

Confirmar e corrigir os privilégios intencionais em uma intervenção aprovada. Repetir a leitura de schema, constraints, RLS, privilégios e ledger. Quando o estado estiver validado, registrar apenas as duas versões como aplicadas com `supabase migration repair --status applied`. Conferir o ledger e o dry-run. Não reaplicar os SQLs manuais nem rodar db push sem revisar o lote.

A integração admite a reserva individual da 000183 enquanto a #630 permanece separada; a 000182 tem identidade fixa e não pode ser duplicada. Integrar as reservas antes do rollout e conferir o lote de migrations: não executar arquivos de outras PRs automaticamente.
