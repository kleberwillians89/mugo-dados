\set ON_ERROR_STOP on
-- Isolated fixtures only. Legacy finance tests intentionally leave fake monthly data.
-- The migration itself never deletes records and refuses any nonempty legacy table.
delete from mugo_finance_private.month_revisions where organization_id in ('f7000000-0000-4000-8000-000000000001','f7000000-0000-4000-8000-000000000002','f7000000-0000-4000-8000-000000000003');
do $$ begin
 assert not exists(select 1 from mugo_finance_private.month_revisions), 'Unexpected fixture revisions';
end $$;
insert into mugo_finance_private.additional_workforce(organization_id,user_id,active)
values ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','88888888-8888-4888-8888-888888888888',true) on conflict do nothing;
\ir ../../../supabase/migrations/20270202004100_000235_organization_operational_configuration.sql
do $$ begin
 assert not has_function_privilege('service_role','public.read_organization_finance(uuid,uuid,date)','execute');
 assert not has_function_privilege('service_role','public.save_organization_finance(uuid,uuid,date,bigint,text,jsonb)','execute');
 assert not has_function_privilege('service_role','mugo_finance_private.save_month(uuid,uuid,date,bigint,text,jsonb)','execute');
 assert not has_function_privilege('authenticated','public.read_organization_operation_config(uuid,uuid,date)','execute');
 assert not has_function_privilege('anon','public.save_organization_operation_config(uuid,uuid,date,bigint,text,jsonb)','execute');
 assert not has_table_privilege('service_role','mugo_operations_private.month_revisions','insert');
 assert not exists(select 1 from mugo_finance_private.authorities where status='active');
 assert (select count(*) from mugo_operations_private.additional_workforce)=(select count(*) from mugo_finance_private.additional_workforce);
end $$;
begin;
insert into public.organizations(id,name,explicit_management) values ('f9500000-0000-4000-8000-000000000001','Operations fixture',true);
insert into auth.users(id,email,email_confirmed_at) values
 ('f9500000-0000-4000-8000-000000000011','op-admin@example.test',now()),
 ('f9500000-0000-4000-8000-000000000012','op-manager@example.test',now()),
 ('f9500000-0000-4000-8000-000000000013','op-worker@example.test',now());
insert into public.clients(id,name,status) values ('ops-client','Operations fixture client','invitation_pending');
insert into public.organization_clients(organization_id,client_id) values ('f9500000-0000-4000-8000-000000000001','ops-client');
insert into public.organization_memberships(organization_id,user_id,role) values
 ('f9500000-0000-4000-8000-000000000001','f9500000-0000-4000-8000-000000000011','organization_admin'),
 ('f9500000-0000-4000-8000-000000000001','f9500000-0000-4000-8000-000000000012','organization_manager');
insert into mugo_operations_private.additional_workforce(organization_id,user_id) values
 ('f9500000-0000-4000-8000-000000000001','f9500000-0000-4000-8000-000000000013');
set local role service_role;
do $$
declare org uuid:='f9500000-0000-4000-8000-000000000001'; admin uuid:='f9500000-0000-4000-8000-000000000011';
 mgr uuid:='f9500000-0000-4000-8000-000000000012'; m date:='2026-12-01'; r jsonb; s jsonb; token text;
begin
 r:=public.read_organization_operation_config(org,admin,m);
 assert jsonb_array_length(r->'workers')=3 and jsonb_array_length(r->'companies')=1;
 token:=r->>'scope_token';
 s:='{"model":"agency","reviewed":true,"workers":[{"user_id":"f9500000-0000-4000-8000-000000000013","department":"Redação","weekly_minutes":2400,"allocations":[{"client_id":"ops-client","basis_points":5000}]}],"companies":[{"client_id":"ops-client","kind":"external","planned_work_count":20}]}'::jsonb;
 begin perform public.read_organization_operation_config(org,mgr,m);raise exception 'manager read';exception when insufficient_privilege then null;end;
 begin perform public.read_organization_operation_config(org,'66666666-6666-4666-8666-666666666666',m);raise exception 'global bypass';exception when insufficient_privilege then null;end;
 begin perform public.save_organization_operation_config(org,admin,m,0,token,jsonb_set(s,'{companies,0,fee_cents}','100'));raise exception 'monetary field accepted';exception when invalid_parameter_value then null;end;
 begin perform public.save_organization_operation_config(org,admin,m,0,token,jsonb_set(s,'{workers,0,remuneration_cents}','100'));raise exception 'salary accepted';exception when invalid_parameter_value then null;end;
 begin perform public.save_organization_operation_config(org,admin,m,0,token,jsonb_set(s,'{workers,0,allocations,0,client_id}','"foreign"'));raise exception 'foreign allocation accepted';exception when invalid_parameter_value then null;end;
 r:=public.save_organization_operation_config(org,admin,m,0,token,s);
 assert r->>'version'='1';
 assert public.read_organization_operation_config(org,admin,m)->'snapshot'=s;
 r:=public.read_organization_executive(org,mgr,m,true);
 assert r->'operations'->>'reviewed'='true';
 assert r->'operations'->'companies'->0->>'dedication_bps'='5000';
 assert (r->'operations'->'companies'->0->'weekly_capacity_by_department'->>'Redação')::numeric=1200;
 assert not (r->'operations' ? 'workers');
 begin perform public.save_organization_operation_config(org,admin,m,0,token,s);raise exception 'stale write accepted';exception when serialization_failure then null;end;
 begin perform public.save_organization_finance(org,admin,m,0,token,s);raise exception 'legacy write accepted';exception when insufficient_privilege then null;end;
end $$;
rollback;
select 'operational configuration and retired finance assertions passed' as result;
