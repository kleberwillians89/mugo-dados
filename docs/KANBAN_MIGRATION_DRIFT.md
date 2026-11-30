# Inventario de migrations do Kanban

Este registro documenta o estado observado em 27 de novembro de 2026. Ele nao
autoriza reaplicacao, renumeracao ou reparo do ledger remoto.

## Colisoes historicas observadas no snapshot anterior

- `20270107_000116_relationship_audiences.sql`
- `20270107_000116_task_multi_assignees.sql`
- `20270130_000164_client_final_approval_preset.sql` (nome no snapshot anterior)
- `20270130_000164_mugo_notice_disposition.sql`

Na `main` integrada em 30 de novembro de 2026, o preset de aprovacao final ja
foi movido para `20270130_000165_client_final_approval_preset.sql` e a
credencial Shopify ocupa `20270130_000166_shopify_app_credentials.sql`. A
colisao `000164` deixou de existir no codigo consolidado sem alteracao do SQL
historico desta PR. Os numeros logicos `000123` a `000129` continuam
reservados como lacunas historicas e nao devem ser reutilizados.

## Cadeia inedita do Kanban

A migration `20270130_000167_capture_landing_pages.sql` entrou na main;
os cinco numeros logicos do Kanban foram deslocados para 000168–000172,
sem mudar suas versoes Supabase nem o SQL funcional.

Antes da renumeracao, a consulta somente leitura ao ledger remoto confirmou
que nenhuma migration `20270131_*` havia sido aplicada. A cadeia do Kanban foi
entao deslocada, preservando dependencias e conteudo funcional:

- `000165` para `000168`: integridade de `task_work_links`;
- `000166` para `000169`: reserva e idempotencia;
- `000167` para `000170`: historico de transicoes;
- `000168` para `000171`: decisoes e outbox;
- `000169` para `000172`: conclusao individual de entregaveis.

Cada migration possui uma versao Supabase propria para registro individual no
ledger, sem alterar o numero logico acima:

- `20270131000100` — `000168`;
- `20270131000200` — `000169`;
- `20270131000300` — `000170`;
- `20270131000400` — `000171`;
- `20270131000500` — `000172`.

Durante um rollout schema-first, `000169` fornece uma `operation_key` unica
para inserts do backend anterior. Ja a exclusao fisica legada de tarefas com
eventos ou entregaveis e bloqueada pelas FKs de preservacao; por isso, exclusoes
manuais devem ficar suspensas ate o backend novo, que cancela em vez de apagar,
estar ativo.

## Divida tecnica registrada

Falhas de notificacao do novo `studio_task_sync_outbox` permanecem observaveis
e reexecutaveis, mas ainda nao existe um job periodico dedicado ao seu
reprocessamento. Esta PR nao adiciona esse job.

## Drift remoto observado

No projeto remoto auditado, as estruturas previstas pelas migrations `000089`,
`000096`, `000097` e `000159` estavam presentes, assim como os efeitos dos dois
arquivos `000164`. Entretanto, nao havia entradas correspondentes por nome ou
numero no ledger `supabase_migrations.schema_migrations` disponivel na
inspecao.

Consequentemente, a presenca estrutural nao comprova qual arquivo foi aplicado
nem permite reaplicar migrations com seguranca. Qualquer reconciliacao futura
deve comparar schema e hashes, registrar a decisao de operacao e permanecer
separada das migrations funcionais.
