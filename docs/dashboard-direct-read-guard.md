# B2.3a — proteção da leitura direta de indicadores

## Evidência de produção (somente leitura)
Em 07/12/2026, as quatro tabelas dashboard_daily_metrics, dashboard_campaign_metrics, dashboard_product_metrics e dashboard_source_snapshots tinham SELECT para authenticated, RLS ativo e políticas permissivas por is_client_member(client_id) e is_platform_admin(). A função is_client_member(text) verificava a existência do vínculo, sem status. Havia 52 vínculos, 5 não ativos, e nenhuma configuração comercial registrada. Não foi verificado acesso efetivo por uma sessão inativa nem exposição entre tenants. Não havia dependências diretas de views/materialized views dessas quatro tabelas encontradas no catálogo; isso não descarta RPCs ou dependências indiretas.

## Contenção
Migration 000204 acrescenta uma política SELECT AS RESTRICTIVE a cada uma das quatro tabelas. As políticas permissivas e grants preexistentes permanecem. O helper privado usa auth.uid(), não aceita identidade indicada pelo chamador, usa search_path vazio e referências qualificadas. Acesso à configuração comercial permanece privado; a função retorna somente a decisão para o chamador. A função SECURITY DEFINER é necessária para verificar a configuração protegida, não para consultar indicadores em nome do usuário. O schema não deve ser adicionado aos schemas expostos pelo PostgREST.

- Platform admin: mantém o acesso permitido pela política anterior.
- Agency admin/account manager: vínculo ativo na empresa, sem ampliar a leitura anteriormente permitida.
- Cliente ativo de operação legada ou agency_managed: mantém leitura anterior.
- Cliente local de operação independent: sem leitura direta das quatro tabelas, mesmo com contrato completo e mesmo que o flag HTTP do piloto esteja desligado.
- Sem vínculo ativo: a leitura local é negada.
- service_role mantém a leitura interna; anon continua sem SELECT.

As restrições consultam estado corrente do banco, não papéis indicados pelo browser nem claims comerciais persistidas no JWT. A aplicação não muda o modelo de operação de nenhuma empresa, dados ou permissões individuais. Esta política deliberadamente bloqueia toda leitura direta local independente até existir uma API autorizada por fonte. Não é um filtro de colunas.

## Teste isolado
server/tests/sql/dashboard_direct_read_guard.sql reproduz os predicados anteriores e testa as quatro tabelas em PostgreSQL 17 descartável: membro legado, managed, independente, inativo, gestor vinculado, agency admin, platform admin, identidade desconhecida/ausente, alteração de contrato, revogação e service_role. Não usa contas ou registros reais.

## Publicação e próximos passos
Não aplicar a migration sem autorização. Conferir novamente configurações independentes, policies, grants, nome do schema e histórico antes da aplicação. Nenhuma empresa independente deve ser ativada antes da homologação. Não revogar SELECT globalmente: DashboardDataContext.tsx ainda consulta as quatro tabelas diretamente, inclusive para os clientes legados. Próxima entrega: caminho de leitura controlado pela API (preservar paginação, filtros de período, carregamento progressivo, cache segregado por identidade e recursos), migrar os consumidores e homologar antes de remover a leitura direta legada. Reavaliar demais tabelas expostas, views, RPCs e Storage. Esta migration não comprova isolamento comercial completo, nem cobre todos os dados/rotas. Não mudar políticas de outras tabelas nesta entrega.
