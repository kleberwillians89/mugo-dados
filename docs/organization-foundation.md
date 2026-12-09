# Organizações — fundação administrativa

Base #904 (5e262cc). Modelo neutro para agências, redes, franquias e empresas independentes. Reaproveita clients, client_memberships, módulos comerciais e departamentos por empresa.

Migration 000228: cinco tabelas inicialmente vazias (incluindo auditoria e convites). Organização é agrupamento administrativo, não tenant operacional. Uma empresa tem no máximo uma organização administrativa ativa; acessos diretos de prestadores não são alterados. Nenhuma herança de permissões. organization_admin não equivale a agency_admin, platform_admin ou client_admin. Não cria organização Mugô automaticamente nem reclassifica contas. Desativar organização deverá invalidar acesso administrativo futuro; não implica transferência automática. Sem hierarquia recursiva.

RLS sem políticas permissivas; nenhum grant a PUBLIC, anon ou authenticated; somente SELECT nas tabelas para service_role; RPC de escopo gerencial exclusiva de service_role, SECURITY INVOKER, sem escrita. Comandos administrativos iniciais definidos abaixo; com rotas HTTP autenticadas restritas ao piloto e sem autorização operacional. Não confiar em IDs enviados pelo cliente nem user_metadata. Sem alterar BYOK, IA ou fluxos atuais.

Piloto: duas organizações sintéticas, Rede Shopping com quatro unidades e outra carteira isolada. Seed iAgência de julho contém três filhos e um shopping modelo separado; confirmar inventário antes de importar. Adaptar apenas dados demonstrativos, sem usuários, credenciais, tokens, integrações ou nomes de prospectos reais.

Próximos portões: catálogo real e cadeia incremental; comandos administrativos auditáveis (provisão, atribuição, revogação, transferência); Cadastro e seletor existentes; homologação multiempresa autenticada e proteção das operações legadas; importação demonstrativa; SRM, Dashboard, Relatório e fluxos entre departamentos. Não reabrir BYOK.

Draft: não aplicar migration em produção nem liberar acessos antes de revisão e validação incremental. Teste isolado não comprova toda a cadeia nem autorização de APIs. Nenhuma mudança em produção.

## Separação de autoridade (decisão de produto)

- organization_admin: administra a carteira e pode consultar o Dashboard gerencial completo; operações de cliente dependem de autorização individual existente no Cadastro.
- organization_manager: consulta gerencial da carteira inteira, sem poderes de Cadastro ou de operação implícitos.
- organization_member: funcionário, sem acesso gerencial global implícito; somente empresas, módulos e ações autorizados individualmente no Cadastro.
- Usuário de empresa/unidade: acesso local; não recebe membership organizacional por ser cliente nem vê outras empresas ou a lista de carteira.
- Mugô mantém seus papéis globais existentes; jamais atribuir agency_admin a agência licenciada.

A RPC read_organization_overview_scope verifica organização, vínculo, papel e status no mesmo snapshot; retorna somente ID/nome/status das empresas com associação ativa. Não cria memberships, não resolve tenant operacional, não retorna métricas nem documentos. O endpoint HTTP do piloto obtém actor da identidade verificada, não aceita actor no payload e falha fechado; ainda não há UI ou agregações de resultados. Não reutilizar como guarda de rotas operacionais, chat, IA ou escrita. Desativar vínculo gerencial não revoga automaticamente uma autorização operacional direta legítima; o futuro Cadastro deverá tratar revogação de concessões delegadas de maneira explícita e auditada.

Referência iAgência 059_network_dashboard_summary.sql: contagens de trabalhos, aprovações, entregas e refações por unidade, em leitura separada da operação. Reaproveitar sem copiar SECURITY DEFINER nem os schemas antigos. Dashboard organizacional deve mostrar fluxo e resultados por unidade, não conteúdo operacional bruto. Métricas, período, fontes contratadas e aprofundamento dependem de revisão posterior. A seleção de unidade na visão gerencial não deve abrir sessão operacional nem permitir ações sem os direitos canônicos.


## Comandos administrativos — limite do primeiro Cadastro

- Criação atômica da organização e primeiro administrador: somente usuário explicitamente registrado como platform_admin na base. Não se usa agency_admin como atalho de provisionamento.
- Vincular/desvincular empresas: somente platform_admin; não há transferência automática, a unicidade de associação ativa impede conflito entre carteiras. Não cria/revoga vínculo operacional.
- Inclusão e reativação de identidades existentes: somente platform_admin. Administrador local pode alterar papel ou desativar vínculo de integrante ativo do próprio cadastro organizacional; não pode pesquisar nem incluir usuários externos por UUID, reativar vínculos revogados ou alterar o próprio papel. O gestor geral e o funcionário não têm estes poderes. Identidades internas não são elegíveis para concessão ativa por esta via.
- Último administrador: comandos recusam desativação/rebaixamento que deixe a organização sem outro administrador ativo não interno. FK de auth.users usa RESTRICT para impedir exclusão em cascata de vínculos organizacionais, inclusive inativos. Antes do rollout, integrar a rotina de exclusão definitiva de contas com tratamento explícito dos vínculos e preservação do histórico.
- Estado esperado por versão, lock NOWAIT da organização, locks de autoridade nas tabelas globais e trilha de auditoria na mesma transação. Negativa, conflito ou falha da auditoria não gera efeito parcial. Nenhum grant de escrita nas tabelas para service_role.
- As três RPCs expostas são SECURITY INVOKER e executáveis apenas por service_role. As capacidades de escrita são funções SECURITY DEFINER em schema privado mugo_organization_private, sem acesso anon/authenticated, search_path vazio e nomes qualificados; concedidas apenas ao backend confiável para impedir DML direto. Revalidam a autoridade do actor sob locks. Antes de deploy, verificar owner e ACL reais, schema não exposto no PostgREST, comportamento com RLS e papel de migration. Não tratar service_role como proteção contra comprometimento do backend. O ator vem exclusivamente da identidade verificada da API do piloto, não do payload.
- O provisionamento de organização não tem idempotência de retry por chave externa. Antes de expor a criação no Cadastro, resolver resposta incerta sem criar organizações duplicadas.
- A base de convites está implementada abaixo; gestão operacional por empresa e revogação das concessões originadas pela organização permanecem pendentes. Não reusar a associação gerencial como permissão de módulo; não ativar para organizações reais antes de integrar essas rotas. Uma autorização operacional preexistente e independente não deve ser removida por engano.

Validação isolada PG17: migrador NOSUPERUSER, grants permissivos simulados, dois escopos organizacionais, última administração, inclusão/revogação, versão, bloqueio cruzado, auditoria, rollback real em erro de auditoria e FK, recusa de DML direto e duas sessões concorrentes. A CI executa o fixture SQL e teste separado de concorrência. Ainda não comprova compatibilidade com schema completo nem homologação de produção.


## API piloto do Cadastro (desabilitada por padrão)

Router /api/organizations, quatro rotas administrativas básicas: GET overview, GET roster, PATCH members/{user_id} e PATCH clients/{client_id}. Todas exigem ID explícito em ORGANIZATION_ADMIN_PILOT_IDS (lista exata de UUIDs, vazia por padrão, sem wildcard) e get_user_from_bearer (consulta real ao Auth, sem fallback dev ou cache de identidade). Não usam X-Client-Id para autorizar. Payload estrito rejeita IDs de ator, campos extras, papéis globais e versões inválidas; erros conhecidos são sanitizados, falha de infraestrutura retorna 503 sem fallback. A autorização de escopo, estado ativo e papel é validada no banco em cada operação. platform_admin explícito pode ler a carteira e o roster; gestor geral lê apenas overview; administrador local lê roster da própria organização sem catálogo externo e sem nomes de empresas já desvinculadas. Só suporte global lê vínculos históricos de empresas. O resultado não concede acesso operacional nem faz consultas de Auth de outros usuários.

Não expomos provisionamento inicial, edição operacional, descoberta de organizações ou gerenciamento de identidade. A API não é a UI final do Cadastro. Manter allowlist vazia até validação incremental, fluxos de autorização operacional, revogação, integração de exclusão Auth e homologação autenticada. Testes HTTP mockados em conjunto com fixture PostgreSQL e teste real de concorrência; nenhum teste usa serviços de produção.


## Convites organizacionais (base de consentimento, ainda sem envio)

O administrador local ativo pode emitir e revogar convites da própria organização, sem consultar diretório Auth nem saber se já existe conta para aquele e-mail. O segredo aleatório de 32 bytes é devolvido uma única vez ao administrador; persiste apenas SHA-256; nunca em URL ou auditoria. O backend não reenvia automaticamente uma mutação incerta; consultar pendências no roster, revogar e gerar outro convite quando necessário. Validade de 72 h, um pendente por e-mail/organização, revogação explícita também para expirados. Resposta no-store; erros de validação genéricos; transporte RPC com supressão de detalhes sensíveis.

POST invitations, POST invitations/{id}/accept, DELETE invitations/{id}, todos no mesmo piloto e com autenticação real. Aceite exige segredo, organização e e-mail atual confirmado na tabela auth.users (sem bloqueio ativo), identidade Auth verificada, convite ativo e não expirado, e autorização atual do emissor (versão do vínculo local inalterada). Identidades internas, vínculos existentes inclusive revogados, escopo estrangeiro e replay são recusados. Aceite atômico cria exclusivamente organization_member; não cria conta Auth, não concede acesso gerencial nem memberships operacionais. Auditoria sem e-mail ou segredo. A tabela de convites tem RLS e SELECT de colunas mínimas somente para service_role, sem acesso ao hash. Roster mostra só convites pendentes do próprio escopo. Falta integrar entrega segura do convite, criação/login de identidade e UX do Cadastro antes do piloto; nenhum e-mail real é enviado por estas rotas.

## Dashboard — premissa de produto

Preservar integralmente o Dashboard existente: layout, componentes, indicadores, gráficos, filtros e fluxo de uso. Reaproveitar o mesmo modelo para organizações e empresas vinculadas, adaptando exclusivamente autorização e fonte/escopo de dados. Visão gerencial consolidada quando autorizada, sem substituir o Dashboard individual nem conceder operação implícita. Não alterar arquivos do Dashboard nesta frente de segurança.

## Criação direta e primeiro acesso — revisão de produto

A criação direta de usuário, login e senha inicial permanece o fluxo principal, sem e-mail obrigatório. Preservar integralmente os caminhos existentes da Mugô, inclusive contas de teste. Convite é complementar (especialmente para vincular identidade preexistente); não pode ser requisito para criação de conta nova. A interface deve reaproveitar Cadastro, simplificando apenas quando útil.

Nova fundação SQL de provisionamento: reserva identificada por UUID de operação, escopo e ator verificados sob lock, namespace sintético já existente (mgi-...), sem pesquisa ou apropriação de identidade anterior. Reserva repetida retorna estado, sem nova reserva. Finalização exige a identidade Auth recém-criada com login reservado, sem uso anterior, sem vínculos ou permissões legados. Cria somente vínculo organizacional inativo, estado pending_first_access, sem vínculo de empresa. Não permite promoção/ativação pelo comando genérico, nem provisionamento de organização usando esse alvo, nem aceite de convite para login reservado. Tentativas aparecem no roster restrito. A tabela não armazena senha ou hash de senha. Corrigida também a declaração de REVOKE da tabela de convites para o formato reconhecido pelo teste estático de credenciais, sem enfraquecer o teste.

**Não existe rota HTTP de criação direta nesta revisão.** Próximos portões: integrar o criador de contas Auth já existente, reconciliação explícita de respostas incertas, fluxo autenticado de primeiro acesso e alteração de senha, proteção contra ativação prematura inclusive por rotas legadas e sessões antigas, e concessão operacional no Cadastro. Não confiar em flag do navegador ou simples confirmação de troca de senha. Manter contas novas sem acesso até comprovar a conclusão do fluxo. Antes de ativar qualquer piloto, validar também se a identidade reservada não pode receber privilégios por outros escritores. Não modificar os logins/senhas nem o comportamento das contas existentes.

A criação direta foi validada apenas como reserva/finalização SQL em PostgreSQL isolado; não comprova criação Auth, troca de senha ou liberação de acesso em ambiente real. O Cadastro e Dashboard não foram modificados nesta rodada.

## Cadastro operacional — leitura de vínculos e limites de origem

GET /api/organizations/{organization_id}/members/{user_id}/operational-state (mesma allowlist e identidade verificada) classifica as empresas de associação ativa da organização para um integrante selecionado. RPC somente leitura, SECURITY INVOKER, exclusiva de service_role, decisão de escopo e projeção no mesmo snapshot. Administrador da organização ou platform_admin explícito; gestor geral, funcionário, alvo estrangeiro, identidades internas e organizações inativas não recebem essa consulta. Nenhuma informação de vínculo em empresas de fora da carteira. Estados:

- direct_access_protected: vínculo canônico já existente, ativo ou inativo, que a organização não pode apropriar, sobrescrever ou apagar por inferência;
- latent_permissions_protected: ajustes existentes sem vínculo, exigindo investigação antes de conceder acesso;
- member_not_ready: integrante inativo ou primeiro acesso pendente;
- self_protected: não editar o próprio vínculo por essa via;
- company_not_active: empresa não ativa;
- contract_review_required: sem configuração comercial explícita;
- unassigned: sem vínculo nem ajustes existentes e com contrato registrado; **classificação, não autorização para gravação**, nem garantia de que qualquer módulo pode ser concedido.

Inclui versões de associação, integrante e contrato para revisão; não usa essas versões como direitos efetivos. Não retorna códigos de acesso, permissões de outras empresas, credenciais ou dados operacionais. Desvinculação organizacional não remove vínculos diretos; associação retirada deixa de ser listada. Não cria segundo catálogo, não altera guardas comerciais, RLS legada, departamentos, Dashboard, BYOK ou Cadastro atual.

Próximo portão: estabelecer proveniência de cada concessão originada na organização associada ao ID imutável do vínculo canônico, revisão de todos os escritores (inclusive legado e fence independente), concessão explícita por módulos contratados e revogação atômica com preservação das concessões diretas. Não utilizar o estado de leitura como guarda operacional. Nenhum escritor operacional foi implementado nesta revisão. Integração Auth da criação direta e comprovação da troca de senha no primeiro acesso continuam pendentes; não ativar piloto.


## Escritor operacional canônico — revisão integrada

A proveniência fica em organization_operational_links, apontando para o UUID imutável da linha de client_memberships. Não é outro sistema de autorização: papéis e códigos efetivos permanecem nas tabelas já usadas por Cadastro. O escritor SECURITY INVOKER usa o mesmo marcador transacional da migration 000211 (fence independente), sem relaxar a proteção existente. Segundo marcador privado, exclusivo de cada transação/par empresa-usuário, impede escritores legados e escritores independentes de alterar vínculos originados na organização. Não adota vínculos diretos ativos/inativos nem ajustes latentes.

Concessão inicial exige integrante ativo não interno, sem primeiro acesso pendente, empresa ativa e associação ativa da mesma organização, configuração comercial independent com membership_guard_enabled, versões atuais do vínculo/associação/contrato e permissões explícitas revisadas e contratadas. Proibidos papéis globais, acesso total, team.edit, team.view, geração paga de relatório, integrações e outros grupos mistos não revisados. Edição exige o ID do vínculo e os códigos anteriores exatos; preserva o UUID e os departamentos. Revogação exige o UUID exato, não altera outras empresas e não apaga a conta Auth. Desativar membro ou retirar cliente da organização revoga todos os vínculos originados nela correspondentes na mesma transação, com auditoria anterior/posterior; erro em qualquer etapa desfaz tudo. Constraint triggers diferidos bloqueiam desativação que deixaria concessão órfã. Configuração comercial não pode abandonar a fence enquanto houver concessões gerenciadas. Não há desativação global de organização via API nesta revisão; exige revogação prévia de seus vínculos.

A API PATCH /api/organizations/{organization_id}/members/{user_id}/companies/{client_id}/access oferece grant/edit/revoke. Além do piloto administrativo, exige ORGANIZATION_OPERATIONAL_PILOT_IDS explícito; grant/edit exigem também COMMERCIAL_ENFORCEMENT_TENANTS para o cliente. Revogação não exige a allowlist comercial. A leitura operacional retorna apenas códigos dos vínculos gerenciados pela própria organização. Integração visual com Cadastro permanece pendente. O primeiro escritor atende empresas no modo independent com a fence existente; a adoção comercial para agências licenciadas/rede precisa ser homologada sem reclassificar empresas legadas automaticamente.

**Não ativar em produção.** A allowlist comercial é configuração de processo, não garantia persistente: antes do uso real, tornar obrigatória a validação das rotas operacionais para esses vínculos mesmo em caso de remoção/erro da allowlist, revisar RLS e outros escritores/rotas, completar o primeiro acesso, conferir catálogo real e cadeia de migrations e homologar sessões autenticadas. Não tratar uma autorização SQL como prova de isolamento em todas as rotas. Sem mudança de Dashboard, BYOK, Cadastro atual ou configurações de produção.

Fixture PostgreSQL isolado executa agora as migrations reais 000206–000211 antes de 000228. Testa criação, edição com compare-and-swap, revogação por UUID, rejeição de direitos não contratados e internos, proteção de vínculo direto e ajuste latente, conflito de revisão, revogação automática por desativação e desligamento de empresa, rollback de auditoria, proteção contra escrita pelo caminho independente existente e preservação de vínculos externos. Não equivale a testar toda a cadeia de migrations nem navegador real.
