# B2.5 — proteção de acesso direto aos dados operacionais

Escopo aprovado: preservar todas as páginas, comandos, motores e fluxos existentes; alterar somente a governança de acesso. Nenhuma rota, concessão comercial, tela, contrato, franquia ou regra funcional é criada nesta PR.

## Auditoria do catálogo remoto (somente metadados)

A Redação (`studio_documents`), Contexto Estratégico (`client_business_context`), vínculos de trabalho (`task_work_links`) e versões de entregáveis (`studio_task_deliverable_versions`) possuem RLS e não concedem SELECT/INSERT/UPDATE/DELETE a anon/authenticated. Não precisam de uma nova política para esse caminho de acesso direto.

O catálogo confirmou mais 25 tabelas públicas com client_id, RLS ativo e política permissiva baseada em membership, sem o recorte comercial adicional. Algumas incluem política de platform_admin, e client_notes também tem INSERT/UPDATE. Privilégio de tabela não equivale a autorização efetiva de linha.

| Domínio | Tabelas |
| --- | --- |
| Planejamento e anotações | client_goals, client_notes |
| Criadores | creator_client_links, creator_media_kits, creator_shortlist_items, creator_shortlists |
| Inteligência e pesquisas | intel_feature_usage, intel_insights, intel_results, intel_tenant_settings |
| Studio | studio_assets, studio_brand_profiles, studio_calendar_item_assets, studio_calendar_items, studio_campaign_learnings, studio_client_contacts, studio_media_plans, studio_media_strategies, studio_messages |
| Operação de integrações | connection_audit_events, cron_job_runs, cron_locks, meta_token_events, shopify_stores, sync_checkpoints |

A migration 000221 adiciona 24 políticas RESTRICTIVE SELECT e uma RESTRICTIVE ALL em client_notes (USING e WITH CHECK). Reutiliza a função privada já instalada pela 000204, com as mesmas propriedades testadas na 000219. Não altera essa função, grants, políticas permissivas, dados, sessões, vínculos ou código de aplicação. A interseção impede que uma configuração independent acesse diretamente essas linhas usando o papel authenticated, mesmo sem a variável de piloto; o acesso deve passar por rotas revisadas. O membro legado/agency_managed ativo conserva o acesso antes permitido; inativo não lê/escreve por essa via. Equipe interna vinculada ativa e platform_admin conservam a exceção existente do helper, sem ampliação das políticas permissivas. service_role inalterado. Anon não ganha acesso: políticas públicas existentes usam auth.uid() via membership. Não alterar client_memberships/client_member_permissions (leitura da própria identidade e permissões). channel_daily_metrics tem RLS sem política, portanto não ganha uma política permissiva.

Não é liberação das APIs equivalentes; não é proteção universal contra views, RPCs, storage, webhooks, jobs ou dados legados compartilhados. Não comprova ausência de exposição anterior. O fluxo atual via backend permanece como está. A revisão de clientes legados e credenciais de integração é um escopo separado; nenhuma nova consulta a conteúdo ou segredos foi feita.

## Redação — revisão das operações existentes

As oito rotas de documents em content_ops chegam ao resolvedor canônico e continuam fora da allowlist local. Não alterar funções de página, editor, IA ou workflow. O módulo social_media já contém redacao. A autorização comercial precisa respeitar a função existente e não abrir fontes adicionais:

- GET lista/detalhe: social_media.view; registros históricos podem derivar de tarefas, briefings ou contexto misto. Confirmar escopo dos artefatos legados antes de liberar.
- POST manual: social_media.view + edit; não chama IA; validar isolamento de inserção e retorno.
- PATCH: social_media.view + edit; trigger de revisão pode reabrir tarefa aprovada e atualizar requisito, portanto validar autorização dos vínculos e efeito indireto antes de liberar, sem alterar o fluxo de reabertura.
- POST ai: social_media.view + edit, autorização de uso de IA e franquia; o motor atual consulta contexto amplo, e llm_json pode acrescentar brand_block e repetir uma chamada. Revisar exclusivamente a fronteira de acesso a fontes e orçamento; não modificar o comportamento editorial.
- POST calendar: autorização do documento e do calendário/destino.
- POST from-task: autorização da tarefa, documento e, quando aplicável, IA.
- POST email: ambos os módulos, direitos de edição e destino; não conceder email_marketing a quem só tem social_media.

Nenhuma dessas rotas foi liberada nem desabilitada para clientes atuais. O piloto continua bloqueado. A análise não estabelece que toda Redação esteja insegura ou que todas as rotas pendentes tenham defeito.

## Verificação

PG17 descartável com fixtures sintéticas: execução cumulativa 000204/000219/000221, 25 políticas restritivas, isolamento entre tenants, configuração independent/managed, vínculo inativo, conta sem vínculo, interno vinculado, platform_admin com e sem permissão permissiva, anon, service_role, INSERT/UPDATE de nota legado, tentativa de inserir nota independente e mudar client_id para independent, e ausência de nova permissão DELETE. Conferir sequência das migrations. CI, validação remota pré/pós e autorização expressa antes de aplicar a migration. Nenhum dado alterado em produção nesta entrega. Homologação autenticada ainda pendente, assim como #846.
