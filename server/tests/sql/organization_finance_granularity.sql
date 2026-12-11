\set ON_ERROR_STOP on
\ir ../../../supabase/migrations/20270202003900_000233_organization_finance_granularity.sql
begin;
do $$ begin
 assert not has_function_privilege('service_role','mugo_finance_private.read_month_full(uuid,uuid,date)','execute');
 assert not has_function_privilege('authenticated','mugo_finance_private.read_month(uuid,uuid,date)','execute');
 assert not has_function_privilege('anon','public.read_organization_finance(uuid,uuid,date)','execute');
end $$;
-- A real-shaped synthetic revision with individual payroll, allocations and a confidential expense description.
set local role service_role;
do $$
declare a uuid:='f7000000-0000-4000-8000-000000000001'; writer uuid:='f6000000-0000-4000-8000-000000000003'; m date:=date_trunc('month',now() at time zone 'America/Sao_Paulo')::date; r jsonb; snap jsonb;
begin
 r:=public.read_organization_finance(a,writer,m);
 assert r->>'access_level'='write';
 snap:=jsonb_build_object('month',m,'management_model','agency','roster_reviewed',true,
  'companies',jsonb_build_array(jsonb_build_object('client_id','finance-current-b','kind','external','fee_cents',1000000,'other_direct_cost_cents',23000,'other_direct_cost_items',jsonb_build_array(jsonb_build_object('category','Serviços','description','private-expense-fixture','amount_cents',23000)))),
  'workers',jsonb_build_array(jsonb_build_object('user_id',writer,'kind','employee','remuneration_cents',432109,'total_cost_cents',654321,'department','private-department','allocations',jsonb_build_array(jsonb_build_object('client_id','finance-current-b','basis_points',10000)))));
 perform public.save_organization_finance(a,writer,m,(r->>'version')::bigint,r->>'scope_token',snap);
end $$;
reset role;
set local role service_role;
do $$
declare a uuid:='f7000000-0000-4000-8000-000000000001'; manager uuid:='f6000000-0000-4000-8000-000000000001'; m date:=date_trunc('month',now() at time zone 'America/Sao_Paulo')::date; r jsonb;
begin
 r:=public.read_organization_finance(a,manager,m);
 assert r->>'access_level'='read' and r->>'writable'='false';
 assert r::text like '%432109%' and r::text like '%private-expense-fixture%';
end $$;
reset role;
update mugo_finance_private.authorities set access_level='aggregate' where user_id='f6000000-0000-4000-8000-000000000001';
set local role service_role;
do $$
declare a uuid:='f7000000-0000-4000-8000-000000000001'; b uuid:='f7000000-0000-4000-8000-000000000002'; manager uuid:='f6000000-0000-4000-8000-000000000001'; writer uuid:='f6000000-0000-4000-8000-000000000003'; m date:=date_trunc('month',now() at time zone 'America/Sao_Paulo')::date; r jsonb;
begin
 r:=public.read_organization_finance(a,manager,m);
 assert r->>'access_level'='aggregate' and r->>'writable'='false';
 assert r->>'scope_token'=repeat('0',32);
 assert r->'workers'='[]'::jsonb and r->'snapshot'->'workers'='[]'::jsonb;
 assert r->'snapshot'->>'roster_reviewed'='false';
 assert r->'snapshot'->'companies'->0->>'fee_cents'='1000000';
 assert r->'snapshot'->'companies'->0->>'other_direct_cost_cents'='23000';
 assert r::text not like '%432109%' and r::text not like '%654321%' and r::text not like '%private-expense-fixture%' and r::text not like '%private-department%' and r::text not like '%'||writer::text||'%';
 assert r::text not like '%finance-client-b%';
 begin perform mugo_finance_private.read_month_full(a,manager,m); raise exception 'bypass allowed'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_finance(b,manager,m); raise exception 'foreign read allowed'; exception when insufficient_privilege then null; end;
 begin perform public.save_organization_finance(a,manager,m,(r->>'version')::bigint,r->>'scope_token',r->'snapshot'); raise exception 'aggregate write allowed'; exception when insufficient_privilege then null; end;
 r:=public.read_organization_finance(a,manager,'2025-12-01');
 assert r->>'access_level'='aggregate' and r->'workers'='[]'::jsonb;
end $$;
reset role;
update mugo_finance_private.authorities set status='inactive' where user_id='f6000000-0000-4000-8000-000000000001';
set local role service_role;
do $$ begin
 begin perform public.read_organization_finance('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000001','2025-12-01'); raise exception 'revoked read allowed'; exception when insufficient_privilege then null; end;
end $$;
rollback;
select 'financial granularity assertions passed' as result;
