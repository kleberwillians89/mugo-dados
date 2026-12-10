\set ON_ERROR_STOP on
-- Uses only the synthetic rows and reduced schema in organization_dashboard.sql.
alter table public.studio_tasks add column calendar_item_id uuid, add column origin_key text;
alter table public.studio_calendar_items add column status text,add column deleted_at timestamptz;
alter table public.studio_task_events add column actor_side text,add column internal boolean default false;
create table public.studio_task_deliverable_requirements(id uuid primary key default gen_random_uuid(),client_id text,task_id uuid,completed_at timestamptz);
create table public.studio_team_events(id uuid primary key default gen_random_uuid(),client_id text,item_id uuid,action text,created_at timestamptz);
grant select on public.studio_task_deliverable_requirements,public.studio_team_events to service_role;
\ir ../../../supabase/migrations/20270202003800_000232_organization_executive.sql
begin;
update public.organization_memberships set status='active' where user_id='f1000000-0000-4000-8000-000000000001';
update public.studio_tasks set calendar_item_id='f4000000-0000-4000-8000-000000000001',origin_key='calendar:fixture' where id='f3000000-0000-4000-8000-000000000003';
update public.studio_calendar_items set status='aprovado' where id='f4000000-0000-4000-8000-000000000001';
insert into public.studio_task_deliverable_requirements(client_id,task_id,completed_at) values
 ('dash-shop-1','f3000000-0000-4000-8000-000000000003','2026-12-05 03:00:00+00'),
 ('dash-shop-1','f3000000-0000-4000-8000-000000000002','2026-12-05 03:00:00+00'),
 ('dash-shop-1','f3000000-0000-4000-8000-000000000002','2026-12-06 03:00:00+00'),
 ('dash-other','f3000000-0000-4000-8000-000000000007','2026-12-05 03:00:00+00'),
 ('dash-shop-1','f3000000-0000-4000-8000-000000000007','2026-12-05 03:00:00+00');
insert into public.studio_team_events(client_id,item_id,action,created_at) values
 ('dash-shop-1','f4000000-0000-4000-8000-000000000001','ajuste_solicitado','2026-12-01 03:00:00+00'),
 ('dash-shop-1','f4000000-0000-4000-8000-000000000001','ajuste_solicitado','2026-12-06 03:00:00+00'),
 ('dash-shop-1','f4000000-0000-4000-8000-000000000001','comentario','2026-12-05 03:00:00+00'),
 ('dash-shop-1','f4000000-0000-4000-8000-000000000001','ajuste_solicitado','2026-12-01 02:59:59+00'),
 ('dash-other','f4000000-0000-4000-8000-000000000001','ajuste_solicitado','2026-12-05 03:00:00+00');
insert into public.studio_task_events(client_id,task_id,kind,actor_side,internal,created_at) values
 ('dash-shop-1','f3000000-0000-4000-8000-000000000003','ajuste_cliente','cliente',false,'2026-12-06 03:00:00+00'),
 ('dash-shop-1','f3000000-0000-4000-8000-000000000002','ajuste_cliente','cliente',false,'2026-12-06 03:00:00+00'),
 ('dash-shop-1','f3000000-0000-4000-8000-000000000002','ajuste_cliente','mugo',false,'2026-12-06 03:00:00+00'),
 ('dash-shop-1','f3000000-0000-4000-8000-000000000002','ajuste_interno','mugo',true,'2026-12-06 03:00:00+00'),
 ('dash-shop-1','f3000000-0000-4000-8000-000000000007','ajuste_cliente','cliente',false,'2026-12-06 03:00:00+00');
insert into public.studio_approval_events(client_id,item_id,request_id,action,created_at) values
 ('dash-shop-1','f4000000-0000-4000-8000-000000000001','f5000000-0000-4000-8000-000000000001','ajuste_solicitado','2026-12-06 03:00:00+00');
do $$ begin
 assert not has_function_privilege('anon','public.read_organization_executive(uuid,uuid,date)','execute');
 assert not has_function_privilege('authenticated','public.read_organization_executive(uuid,uuid,date)','execute');
end $$;
set local role service_role;
do $$
declare a uuid:='f2000000-0000-4000-8000-000000000001'; b uuid:='f2000000-0000-4000-8000-000000000002'; mgr uuid:='f1000000-0000-4000-8000-000000000001'; r jsonb; m jsonb;
begin
 r:=public.read_organization_executive(a,mgr,'2026-12-01');
 assert jsonb_array_length(r->'clients')=4;
 assert r::text not like '%dash-other%';
 select x->'metrics' into m from jsonb_array_elements(r->'clients') x where x->>'client_id'='dash-shop-1';
 assert m='{"registered_deliveries":3,"unclassified_completed_tasks":0,"registered_client_requests":3,"media_spend_cents":null,"coverage":"partial"}'::jsonb, m::text;
 assert (select x->'metrics'='null'::jsonb from jsonb_array_elements(r->'clients') x where x->>'client_id'='dash-shop-4');
 begin perform public.read_organization_executive(b,mgr,'2026-12-01'); raise exception 'foreign allowed'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_executive(a,'f1000000-0000-4000-8000-000000000002','2026-12-01'); raise exception 'member allowed'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_executive(a,mgr,'2026-12-02'); raise exception 'invalid date allowed'; exception when invalid_parameter_value then null; end;
end $$;
rollback;
select 'organization executive assertions passed' as result;
