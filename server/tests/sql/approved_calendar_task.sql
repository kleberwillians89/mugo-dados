\set ON_ERROR_STOP on
-- Throwaway PostgreSQL only. Real task tables and outbox migrations.
create role anon;
create role authenticated;
create role service_role bypassrls;
create table public.clients(id text primary key);
create table public.studio_calendar_items(id uuid primary key,client_id text references public.clients(id),title text,status text,scheduled_at timestamptz,reviewed_at timestamptz,reviewed_by text,deleted_at timestamptz);
grant select,update on public.studio_calendar_items to service_role;
\ir ../../../supabase/migrations/20261210_000089_studio_tasks.sql
\ir ../../../supabase/migrations/20261217_000096_task_approvals.sql
\ir ../../../supabase/migrations/20261218_000097_task_calendar_link.sql
alter table public.studio_tasks add column origin_key text;
create unique index studio_tasks_origin_key_idx on public.studio_tasks(client_id,origin_key) where origin_key is not null;
\ir ../../../supabase/migrations/20270131000400_000171_task_decision_outbox.sql
insert into public.clients values ('a'),('b');
insert into public.studio_calendar_items values
('10000000-0000-4000-8000-000000000001','a','Previously approved','aprovado',now(),now()-interval '1 hour','client',null),
('10000000-0000-4000-8000-000000000002','a','New approval','em_revisao',now(),null,null,null),
('10000000-0000-4000-8000-000000000003','a','Already linked','aprovado',now(),now(),'client',null),
('10000000-0000-4000-8000-000000000004','b','Other tenant','rascunho',now(),null,null,null),
('10000000-0000-4000-8000-000000000005','a','Published only','publicado',now(),null,null,null),
('10000000-0000-4000-8000-000000000006','a','Deleted','aprovado',now(),now(),'client',now()),
('10000000-0000-4000-8000-000000000007','a','Old approval','aprovado',now(),now()-interval '31 days','client',null);
insert into public.studio_tasks(client_id,title,status,calendar_item_id) values
('a','Ajuste existente','changes','10000000-0000-4000-8000-000000000003');
\ir ../../../supabase/migrations/20270202000400_000198_approved_calendar_task.sql
do $$ begin
 assert not has_function_privilege('anon','public.ensure_approved_calendar_task(text,uuid,text,boolean)','EXECUTE');
 assert not has_function_privilege('authenticated','public.ensure_approved_calendar_task(text,uuid,text,boolean)','EXECUTE');
 assert has_function_privilege('service_role','public.ensure_approved_calendar_task(text,uuid,text,boolean)','EXECUTE');
end $$;
set role service_role;
do $$ declare
  first_id uuid:='10000000-0000-4000-8000-000000000001';
  new_id uuid:='10000000-0000-4000-8000-000000000002';
  linked_id uuid:='10000000-0000-4000-8000-000000000003';
  r jsonb; job jsonb; original_task uuid;
begin
  assert (select count(*)=2 from public.studio_tasks);
  assert (select t.status='completed' and t.completed_at=i.reviewed_at and t.approved_at=i.reviewed_at and not t.visible_to_client from public.studio_tasks t join public.studio_calendar_items i on i.id=t.calendar_item_id where i.id=first_id);
  assert (select count(*)=1 from public.studio_task_events);
  r:=public.ensure_approved_calendar_task('b',first_id);
  assert not (r->>'created')::boolean;
  r:=public.ensure_approved_calendar_task('a',first_id);
  assert not (r->>'created')::boolean;
  update public.studio_calendar_items set status='aprovado',reviewed_at=now() where id=new_id;
  job:=public.enqueue_studio_task_sync('a','calendar_sync','new-approval',jsonb_build_object('item_id',new_id,'target','completed','actor_name','Cliente','by_client',true));
  r:=public.process_calendar_task_sync((job->>'id')::uuid);
  assert r->>'result'='created' and r->>'status'='sent';
  assert (select count(*)=1 from public.studio_tasks where calendar_item_id=new_id and status='completed');
  assert (select count(*)=1 from public.studio_task_events where task_id=(r->>'task_id')::uuid);
  perform public.process_calendar_task_sync((job->>'id')::uuid);
  job:=public.enqueue_studio_task_sync('a','calendar_sync','replay-approval',jsonb_build_object('item_id',new_id,'target','completed','actor_name','Cliente','by_client',true));
  perform public.process_calendar_task_sync((job->>'id')::uuid);
  assert (select count(*)=1 from public.studio_tasks where calendar_item_id=new_id);
  select id into original_task from public.studio_tasks where calendar_item_id=linked_id;
  job:=public.enqueue_studio_task_sync('a','calendar_sync','existing-adjustment',jsonb_build_object('item_id',linked_id,'target','completed','actor_name','Cliente','by_client',true));
  r:=public.process_calendar_task_sync((job->>'id')::uuid);
  assert r->>'result'='updated' and (r->>'task_id')::uuid=original_task;
  assert (select status='completed' from public.studio_tasks where id=original_task);
  assert (select count(*)=3 from public.studio_tasks);
end $$;
reset role;
select 'approved_calendar_task_ok';
