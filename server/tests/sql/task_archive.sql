-- Fixture isolada: contratos externos mínimos; migrations reais de tarefas/histórico/transição.
\set ON_ERROR_STOP on
create role anon;
create role authenticated;
create role service_role bypassrls;
create table public.clients (id text primary key);
grant select, update on public.clients to service_role;
\ir ../../../supabase/migrations/20261210_000089_studio_tasks.sql
\ir ../../../supabase/migrations/20261217_000096_task_approvals.sql
\ir ../../../supabase/migrations/20270131000300_000170_task_transition_history.sql
\ir ../../../supabase/migrations/20270201000200_000174_atomic_task_transition.sql
alter table public.studio_tasks add column calendar_item_id uuid, add column assignee_user_id uuid,
  add column assignee_user_ids uuid[] not null default '{}', add column assignee_names text[] not null default '{}';
-- Apenas a relação de versões consultada pelo arquivo. A aprovação não é reimplementada.
create table public.studio_task_deliverable_versions (client_id text, task_id uuid, status text);
alter table public.studio_task_deliverable_versions enable row level security;
grant select on public.studio_task_deliverable_versions to service_role;
insert into public.clients values ('a'), ('b');
insert into public.studio_tasks(id,client_id,title,status,completed_at,notes,deliverable_url) values
 ('00000000-0000-4000-8000-000000000001','a','antiga','completed',now()-interval '7 days','histórico','https://example.test/delivery'),
 ('00000000-0000-4000-8000-000000000002','a','recente','completed',now()-interval '6 days',null,null),
 ('00000000-0000-4000-8000-000000000003','a','interna','internal_review',now()-interval '60 days',null,null),
 ('00000000-0000-4000-8000-000000000004','a','cliente','client_review',now()-interval '60 days',null,null),
 ('00000000-0000-4000-8000-000000000005','a','sem data','completed',null,null,null),
 ('00000000-0000-4000-8000-000000000006','b','outra empresa','completed',now()-interval '40 days',null,null),
 ('00000000-0000-4000-8000-000000000007','a','versão pendente','completed',now()-interval '60 days',null,null);
insert into public.studio_task_deliverable_versions values ('a','00000000-0000-4000-8000-000000000007','pending');
\ir ../../../supabase/migrations/20270201001300_000185_task_archive.sql
begin;
-- Exatamente sete dias; referência única de now() em transação para os próximos limites.
update public.studio_tasks set completed_at = now()-interval '7 days' where title='antiga';
do $$ begin
  assert (select task_archive_days=7 from public.clients where id='a');
  assert (select count(*)=7 from public.studio_task_board);
  assert (select count(*)=2 from public.studio_task_board where is_archived);
  assert not exists(select 1 from public.studio_task_board where status in ('internal_review','client_review') and is_archived);
  assert (select is_archived=false from public.studio_task_board where title='sem data');
  assert (select is_archived=false from public.studio_task_board where title='versão pendente');
  begin
    perform public.archive_studio_task('a','00000000-0000-4000-8000-000000000003',null);
    raise exception 'expected STAGE_INVALID';
  exception when others then if sqlerrm <> 'STAGE_INVALID' then raise; end if; end;
  begin
    perform public.archive_studio_task('a','00000000-0000-4000-8000-000000000007',null);
    raise exception 'expected REVIEW_PENDING';
  exception when others then if sqlerrm <> 'REVIEW_PENDING' then raise; end if; end;
  begin
    perform public.archive_studio_task('b','00000000-0000-4000-8000-000000000001',null);
    raise exception 'expected TASK_NOT_FOUND';
  exception when others then if sqlerrm <> 'TASK_NOT_FOUND' then raise; end if; end;
end $$;
update public.clients set task_archive_days=15 where id='a';
update public.studio_tasks set completed_at=now()-interval '15 days' where title='antiga';
do $$ begin assert (select is_archived from public.studio_task_board where title='antiga'); end $$;
update public.clients set task_archive_days=30 where id='a';
do $$ begin assert (select not is_archived from public.studio_task_board where title='antiga'); end $$;
update public.studio_tasks set completed_at=now()-interval '30 days' where title='antiga';
do $$ begin assert (select is_archived from public.studio_task_board where title='antiga'); end $$;
update public.clients set task_archive_days=0 where id='a';
select public.archive_studio_task('a','00000000-0000-4000-8000-000000000002',null);
select public.archive_studio_task('a','00000000-0000-4000-8000-000000000002',null);
do $$ begin
  assert (select not is_archived from public.studio_task_board where title='antiga');
  assert (select is_archived from public.studio_task_board where title='recente');
  assert (select is_archived from public.studio_task_board where client_id='b');
  assert (select count(*)=1 from public.studio_task_events where comment='Tarefa arquivada manualmente.');
  assert (select notes='histórico' and deliverable_url='https://example.test/delivery' from public.studio_tasks where title='antiga');
  assert not has_function_privilege('anon','public.archive_studio_task(text,uuid,uuid)','execute');
  assert not has_function_privilege('authenticated','public.archive_studio_task(text,uuid,uuid)','execute');
  assert not has_table_privilege('authenticated','public.studio_task_board','select');
  assert (select relrowsecurity from pg_class where oid='public.studio_tasks'::regclass);
end $$;
set local role service_role;
select public.transition_studio_task('a','00000000-0000-4000-8000-000000000002','completed','in_progress',null,'Equipe','mugo',true);
reset role;
do $$ begin
  assert (select status='in_progress' and archived_at is null and completed_at is null and archive_reopened_at is not null from public.studio_tasks where title='recente');
  assert (select not is_archived from public.studio_task_board where title='recente');
  assert (select count(*)=7 from public.studio_tasks);
  assert (select count(*)=1 from public.studio_task_events where kind='reaberto');
end $$;
rollback;
