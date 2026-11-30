-- Somente leitura: conferir a estrutura e o ledger antes de qualquer intervenção.
select version, name from supabase_migrations.schema_migrations
where version = '20270126' or name like '%000139%';

select column_name, data_type, is_nullable, column_default
from information_schema.columns
where table_schema = 'public' and table_name = 'studio_content_matrices'
  and column_name in ('brief_id', 'brief_snapshot', 'target_count', 'approval_status', 'approval_version')
order by column_name;

select to_regclass('public.studio_matrix_approval_events') as approval_events,
       to_regclass('public.studio_content_matrices_brief_idx') as brief_index,
       to_regclass('public.studio_matrix_approval_events_matrix_idx') as events_index;

select c.relrowsecurity, r.rolname, has_table_privilege(r.oid, c.oid, 'SELECT') as can_select,
       has_table_privilege(r.oid, c.oid, 'INSERT') as can_insert
from pg_class c cross join pg_roles r
where c.oid = to_regclass('public.studio_matrix_approval_events')
  and r.rolname in ('anon', 'authenticated', 'service_role');
