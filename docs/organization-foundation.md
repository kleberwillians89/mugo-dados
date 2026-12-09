# Organizações — fundação administrativa

Base #904 (5e262cc). Modelo neutro para agências, redes, franquias e empresas independentes. Reaproveita clients, client_memberships, módulos comerciais e departamentos por empresa.

Migration 000228: três tabelas inicialmente vazias. Organização é agrupamento administrativo, não tenant operacional. Uma empresa tem no máximo uma organização administrativa ativa; acessos diretos de prestadores não são alterados. Nenhuma herança de permissões. organization_admin não equivale a agency_admin, platform_admin ou client_admin. Não cria organização Mugô automaticamente nem reclassifica contas. Desativar organização deverá invalidar acesso administrativo futuro; não implica transferência automática. Sem hierarquia recursiva.

RLS sem políticas permissivas; nenhum grant a PUBLIC, anon ou authenticated; somente SELECT nas tabelas para service_role; RPC de escopo gerencial exclusiva de service_role, SECURITY INVOKER, sem escrita. Escritores futuros devem revalidar ator, organização, alvo e operação sob locks, com trilha de auditoria, prevenção de promoção global e proteção do último administrador. Não confiar em IDs enviados pelo cliente nem user_metadata. Sem alterar BYOK, IA ou fluxos atuais.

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
