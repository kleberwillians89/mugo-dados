# Cadastro administrativo: homologação e migration 000182

Procedimento preparado para revisão. Não executar em produção nem modificar contas existentes sem autorização específica. A migration é `20270201001000_000182_team_task_permission_codes.sql`; não executar outras migrations ou reparar versões históricas junto com ela.

## Preflight somente leitura no ambiente alvo

Confirme projeto, ambiente, backup, versão implantada e o conteúdo exato da migration. Consulte o ledger individualmente e verifique se a constraint ainda é a esperada:

```sql
SELECT version, name FROM supabase_migrations.schema_migrations
WHERE version = '20270201001000';

SELECT c.conname, pg_get_constraintdef(c.oid), c.convalidated
FROM pg_constraint c
WHERE c.conrelid = 'public.client_member_permissions'::regclass
  AND c.contype = 'c';

SELECT permission_code, count(*) FROM public.client_member_permissions
WHERE permission_code !~ '^[a-z_]+[.](view|edit)$'
GROUP BY permission_code ORDER BY permission_code;
```

Confirme também RLS, políticas e privilégios da tabela e compare com o preflight e a cópia isolada. Se o ledger já contiver a versão, o schema divergir, houver códigos inesperados, ou houver outra migration pendente no lote, interrompa: não reaplique, não repare o ledger por suposição e não use um `db push` que aplique um lote não revisado.

Após aprovação humana, aplicar **somente** o arquivo 000182 pelo mecanismo de migrations do projeto, com o registro individual da versão; antes, revisar o comando e seu dry-run para confirmar que não inclui outros arquivos. Reconsultar ledger e definição da constraint, RLS, políticas e privilégios. Se o SQL tiver sido aplicado mas o registro falhar, interromper e reconciliar apenas após revisão e autorização explícitas; não reexecutar cegamente nem fazer repair preventivo. O rollback precisa verificar primeiro a existência de registros `tasks.approve` e `tasks.all`: remover o suporte da constraint com esses dados presentes falha ou exigiria alteração de dados, que não está autorizada.

## Homologação isolada

Usar projeto Supabase/Auth e frontend/backend isolados, contas e dados sintéticos, sem credenciais reais e com todas as saídas externas bloqueadas e comprovadas antes do teste. Aplicar a migration somente nesse projeto de teste. Com administrador autorizado, criar um usuário real de teste com senha conhecida apenas pelo executor e permissões limitadas; confirmar sucesso, associação ativa ao tenant correto e entrada imediata. Alterar a senha em perfil; encerrar a sessão e conferir que a senha nova entra e a anterior é recusada. Testar redefinição administrativa, conta compartilhada, outra empresa e ator sem autorização; confirmar preservação dos vínculos existentes. Não registrar senhas, tokens ou dados pessoais nos resultados. Uma conta com identidade fictícia não deve ser provisionada enquanto o isolamento de saídas não estiver comprovado e a identificação de demonstração não for verificada no backend.

## Recuperação de vínculos inativos

Não executar reparo em massa nem confirmar ou alterar automaticamente contas preexistentes. Após aplicação autorizada e verificação da migration, um administrador autorizado deve identificar individualmente o vínculo no tenant correto, conferir identidade e propriedade da conta, revisar permissões e ativá-lo pelo fluxo administrativo existente. Se a conta for compartilhada, respeitar as proteções de alteração de senha e demais empresas. Caso a titularidade ou senha sejam desconhecidas, interromper e seguir o fluxo apropriado; não confirmar a conta nem redefinir credenciais por suposição. Registrar a ação e validar o acesso com o titular, sem guardar senhas.

## Pendências de segurança para homologação

O provisionamento administrativo confirma o endereço no Auth para permitir login, mas isso não comprova titularidade. Antes de habilitar recuperação autônoma por e-mail para essas contas, é necessário um mecanismo confiável de verificação de titularidade que não dependa de `email_confirmed_at`; a interface de recuperação não é um bloqueio suficiente à API do provedor. Até essa proteção estar implementada e validada, a PR não está pronta para implantação.

A migration `20270201001100_000183_protect_last_client_admin.sql` adiciona uma verificação transacional ao estado final do tenant após remoção, desativação ou rebaixamento. Validar no ambiente alvo a existência de um administrador ativo por empresa, a integridade da migration 000083 e a ausência da versão 20270201001100 no ledger antes de qualquer aplicação autorizada. A migration não reclassifica ou corrige dados legados. Ela requer isolamento READ COMMITTED e recusa alterações relevantes sob isolamento mais forte para evitar verificações em snapshot antigo. A exclusão integral de empresa na mesma transação continua permitida.

A segurança dos ambientes de demonstração é independente do cadastro: não realizar testes de publicação ou disparos reais até que o isolamento técnico de integrações e saídas esteja comprovado para operações manuais, agendadas e automáticas.
