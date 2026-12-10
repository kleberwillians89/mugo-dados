\set ON_ERROR_STOP on
-- Run after organization_foundation.sql, in the same disposable database.
-- Exact canonical read columns; no business fixtures or production data.
create table if not exists public.studio_tasks(id uuid primary key,client_id text,status text,due_date date,completed_at timestamptz);
create table if not exists public.studio_task_events(id uuid primary key default gen_random_uuid(),client_id text,task_id uuid,kind text,created_at timestamptz);
create table if not exists public.studio_calendar_items(id uuid primary key,client_id text);
create table if not exists public.studio_approval_requests(id uuid primary key,client_id text);
create table if not exists public.studio_approval_events(id uuid primary key default gen_random_uuid(),client_id text,item_id uuid,request_id uuid,action text,created_at timestamptz);
grant select on public.studio_tasks,public.studio_task_events,public.studio_calendar_items,public.studio_approval_requests,public.studio_approval_events to service_role;
\ir ../../../supabase/migrations/20270202003600_000230_organization_dashboard.sql
-- Separate synthetic portfolio (four shopping units) and foreign portfolio.
insert into auth.users(id,email) values
 ('f1000000-0000-4000-8000-000000000001','dash-manager@example.test'),
 ('f1000000-0000-4000-8000-000000000002','dash-member@example.test'),
 ('f1000000-0000-4000-8000-000000000003','dash-other@example.test');
insert into public.clients(id,name,status) values
 ('dash-shop-1','Shopping Modelo 1','active'),('dash-shop-2','Shopping Modelo 2','active'),
 ('dash-shop-3','Shopping Modelo 3','active'),('dash-shop-4','Shopping Modelo 4','inactive'),
 ('dash-other','Other Portfolio','active');
insert into public.organizations(id,name) values
 ('f2000000-0000-4000-8000-000000000001','Rede Shopping Fixture'),
 ('f2000000-0000-4000-8000-000000000002','Other Fixture');
insert into public.organization_clients(organization_id,client_id) select 'f2000000-0000-4000-8000-000000000001',id from public.clients where id like 'dash-shop-%';
insert into public.organization_clients(organization_id,client_id) values ('f2000000-0000-4000-8000-000000000002','dash-other');
insert into public.organization_memberships(organization_id,user_id,role) values
 ('f2000000-0000-4000-8000-000000000001','f1000000-0000-4000-8000-000000000001','organization_manager'),
 ('f2000000-0000-4000-8000-000000000001','f1000000-0000-4000-8000-000000000002','organization_member'),
 ('f2000000-0000-4000-8000-000000000002','f1000000-0000-4000-8000-000000000003','organization_admin');
insert into public.studio_tasks(id,client_id,status,due_date,completed_at) values
 ('f3000000-0000-4000-8000-000000000001','dash-shop-1','pending','2000-01-01',null),
 ('f3000000-0000-4000-8000-000000000002','dash-shop-1','internal_review',null,null),
 ('f3000000-0000-4000-8000-000000000003','dash-shop-1','completed',null,'2026-12-01 03:00:00+00'),
 ('f3000000-0000-4000-8000-000000000004','dash-shop-1','completed',null,'2026-12-01 02:59:59+00'),
 ('f3000000-0000-4000-8000-000000000005','dash-shop-2','changes',null,null),
 ('f3000000-0000-4000-8000-000000000006','dash-shop-4','pending',null,null),
 ('f3000000-0000-4000-8000-000000000007','dash-other','pending',null,null);
insert into public.studio_task_events(client_id,task_id,kind,created_at) values
 ('dash-shop-1','f3000000-0000-4000-8000-000000000003','aprovado_interno','2026-12-01 03:00:00+00'),
 ('dash-shop-1','f3000000-0000-4000-8000-000000000003','ajuste_interno','2026-11-01 03:00:00+00'),
 ('dash-shop-2','f3000000-0000-4000-8000-000000000005','ajuste_cliente','2026-12-03 03:00:00+00'),
 ('dash-shop-1','f3000000-0000-4000-8000-000000000007','aprovado_cliente','2026-12-03 03:00:00+00'),
 ('dash-other','f3000000-0000-4000-8000-000000000007','aprovado_interno','2026-12-03 03:00:00+00');
insert into public.studio_calendar_items values ('f4000000-0000-4000-8000-000000000001','dash-shop-1');
insert into public.studio_approval_requests values ('f5000000-0000-4000-8000-000000000001','dash-shop-1');
insert into public.studio_approval_events(client_id,item_id,request_id,action,created_at) values
 ('dash-shop-1','f4000000-0000-4000-8000-000000000001','f5000000-0000-4000-8000-000000000001','aprovado','2026-12-03 03:00:00+00');
do $$ begin
 assert not has_function_privilege('anon','public.read_organization_dashboard(uuid,uuid,date)','execute');
 assert not has_function_privilege('authenticated','public.read_organization_dashboard(uuid,uuid,date)','execute');
end $$;
set role service_role;
do $$
declare a uuid:='f2000000-0000-4000-8000-000000000001'; b uuid:='f2000000-0000-4000-8000-000000000002'; mgr uuid:='f1000000-0000-4000-8000-000000000001'; result jsonb; unit jsonb;
begin
 result:=public.read_organization_dashboard(a,mgr,'2026-12-01');
 assert jsonb_array_length(result->'clients')=4;
 assert result::text not like '%dash-other%';
 assert jsonb_array_length(result->'history')=6;
 select x into unit from jsonb_array_elements(result->'clients') x where x->>'client_id'='dash-shop-1';
 assert unit->'metrics'='{"open":2,"progress":1,"approval":1,"late":1,"delivered":1,"approved":2,"changes":0}'::jsonb;
 assert (select x->'metrics'='null'::jsonb from jsonb_array_elements(result->'clients') x where x->>'client_id'='dash-shop-4');
 assert (select x->'metrics'->>'open'='0' from jsonb_array_elements(result->'clients') x where x->>'client_id'='dash-shop-3');
 assert (result->'history'->5->>'approved')='2';
 assert (result->'history'->5->>'client_changes')='1';
 assert (result->'history'->4->>'internal_changes')='1';
 begin perform public.read_organization_dashboard(b,mgr,'2026-12-01'); raise exception 'foreign portfolio allowed'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_dashboard(a,'f1000000-0000-4000-8000-000000000002','2026-12-01'); raise exception 'employee overview allowed'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_dashboard(a,'f1000000-0000-4000-8000-000000000003','2026-12-01'); raise exception 'foreign admin allowed'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_dashboard(a,mgr,'2026-12-02'); raise exception 'invalid month allowed'; exception when invalid_parameter_value then null; end;
end $$;
reset role;
update public.organization_memberships set status='inactive' where user_id='f1000000-0000-4000-8000-000000000001';
set role service_role;
do $$ begin
 begin perform public.read_organization_dashboard('f2000000-0000-4000-8000-000000000001','f1000000-0000-4000-8000-000000000001','2026-12-01'); raise exception 'revoked manager allowed'; exception when insufficient_privilege then null; end;
end $$;
reset role;
select 'organization dashboard scope and metrics assertions passed' as result;
