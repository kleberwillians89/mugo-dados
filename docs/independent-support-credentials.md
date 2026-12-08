# C3d.2 — fundação de recuperação de credenciais (DRAFT, NÃO APLICAR)

A senha é da identidade global, não da empresa. Nesta preparação, a operação de recuperação é deliberadamente restrita a administradores globais Mugô e a identidades locais ativas, com login gerado no namespace mgi, um único vínculo (inclusive inativos em outras empresas contam), sem papel global e sem permissões remanescentes de outras empresas. E-mail real continua com o fluxo existente. Não altera a política dos usuários legados.

A 000215 cria uma tabela privada RLS de operações com referência, empresa, ator, alvo, login, datas e desfecho. Nenhuma senha, hash de senha, token ou conteúdo de sessão. Uma única reserva pendente por identidade. A abertura revalida autorização e contrato em locks NOWAIT sobre as tabelas e sob o mesmo lock comercial das etapas anteriores; a conclusão exige os identificadores exatos da reserva e grava auditoria na mesma transação. Triggers invoker nas tabelas de vínculos e administradores globais impedem novos vínculos e alterações de vínculo/papel durante a reserva. Exclusões e desativação pura não recebem novo bloqueio (continuam sujeitas às guardas anteriores). Outras identidades não são afetadas. Não há expiração automática de reserva incerta.

O teste PostgreSQL 17 isolado encadeia 000206–000215 com migrador NOSUPERUSER: grants, RLS, contas compartilhadas, gestor vinculado, divergência de login, reserva pendente, criação de vínculo cruzado, promoção, papel global, isolamento de outras identidades, desativação/remoção, tentativa de confirmação com referência incorreta, auditoria, liberação e rollback quando falha a auditoria.

## Pendências obrigatórias antes de merge ou aplicação

- Integração do backend com o fluxo oficial de gerenciamento de identidade do Auth, verificação de identidade exata e confirmação da operação. Não existe rota ou ação de redefinição nova nesta PR.
- Revisar todos os caminhos legados que administram credenciais, inclusive os dois endpoints de senha e os casos de login sintético vinculado a outro tenant. Impedir que eles contornem a política revisada.
- Verificar concorrência entre sessões/transações separadas no ambiente equivalente ao de produção. O teste atual cobre lógica, isolamento de registros e rollback dentro de fixtures.
- Revisar privilégios reais de todos os escritores, inclusive funções de aceitação de convites. A guarda é SECURITY INVOKER e depende dos privilégios do escritor; não conceder acesso à tabela privada a usuários finais.
- Definir procedimento técnico de conciliação e liberação de operações cujo resultado não pode ser confirmado, sem repetição automática. Não prometer revogação imediata de todos os JWTs existentes após mudança de senha.
- Concluir UI sem nova página, testes backend/frontend, homologação autenticada e aprovação da migration.

Esta preparação não foi aplicada à produção. Não mesclar nem executar a migration isoladamente.
