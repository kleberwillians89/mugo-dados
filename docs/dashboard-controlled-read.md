# B2.3b — ponte de leitura autenticada do Dashboard

A migration 000204 já protege as quatro tabelas. Esta entrega disponibiliza a rota backend antes de trocar o consumidor frontend, evitando regressão por diferença de tempo de deploy entre Render e Vercel.

## Contrato
GET /api/clients/{client_id}/dashboard/read-model/{resource}?start=YYYY-MM-DD&end=YYYY-MM-DD&offset=0&limit=1000
- resource: daily, sources, campaigns ou products. Tabelas, projeções e ordenação fixas no servidor; não aceita nomes de tabelas, colunas ou filtros arbitrários.
- Datas inclusivas, máximo de 3661 dias (diferença de até 3660), páginas de até 1000 linhas, offset até 199999. Sources não tem filtro temporal, preservando a semântica anterior.
- Ordenação estável por chaves da tabela, incluindo variant nos produtos. Retorno {rows: [...]}, sem cache compartilhado e com Cache-Control private, no-store.
- Verificação canônica de identidade e tenant; a leitura usa o JWT do usuário e SUPABASE_ANON_KEY (obrigatória), pelo pool HTTP existente. Não usa bearer de service_role nem recorre a ele quando a chave pública/token não existe. A RLS de 000204 continua a autoridade final a cada página.
- Rejeita resposta com tenant diferente, formato inválido ou mais linhas que a página solicitada. Projeção fixa também na resposta.
- O escopo de leitura legado é preservado. A rota não consta da allowlist comercial para operação independente; a RLS também bloqueia leituras locais independentes mesmo fora do piloto. Não habilita novas permissões, nem substitui a futura projeção de fontes contratadas e códigos individuais.

## Rollout
1. Merge e deploy backend. Confirmar revisão no /health, configuração da chave pública (sem revelar valor) e validar páginas autenticadas de uma empresa autorizada, incluindo dados e latência.
2. Só então trocar DashboardDataContext por esta rota; preservar paginação, recursos sob demanda, comparação, tratamento de falhas, cancelamento e carregamento progressivo. Isolar cache por identidade e tenant; não reutilizar o cache antigo de leitura direta. Não implementar fallback silencioso a acesso direto.
3. Homologar Dashboard, Google, Meta e E-commerce com clientes reais e administração global. Só depois revisar revogação global do SELECT direto, que não faz parte desta entrega.
4. Completar escopo comercial no servidor para empresas independentes; não ativar clientes reais antes da homologação.

Testes locais com mocks e FastAPI TestClient, além de regressões de tenant, autorização e migrations. Nenhuma chamada real a provedor, alteração no banco ou troca de frontend nesta PR. O backend exige SUPABASE_ANON_KEY (já prevista no exemplo de configuração); a disponibilidade em produção e a compatibilidade de todas as colunas devem ser verificadas antes da troca de consumidor.

## B2.3c — consumidor de teste (desativado por padrão)

O backend publicado foi confirmado nos dois hosts em /health (revisão 76001c0e2cf8) e /openapi.json. A rota retorna 401 sem autenticação. Isso não comprova leitura autenticada ou a chave pública configurada.

VITE_DASHBOARD_READ_API_TENANTS é uma lista explícita de IDs, vazia por padrão. Não é autorização comercial: apenas seleciona o transporte frontend. Usar inicialmente em preview de homologação com tenant legado/agency_managed autorizado; nunca habilitar a operação independente por esta variável. Não alterar a configuração de produção nesta entrega.

O caminho novo pagina a API com as mesmas datas e recursos, publica dados primários antes dos secundários e descarta respostas de outra identidade/empresa. Usa a sessão do usuário esperado, sem reutilizar deduplicação genérica por tenant. No piloto, não restaura nem persiste snapshots em storage, não reaproveita cache legado e não recorre à leitura direta em caso de erro. Compartilha somente requisições simultâneas da mesma identidade/empresa/período. Isso pode aumentar a latência e o número de consultas quando há navegação entre módulos; medir antes de adotar cache autorizado. O caminho legado e o harness continuam com o transporte anterior.

Homologação necessária: login normal em preview restrito, conferir os quatro recursos, períodos, valores, paginação, trocas de empresa/usuário, ausência de fallback, estados de erro e latência comparativa. Sem acesso a sessão autenticada nesta execução. Só depois decidir rollout e eventual revogação do acesso direto legado. Nenhum módulo adicional ou tenant independente é liberado.

## B2.3d — rollout global preparado
Homologação visual da Roove em 07/12/2026: 11/14 itens aprovados pelo operador, sem falha relatada. Google (gráficos/campanhas) e E-commerce (dois itens) não confirmados. Banco contém 30 linhas diárias, 64 de campanhas, uma de produtos e cinco snapshots de fontes (período novembro/2026; sources sem filtro). Contagem não é comparação autenticada de valores. O Preview usa proxy temporário restrito à branch de homologação; não incorporar esse proxy à main.

VITE_DASHBOARD_READ_API_MODE=all seleciona transporte API para empresas atuais e futuras, sem cadastro de IDs. Vazio/pilot preserva lista explícita; legacy é rollback operacional deliberado (novo build), não fallback de erro. Valores inválidos não habilitam. Nenhuma configuração de produção é alterada por esta PR. Liberar all após homologação dos recursos restantes e confirmação da autorização em produção, observando volume, latência e erros. A mudança de transporte não habilita empresas independentes: a RLS e as guardas comerciais existentes continuam aplicadas. Não revogar SELECT enquanto a API usar JWT do próprio usuário — isso também impediria a leitura via API. A futura API de fontes contratadas e a revisão dos demais acessos continuam necessárias.
