\set ON_ERROR_STOP on
\ir ../../../supabase/migrations/20270202003700_000231_organization_finance.sql
-- Existing foundation fixtures, plus an independent, synthetic portfolio.
do $$
begin
 assert not has_schema_privilege('anon','mugo_finance_private','USAGE');
 assert not has_schema_privilege('authenticated','mugo_finance_private','USAGE');
 assert not has_schema_privilege('service_role','mugo_finance_private','USAGE');
 assert (select count(*)=2 from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='mugo_finance_private' and c.relkind='r' and c.relrowsecurity);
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
