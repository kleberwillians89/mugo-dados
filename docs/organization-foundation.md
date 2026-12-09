# Organizações — fundação administrativa

Base #904 (5e262cc). Modelo neutro para agências, redes, franquias e empresas independentes. Reaproveita clients, client_memberships, módulos comerciais e departamentos por empresa.

Migration 000228: três tabelas inicialmente vazias. Organização é agrupamento administrativo, não tenant operacional. Uma empresa tem no máximo uma organização administrativa ativa; acessos diretos de prestadores não são alterados. Nenhuma herança de permissões. organization_admin não equivale a agency_admin, platform_admin ou client_admin. Não cria organização Mugô automaticamente nem reclassifica contas. Desativar organização deverá invalidar acesso administrativo futuro; não implica transferência automática. Sem hierarquia recursiva.

RLS sem políticas permissivas; nenhum grant a PUBLIC, anon ou authenticated; somente SELECT para service_role. Escritores futuros devem revalidar ator, organização, alvo e operação sob locks, com trilha de auditoria, prevenção de promoção global e proteção do último administrador. Não confiar em IDs enviados pelo cliente nem user_metadata. Sem alterar BYOK, IA ou fluxos atuais.

Piloto: duas organizações sintéticas, Rede Shopping com quatro unidades e outra carteira isolada. Seed iAgência de julho contém três filhos e um shopping modelo separado; confirmar inventário antes de importar. Adaptar apenas dados demonstrativos, sem usuários, credenciais, tokens, integrações ou nomes de prospectos reais.

Próximos portões: catálogo real e cadeia incremental; comandos administrativos auditáveis (provisão, atribuição, revogação, transferência); Cadastro e seletor existentes; homologação multiempresa autenticada e proteção das operações legadas; importação demonstrativa; SRM, Dashboard, Relatório e fluxos entre departamentos. Não reabrir BYOK.

Draft: não aplicar migration em produção nem liberar acessos antes de revisão e validação incremental. Teste isolado não comprova toda a cadeia nem autorização de APIs. Nenhuma mudança em produção.
