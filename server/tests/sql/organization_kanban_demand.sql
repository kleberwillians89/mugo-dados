\set ON_ERROR_STOP on
-- Reduced schemas used solely in this disposable PostgreSQL fixture.
alter table public.studio_tasks add column category text,add column assignee_user_id uuid,add column assignee_user_ids uuid[] not null default '{}';
alter table public.studio_task_events add column comment text,add column actor_id uuid;
alter table public.studio_calendar_items add column format text;
create table public.task_work_links(client_id text,task_id uuid,module text,record_id text);
create table public.studio_documents(id uuid primary key,client_id text,kind text);
grant select on public.task_work_links,public.studio_documents to service_role;
\ir ../../../supabase/migrations/20270202004200_000236_organization_kanban_demand.sql
begin;
update public.organization_memberships set status='active' where user_id='f1000000-0000-4000-8000-000000000001';
create temp table history_fixture as
select gen_random_uuid() task_id,gen_random_uuid() doc_id,d::date as work_day
from generate_series('2026-11-02'::date,'2026-11-13'::date,'1 day') d
where extract(isodow from d)<=5;
insert into public.studio_tasks(id,client_id,status,due_date,completed_at,category,assignee_user_id)
select task_id,'dash-shop-1','completed',work_day,work_day::timestamp+interval '14 hours','Redação','f1000000-0000-4000-8000-000000000001'
from history_fixture;
insert into public.studio_documents select doc_id,'dash-shop-1','roteiro' from history_fixture;
insert into public.task_work_links select 'dash-shop-1',task_id,'redacao',doc_id::text from history_fixture;
insert into public.studio_task_events(client_id,task_id,kind,created_at,comment,actor_id)
select 'dash-shop-1',task_id,'movido_manual',work_day::timestamp+interval '12 hours','pending → in_progress','f1000000-0000-4000-8000-000000000001'::uuid from history_fixture
union all select 'dash-shop-1',task_id,'enviado_interno',work_day::timestamp+interval '13 hours',null,'f1000000-0000-4000-8000-000000000001'::uuid from history_fixture;
insert into public.studio_tasks(id,client_id,status,due_date,category) values
 ('fe000000-0000-4000-8000-000000000001','dash-shop-1','pending','2026-12-15','Redação'),
 ('fe000000-0000-4000-8000-000000000002','dash-shop-1','pending','2026-12-16','Redação'),
 ('fe000000-0000-4000-8000-000000000003','dash-other','pending','2026-12-16','Redação'),
 ('fe000000-0000-4000-8000-000000000004','dash-shop-1','pending','2026-12-16','Designer');
insert into public.studio_documents values ('fe000000-0000-4000-8000-000000000010','dash-shop-1','roteiro');
insert into public.task_work_links values ('dash-shop-1','fe000000-0000-4000-8000-000000000001','redacao','fe000000-0000-4000-8000-000000000010');
set local role service_role;
do $$
declare r jsonb; x jsonb; a uuid:='f2000000-0000-4000-8000-000000000001'; mgr uuid:='f1000000-0000-4000-8000-000000000001';
begin
 r:=public.read_organization_kanban_demand(a,mgr,'2026-12-01');
 assert r->>'coverage'='partial';
 assert r::text not like '%dash-other%' and r::text not like '%actor_id%' and r::text not like '%fe000000%';
 select v into x from jsonb_array_elements(r->'rows') v where v->>'work_type'='Roteiro de vídeo';
 assert x->>'quantity'='1' and x->>'typical_minutes'='60' and x->>'samples'='10' and x->>'historical_count'='10', x::text;
 assert exists(select 1 from jsonb_array_elements(r->'rows') v where v->>'department'='Redação' and v->'work_type'='null'::jsonb and v->'typical_minutes'='null'::jsonb);
 assert exists(select 1 from jsonb_array_elements(r->'rows') v where v->'department'='null'::jsonb);
 assert public.read_organization_executive(a,mgr,'2026-12-01',false)->'kanban_demand'=r;
 begin perform public.read_organization_kanban_demand('f2000000-0000-4000-8000-000000000002',mgr,'2026-12-01');raise exception 'foreign scope accepted';exception when insufficient_privilege then null;end;
end $$;
reset role;
-- Turn one previously valid interval into an ambiguous overlapping interval.
update public.studio_task_events e set created_at=(select min(work_day)::timestamp+case when e.kind='movido_manual' then interval '12 hours' else interval '13 hours' end from history_fixture)
where e.task_id=(select task_id from history_fixture order by work_day desc limit 1);
set local role service_role;
do $$
declare r jsonb; x jsonb;
begin
 r:=public.read_organization_kanban_demand('f2000000-0000-4000-8000-000000000001','f1000000-0000-4000-8000-000000000001','2026-12-01');
 select v into x from jsonb_array_elements(r->'rows') v where v->>'work_type'='Roteiro de vídeo';
 assert x->>'samples'='8' and x->'typical_minutes'='null'::jsonb,x::text;
 assert not has_function_privilege('anon','public.read_organization_kanban_demand(uuid,uuid,date)','execute');
end $$;
rollback;
select 'Kanban demand scope, timing coverage and overlap assertions passed' as result;
