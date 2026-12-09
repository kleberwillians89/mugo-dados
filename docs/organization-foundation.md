# Organizações — fundação administrativa

Base #904 (5e262cc). Modelo neutro para agências, redes, franquias e empresas independentes. Reaproveita clients, client_memberships, módulos comerciais e departamentos por empresa.

Migration 000228: quatro tabelas inicialmente vazias (incluindo auditoria). Organização é agrupamento administrativo, não tenant operacional. Uma empresa tem no máximo uma organização administrativa ativa; acessos diretos de prestadores não são alterados. Nenhuma herança de permissões. organization_admin não equivale a agency_admin, platform_admin ou client_admin. Não cria organização Mugô automaticamente nem reclassifica contas. Desativar organização deverá invalidar acesso administrativo futuro; não implica transferência automática. Sem hierarquia recursiva.

RLS sem políticas permissivas; nenhum grant a PUBLIC, anon ou authenticated; somente SELECT nas tabelas para service_role; RPC de escopo gerencial exclusiva de service_role, SECURITY INVOKER, sem escrita. Comandos administrativos iniciais definidos abaixo; sem rotas públicas autenticadas ou autorização operacional. Não confiar em IDs enviados pelo cliente nem user_metadata. Sem alterar BYOK, IA ou fluxos atuais.

Piloto: duas organizações sintéticas, Rede Shopping com quatro unidades e outra carteira isolada. Seed iAgência de julho contém três filhos e um shopping modelo separado; confirmar inventário antes de importar. Adaptar apenas dados demonstrativos, sem usuários, credenciais, tokens, integrações ou nomes de prospectos reais.

Próximos portões: catálogo real e cadeia incremental; comandos administrativos auditáveis (provisão, atribuição, revogação, transferência); Cadastro e seletor existentes; homologação multiempresa autenticada e proteção das operações legadas; importação demonstrativa; SRM, Dashboard, Relatório e fluxos entre departamentos. Não reabrir BYOK.

Draft: não aplicar migration em produção nem liberar acessos antes de revisão e validação incremental. Teste isolado não comprova toda a cadeia nem autorização de APIs. Nenhuma mudança em produção.

## Separação de autoridade (decisão de produto)

- organization_admin: administra a carteira e pode consultar o Dashboard gerencial completo; operações de cliente dependem de autorização individual existente no Cadastro.
- organization_manager: consulta gerencial da carteira inteira, sem poderes de Cadastro ou de operação implícitos.
- organization_member: funcionário, sem acesso gerencial global implícito; somente empresas, módulos e ações autorizados individualmente no Cadastro.
- Usuário de empresa/unidade: acesso local; não recebe membership organizacional por ser cliente nem vê outras empresas ou a lista de carteira.
- Mugô mantém seus papéis globais existentes; jamais atribuir agency_admin a agência licenciada.

A RPC read_organization_overview_scope verifica organização, vínculo, papel e status no mesmo snapshot; retorna somente ID/nome/status das empresas com associação ativa. Não cria memberships, não resolve tenant operacional, não retorna métricas nem documentos. Não há endpoint HTTP ou UI; a futura rota deverá obter actor do JWT verificado, não aceitar actor no payload, falhar fechada e usar somente agregações gerenciais autorizadas. Não reutilizar como guarda de rotas operacionais, chat, IA ou escrita. Desativar vínculo gerencial não revoga automaticamente uma autorização operacional direta legítima; o futuro Cadastro deverá tratar revogação de concessões delegadas de maneira explícita e auditada.

Referência iAgência 059_network_dashboard_summary.sql: contagens de trabalhos, aprovações, entregas e refações por unidade, em leitura separada da operação. Reaproveitar sem copiar SECURITY DEFINER nem os schemas antigos. Dashboard organizacional deve mostrar fluxo e resultados por unidade, não conteúdo operacional bruto. Métricas, período, fontes contratadas e aprofundamento dependem de revisão posterior. A seleção de unidade na visão gerencial não deve abrir sessão operacional nem permitir ações sem os direitos canônicos.


## Comandos administrativos — limite do primeiro Cadastro

- Criação atômica da organização e primeiro administrador: somente usuário explicitamente registrado como platform_admin na base. Não se usa agency_admin como atalho de provisionamento.
- Vincular/desvincular empresas: somente platform_admin; não há transferência automática, a unicidade de associação ativa impede conflito entre carteiras. Não cria/revoga vínculo operacional.
- Inclusão e reativação de identidades existentes: somente platform_admin. Administrador local pode alterar papel ou desativar vínculo de integrante ativo do próprio cadastro organizacional; não pode pesquisar nem incluir usuários externos por UUID, reativar vínculos revogados ou alterar o próprio papel. O gestor geral e o funcionário não têm estes poderes. Identidades internas não são elegíveis para concessão ativa por esta via.
- Último administrador: comandos recusam desativação/rebaixamento que deixe a organização sem outro administrador ativo não interno. FK de auth.users usa RESTRICT para impedir exclusão em cascata de vínculos organizacionais, inclusive inativos. Antes do rollout, integrar a rotina de exclusão definitiva de contas com tratamento explícito dos vínculos e preservação do histórico.
- Estado esperado por versão, lock NOWAIT da organização, locks de autoridade nas tabelas globais e trilha de auditoria na mesma transação. Negativa, conflito ou falha da auditoria não gera efeito parcial. Nenhum grant de escrita nas quatro tabelas para service_role.
- As três RPCs expostas são SECURITY INVOKER e executáveis apenas por service_role. As capacidades de escrita são funções SECURITY DEFINER em schema privado mugo_organization_private, sem acesso anon/authenticated, search_path vazio e nomes qualificados; concedidas apenas ao backend confiável para impedir DML direto. Revalidam a autoridade do actor sob locks. Antes de deploy, verificar owner e ACL reais, schema não exposto no PostgREST, comportamento com RLS e papel de migration. Não tratar service_role como proteção contra comprometimento do backend. O ator deve vir exclusivamente da identidade verificada da futura API, não do payload; ainda não há rota HTTP.
- O provisionamento de organização não tem idempotência de retry por chave externa. Antes de expor a criação no Cadastro, resolver resposta incerta sem criar organizações duplicadas.
- A inclusão de colaboradores via convite seguro, gestão operacional por empresa e revogação das concessões originadas pela organização permanecem pendentes. Não reusar a associação gerencial como permissão de módulo; não ativar para organizações reais antes de integrar essas rotas. Uma autorização operacional preexistente e independente não deve ser removida por engano.

Validação isolada PG17: migrador NOSUPERUSER, grants permissivos simulados, dois escopos organizacionais, última administração, inclusão/revogação, versão, bloqueio cruzado, auditoria, rollback real em erro de auditoria e FK, recusa de DML direto e duas sessões concorrentes. A CI executa o fixture SQL e teste separado de concorrência. Ainda não comprova compatibilidade com schema completo nem homologação de produção.
