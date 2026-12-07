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
