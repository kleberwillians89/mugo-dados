\set ON_ERROR_STOP on
-- Uses only the synthetic rows and reduced schema in organization_dashboard.sql.
alter table public.studio_tasks add column calendar_item_id uuid, add column origin_key text;
alter table public.studio_calendar_items add column status text,add column deleted_at timestamptz;
alter table public.studio_task_events add column actor_side text,add column internal boolean default false;
create table public.studio_task_deliverable_requirements(id uuid primary key default gen_random_uuid(),client_id text,task_id uuid,completed_at timestamptz);
create table public.studio_team_events(id uuid primary key default gen_random_uuid(),client_id text,item_id uuid,action text,created_at timestamptz);
grant select on public.studio_task_deliverable_requirements,public.studio_team_events to service_role;
-- Reduced integration schemas: no credentials, external calls or real accounts.
create table public.integration_connections(id uuid primary key,client_id text,provider text,status text,metadata jsonb);
create table public.meta_connections(id uuid primary key,client_id text,platform text,connection_type text,ad_account_id text,is_active boolean,requires_reauth boolean,status text);
create table public.google_ads_daily_stats(client_id text,connection_id uuid,customer_id text,stat_date date,cost numeric);
create table public.ad_account_daily_stats(client_id text,connection_id uuid,ad_account_id text,stat_date date,spend numeric);
grant select on public.integration_connections,public.meta_connections,public.google_ads_daily_stats,public.ad_account_daily_stats to service_role;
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
insert into public.integration_connections values
 ('f8000000-0000-4000-8000-000000000001','dash-shop-1','google_ads','connected','{"google_ads_customer_id":"111","google_ads_accounts_cache":[{"customer_id":"111","currency_code":"BRL","is_manager":false}]}'),
 ('f8000000-0000-4000-8000-000000000002','dash-shop-1','meta','connected','{"selected_ad_account_id":"act_222","accessible_ad_accounts":[{"ad_account_id":"act_222","currency":"BRL"}]}'),
 ('f8000000-0000-4000-8000-000000000003','dash-shop-2','google_ads','connected','{"google_ads_customer_id":"333","google_ads_accounts_cache":[{"customer_id":"333","currency_code":"USD","is_manager":false}]}'),
 ('f8000000-0000-4000-8000-000000000004','dash-other','google_ads','connected','{"google_ads_customer_id":"444","google_ads_accounts_cache":[{"customer_id":"444","currency_code":"BRL","is_manager":false}]}');
insert into public.meta_connections values
 ('f8100000-0000-4000-8000-000000000001','dash-shop-1','meta_ads','paid','act_222',true,false,'active');
insert into public.google_ads_daily_stats values
 ('dash-shop-1','f8000000-0000-4000-8000-000000000001','111','2026-12-01',100.25),
 ('dash-shop-1','f8000000-0000-4000-8000-000000000001','111','2026-12-02',200.10),
 ('dash-shop-1','f8000000-0000-4000-8000-000000000001','111','2026-11-30',999),
 ('dash-shop-1','f8000000-0000-4000-8000-000000000001','999','2026-12-02',999),
 ('dash-shop-1','f8000000-0000-4000-8000-000000000004','111','2026-12-02',999),
 ('dash-shop-2','f8000000-0000-4000-8000-000000000003','333','2026-12-01',999),
 ('dash-other','f8000000-0000-4000-8000-000000000004','444','2026-12-01',999);
insert into public.ad_account_daily_stats values
 ('dash-shop-1','f8100000-0000-4000-8000-000000000001','act_222','2026-12-01',450.75),
 ('dash-shop-1','f8100000-0000-4000-8000-000000000001','act_999','2026-12-01',999);
do $$ begin
 assert not has_function_privilege('anon','public.read_organization_executive(uuid,uuid,date,boolean)','execute');
 assert not has_function_privilege('authenticated','public.read_organization_executive(uuid,uuid,date,boolean)','execute');
end $$;
set local role service_role;
do $$
declare a uuid:='f2000000-0000-4000-8000-000000000001'; b uuid:='f2000000-0000-4000-8000-000000000002'; mgr uuid:='f1000000-0000-4000-8000-000000000001'; r jsonb; m jsonb;
begin
 r:=public.read_organization_executive(a,mgr,'2026-12-01');
 assert jsonb_array_length(r->'clients')=4;
 assert r::text not like '%dash-other%';
 select x->'metrics' into m from jsonb_array_elements(r->'clients') x where x->>'client_id'='dash-shop-1';
 assert m='{"registered_deliveries":3,"unclassified_completed_tasks":0,"registered_client_requests":3,"media_spend_cents":null,"coverage":"partial","observed_media":{"meta_cents":null,"google_cents":null}}'::jsonb, m::text;
 r:=public.read_organization_executive(a,mgr,'2026-12-01',true);
 assert (select x->'metrics'->'observed_media'='{"meta_cents":null,"google_cents":null}'::jsonb from jsonb_array_elements(r->'clients') x where x->>'client_id'='dash-shop-1');
 assert (select x->'metrics'='null'::jsonb from jsonb_array_elements(r->'clients') x where x->>'client_id'='dash-shop-4');
 begin perform public.read_organization_executive(b,mgr,'2026-12-01'); raise exception 'foreign allowed'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_executive(a,'f1000000-0000-4000-8000-000000000002','2026-12-01'); raise exception 'member allowed'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_executive(a,mgr,'2026-12-02'); raise exception 'invalid date allowed'; exception when invalid_parameter_value then null; end;
end $$;
reset role;
-- Synthetic fixture only: authorize financial read independently of manager.
insert into mugo_finance_private.authorities(organization_id,user_id,access_level,authorized_by) values
 ('f2000000-0000-4000-8000-000000000001','f1000000-0000-4000-8000-000000000001','read','66666666-6666-4666-8666-666666666666');
set local role service_role;
do $$
declare r jsonb;
begin
 r:=public.read_organization_executive('f2000000-0000-4000-8000-000000000001','f1000000-0000-4000-8000-000000000001','2026-12-01',true);
 assert (select x->'metrics'->'observed_media'='{"meta_cents":45075,"google_cents":30035}'::jsonb from jsonb_array_elements(r->'clients') x where x->>'client_id'='dash-shop-1');
 assert (select x->'metrics'->'observed_media'->'google_cents'='null'::jsonb from jsonb_array_elements(r->'clients') x where x->>'client_id'='dash-shop-2');
end $$;
reset role;
-- An account shared by two authorized companies is ambiguous, not revenue
-- or spend that can be attributed twice.
update public.integration_connections set metadata='{"google_ads_customer_id":"111","google_ads_accounts_cache":[{"customer_id":"111","currency_code":"BRL","is_manager":false}]}' where client_id='dash-shop-2';
set local role service_role;
do $$
declare r jsonb;
begin
 r:=public.read_organization_executive('f2000000-0000-4000-8000-000000000001','f1000000-0000-4000-8000-000000000001','2026-12-01',true);
 assert (select x->'metrics'->'observed_media'->'google_cents'='null'::jsonb from jsonb_array_elements(r->'clients') x where x->>'client_id'='dash-shop-1');
end $$;
rollback;
select 'organization executive assertions passed'  as result;
