-- Admit only the new explicit report generation permission.
-- Existing memberships, grants, RLS and access policies remain unchanged.
BEGIN;
ALTER TABLE public.client_member_permissions
  DROP CONSTRAINT IF EXISTS client_member_permissions_permission_code_check;
ALTER TABLE public.client_member_permissions
  ADD CONSTRAINT client_member_permissions_permission_code_check
  CHECK (permission_code ~ '^[a-z_]+[.](view|edit)$'
         OR permission_code IN ('tasks.all', 'tasks.approve', 'social_report.generate'));
NOTIFY pgrst, 'reload schema';
COMMIT;
