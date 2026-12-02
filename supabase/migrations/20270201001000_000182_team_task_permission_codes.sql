-- Admite somente os dois códigos de Tarefas já presentes no catálogo da aplicação.
-- Não altera usuários, vínculos, permissões ou dados existentes.
BEGIN;
ALTER TABLE public.client_member_permissions
  DROP CONSTRAINT IF EXISTS client_member_permissions_permission_code_check;
ALTER TABLE public.client_member_permissions
  ADD CONSTRAINT client_member_permissions_permission_code_check
  CHECK (permission_code ~ '^[a-z_]+[.](view|edit)$'
         OR permission_code IN ('tasks.all', 'tasks.approve'));
NOTIFY pgrst, 'reload schema';
COMMIT;
