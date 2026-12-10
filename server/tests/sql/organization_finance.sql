\set ON_ERROR_STOP on
\ir ../../../supabase/migrations/20270202003700_000231_organization_finance.sql
-- Existing foundation fixtures, plus an independent, synthetic portfolio.
do $$
begin
 assert not has_schema_privilege('anon','mugo_finance_private','USAGE');
 assert not has_schema_privilege('authenticated','mugo_finance_private','USAGE');
 assert has_schema_privilege('service_role','mugo_finance_private','USAGE');
 assert (select count(*)=3 from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='mugo_finance_private' and c.relkind='r' and c.relrowsecurity);
 assert not has_table_privilege('authenticated','mugo_finance_private.month_revisions','SELECT');
 assert not has_table_privilege('service_role','mugo_finance_private.month_revisions','SELECT,INSERT,UPDATE,DELETE');
 assert not has_function_privilege('service_role','mugo_finance_private.has_authority(uuid,uuid,boolean)','EXECUTE');
 assert not has_function_privilege('anon','mugo_finance_private.has_authority(uuid,uuid,boolean)','EXECUTE');
 assert not has_function_privilege('authenticated','mugo_finance_private.has_authority(uuid,uuid,boolean)','EXECUTE');
 assert (select count(*)=0 from mugo_finance_private.authorities);
 assert (select count(*)=0 from mugo_finance_private.month_revisions);
end $$;
insert into auth.users(id,email) values ('f6000000-0000-4000-8000-000000000001','finance-manager@example.test'),('f6000000-0000-4000-8000-000000000002','finance-member@example.test');
insert into public.organizations(id,name) values ('f7000000-0000-4000-8000-000000000001','Finance A'),('f7000000-0000-4000-8000-000000000002','Finance B');
insert into public.organization_memberships(organization_id,user_id,role) values
 ('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000001','organization_manager'),
 ('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000002','organization_member');
do $$ begin
 assert not mugo_finance_private.has_authority('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000001',false);
 assert not mugo_finance_private.has_authority('f7000000-0000-4000-8000-000000000001','66666666-6666-4666-8666-666666666666',false);
end $$;
insert into mugo_finance_private.authorities(organization_id,user_id,access_level,authorized_by) values
 ('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000001','read','66666666-6666-4666-8666-666666666666'),
 ('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000002','write','66666666-6666-4666-8666-666666666666'),
 ('f7000000-0000-4000-8000-000000000001','66666666-6666-4666-8666-666666666666','write','66666666-6666-4666-8666-666666666666');
do $$ begin
 assert mugo_finance_private.has_authority('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000001',false);
 assert not mugo_finance_private.has_authority('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000001',true);
 assert not mugo_finance_private.has_authority('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000002',true);
 assert not mugo_finance_private.has_authority('f7000000-0000-4000-8000-000000000002','f6000000-0000-4000-8000-000000000001',false);
 assert mugo_finance_private.has_authority('f7000000-0000-4000-8000-000000000001','66666666-6666-4666-8666-666666666666',true);
 assert not mugo_finance_private.has_authority('f7000000-0000-4000-8000-000000000002','66666666-6666-4666-8666-666666666666',false);
end $$;
update public.organization_memberships set status='inactive' where user_id='f6000000-0000-4000-8000-000000000001';
update mugo_finance_private.authorities set status='inactive' where user_id='66666666-6666-4666-8666-666666666666';
do $$ begin
 assert not mugo_finance_private.has_authority('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000001',false);
 assert not mugo_finance_private.has_authority('f7000000-0000-4000-8000-000000000001','66666666-6666-4666-8666-666666666666',true);
end $$;
select 'financial authority isolation passed' as result;

-- Explicit writer on A only; revisions and scope protection.
insert into auth.users(id,email) values ('f6000000-0000-4000-8000-000000000003','finance-writer@example.test');
insert into public.organization_memberships(organization_id,user_id,role) values ('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000003','organization_admin');
insert into mugo_finance_private.authorities(organization_id,user_id,access_level,authorized_by) values ('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000003','write','66666666-6666-4666-8666-666666666666');
insert into public.clients(id,name) values ('finance-client-a','Finance client A'),('finance-client-b','Finance client B');
insert into public.organization_clients(organization_id,client_id) values ('f7000000-0000-4000-8000-000000000001','finance-client-a'),('f7000000-0000-4000-8000-000000000002','finance-client-b');
set role service_role;
do $$
declare a uuid:='f7000000-0000-4000-8000-000000000001'; b uuid:='f7000000-0000-4000-8000-000000000002'; actor uuid:='f6000000-0000-4000-8000-000000000003'; m date:='2025-12-01'; r jsonb; snap jsonb:='{"month":"2025-12-01","roster_reviewed":true,"companies":[{"client_id":"finance-client-a","kind":"external","fee_cents":100000,"other_direct_cost_cents":0}],"workers":[]}';
begin
 r:=public.read_organization_finance(a,actor,m);
 assert r->>'version'='0' and r->>'writable'='true';
 assert r::text not like '%finance-client-b%';
 r:=public.save_organization_finance(a,actor,m,0,public.read_organization_finance(a,actor,m)->>'scope_token',snap);
 assert r->>'version'='1';
 assert public.read_organization_finance(a,actor,m)->'snapshot'=snap;
 r:=public.save_organization_finance(a,actor,m,1,public.read_organization_finance(a,actor,m)->>'scope_token',jsonb_set(snap,'{companies,0,fee_cents}','200000'));
 assert r->>'version'='2';
 begin perform public.save_organization_finance(a,actor,m,1,public.read_organization_finance(a,actor,m)->>'scope_token',snap); raise exception 'stale revision accepted'; exception when serialization_failure then null; end;
 begin perform public.save_organization_finance(a,actor,m,2,public.read_organization_finance(a,actor,m)->>'scope_token',jsonb_set(snap,'{companies,0,client_id}','"finance-client-b"')); raise exception 'foreign company accepted'; exception when insufficient_privilege then null; end;
 begin perform public.save_organization_finance(a,actor,m,2,public.read_organization_finance(a,actor,m)->>'scope_token',jsonb_set(snap,'{workers}','[{"user_id":"77777777-7777-4777-8777-777777777777","allocations":[]}]')); raise exception 'foreign worker accepted'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_finance(b,actor,m); raise exception 'foreign read accepted'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_finance(a,'66666666-6666-4666-8666-666666666666',m); raise exception 'revoked global read accepted'; exception when insufficient_privilege then null; end;
end $$;
reset role;
do $$ begin
 assert (select snapshot->'companies'->0->>'fee_cents'='100000' from mugo_finance_private.month_revisions where version=1);
 assert (select count(*)=2 from mugo_finance_private.month_revisions);
 assert not has_function_privilege('authenticated','public.read_organization_finance(uuid,uuid,date)','EXECUTE');
 assert not has_function_privilege('anon','public.save_organization_finance(uuid,uuid,date,bigint,text,jsonb)','EXECUTE');
end $$;
update public.organization_clients set status='inactive' where client_id='finance-client-a';
set role service_role;
do $$
declare a uuid:='f7000000-0000-4000-8000-000000000001'; actor uuid:='f6000000-0000-4000-8000-000000000003'; m date:='2025-12-01'; r jsonb;
begin
 r:=public.read_organization_finance(a,actor,m);
 assert r->>'writable'='false' and r->>'version'='2';
 assert r->'companies'->0->>'client_id'='finance-client-a';
 begin perform public.save_organization_finance(a,actor,m,2,public.read_organization_finance(a,actor,m)->>'scope_token',r->'snapshot'); raise exception 'stale scope write accepted'; exception when serialization_failure then null; end;
end $$;
reset role;
select 'financial append-only revisions and scope checks passed';

-- Current-month changes: prior eligible entities remain historical for that
-- month, newly active ones are included, and stale composition is rejected.
insert into public.clients(id,name) values ('finance-current-a','Current A'),('finance-current-b','Current B');
insert into public.organization_clients(organization_id,client_id) values ('f7000000-0000-4000-8000-000000000001','finance-current-a');
set role service_role;
do $$
declare a uuid:='f7000000-0000-4000-8000-000000000001'; actor uuid:='f6000000-0000-4000-8000-000000000003'; m date:=date_trunc('month',now() at time zone 'America/Sao_Paulo')::date; r jsonb; snap jsonb;
begin
 r:=public.read_organization_finance(a,actor,m);
 snap:=jsonb_build_object('month',m,'roster_reviewed',true,'companies',jsonb_build_array(jsonb_build_object('client_id','finance-current-a','fee_cents',90000)),'workers','[]'::jsonb);
 perform public.save_organization_finance(a,actor,m,0,r->>'scope_token',snap);
end $$;
reset role;
create temp table prior_scope as select public.read_organization_finance('f7000000-0000-4000-8000-000000000001','f6000000-0000-4000-8000-000000000003',date_trunc('month',now() at time zone 'America/Sao_Paulo')::date)->>'scope_token' as token;
grant select on prior_scope to service_role;
update public.organization_clients set status='inactive' where client_id='finance-current-a';
update public.organization_memberships set status='inactive' where user_id='f6000000-0000-4000-8000-000000000002';
update public.organization_memberships set status='active' where user_id='f6000000-0000-4000-8000-000000000001';
insert into public.organization_clients(organization_id,client_id) values ('f7000000-0000-4000-8000-000000000001','finance-current-b');
set role service_role;
do $$
declare a uuid:='f7000000-0000-4000-8000-000000000001'; actor uuid:='f6000000-0000-4000-8000-000000000003'; m date:=date_trunc('month',now() at time zone 'America/Sao_Paulo')::date; r jsonb; snap jsonb;
begin
 r:=public.read_organization_finance(a,actor,m);
 assert r->>'writable'='true' and r->>'scope_changed'='true';
 assert r->'snapshot'->>'roster_reviewed'='false';
 assert (select x->>'active'='false' from jsonb_array_elements(r->'companies') x where x->>'client_id'='finance-current-a');
 assert (select x->>'active'='true' from jsonb_array_elements(r->'companies') x where x->>'client_id'='finance-current-b');
 assert (select x->>'active'='false' from jsonb_array_elements(r->'workers') x where x->>'user_id'='f6000000-0000-4000-8000-000000000002');
 assert (select x->>'active'='true' from jsonb_array_elements(r->'workers') x where x->>'user_id'='f6000000-0000-4000-8000-000000000001');
 snap:=jsonb_set(r->'snapshot','{roster_reviewed}','true');
 begin perform public.save_organization_finance(a,actor,m,1,(select token from prior_scope),snap); raise exception 'stale composition accepted'; exception when serialization_failure then null; end;
 perform public.save_organization_finance(a,actor,m,1,r->>'scope_token',snap);
 r:=public.read_organization_finance(a,actor,m);
 assert r->>'version'='2' and r->>'scope_changed'='false' and r->'snapshot'->>'roster_reviewed'='true';
end $$;
reset role;
select 'current month composition reconciliation passed';
