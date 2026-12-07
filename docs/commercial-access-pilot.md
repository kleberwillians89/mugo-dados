# Autonomia administrativa — etapa B1 (piloto de autorização comercial)

O contrato limita o que a empresa pode usar. A autorização individual limita quem pode usar. O controle comercial é uma guarda adicional, nunca uma concessão de papel ou permissão.

## Ativação controlada
- Sem COMMERCIAL_ENFORCEMENT_TENANTS (padrão), nenhum tenant tem alteração de comportamento e nenhuma consulta adicional de configuração comercial é realizada.
- A lista explícita de IDs nessa variável é destinada somente a testes controlados até a revisão B2 e homologação E. Não ativar em produção nesta entrega.
- Um tenant listado precisa de configuração explícita. Modo agency_managed mantém o comportamento legado; independent aplica os módulos selecionados. Configuração vazia concede somente as famílias de recursos básicos previstas, respeitando a autorização individual. Configuração ausente, inconsistente ou indisponível retorna 503, não uma autorização ampla.
- O servidor resolve primeiro identidade e vínculo ao tenant. Admins globais preservam acesso existente; account_manager vinculado precisa de membership ativa no piloto. A associação e a configuração são verificadas no servidor. Reuso da configuração apenas no escopo da requisição HTTP, não entre empresas ou sessões.
- A API /api/team/me inclui commercial somente no piloto, com os módulos selecionados. O frontend usa esse retorno junto com as permissões existentes, inclusive no acesso direto à página; não concede permissões automaticamente.

## Cobertura desta entrega
Guarda adicional no resolvedor canônico de tenant e validação de vínculo OAuth. Classificação inicial por famílias de rotas autenticadas, com distinção CRM / WhatsApp / e-mail e Clipping / Benchmark. Relatório exige reports, mas continua exigindo as autorizações individuais já existentes (incluindo social_report.generate). Transições explicitamente mapeadas entre módulos exigem todos os módulos envolvidos. Famílias não mapeadas são recusadas no piloto. Não há uma alegação de cobertura integral de todos os endpoints.

## Pendências obrigatórias antes de ativar em cliente real
B2: inventário exaustivo por método e endpoint, incluindo rotas que não passam pelo resolvedor canônico, links públicos, publicação, webhooks, jobs, exportações, integração e efeitos indiretos. Revisar classificação por destino, dados retornados e dependências entre módulos; famílias amplas ainda não são garantia de isolamento de cada ação. Filtrar agregações e contexto reutilizado (Dashboard Central, inteligência, relatórios e arquivos/contexto compartilhados) sem expor fontes não contratadas. Revisar o fluxo inicial e atualização/revogação do acesso na UI (a guarda do servidor é a autoridade). Não habilitar o piloto enquanto essas verificações não forem concluídas. Rotas mistas sem classificação suficiente estão bloqueadas no piloto atual; não bloquear as empresas legadas para resolver isso.
C: gestão de permissões delegáveis, escopo do administrador local e dados de equipe por tenant, sem alterar funções administrativas globais.
D: operação independente dos fluxos antes reservados à Mugô.
E: homologação com contas e empresas de teste, inclusive tentativa de cruzamento de tenant, acesso direto por URL, revogação, indisponibilidade e isolamento de fontes.

Não há migration, alteração de configurações comerciais reais, autorização automática de novos usuários ou alteração da variável de ambiente de produção nesta etapa.
