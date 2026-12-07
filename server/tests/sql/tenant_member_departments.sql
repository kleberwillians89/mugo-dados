\set ON_ERROR_STOP on
create role anon;
create role authenticated;
create role service_role bypassrls;
create table public.client_memberships(user_id uuid not null,client_id text not null,role text,status text,unique(user_id,client_id));
create table public.platform_admins(user_id uuid primary key,role text);
grant select on public.client_memberships,public.platform_admins to service_role;
\ir ../../../supabase/migrations/20270129_000158_member_departments.sql
insert into public.client_memberships values
('11111111-1111-1111-1111-111111111111','a','client_admin','active'),
('11111111-1111-1111-1111-111111111111','b','viewer','active'),
('22222222-2222-2222-2222-222222222222','a','viewer','active'),
('22222222-2222-2222-2222-222222222222','b','viewer','active'),
('33333333-3333-3333-3333-333333333333','a','account_manager','active'),
('33333333-3333-3333-3333-333333333333','b','viewer','active'),
('44444444-4444-4444-4444-444444444444','b','agency_admin','active'),
('55555555-5555-5555-5555-555555555555','a','agency_admin','inactive');
insert into public.member_departments(user_id,department) values
('22222222-2222-2222-2222-222222222222','Design'),
('33333333-3333-3333-3333-333333333333','Atendimento'),
('66666666-6666-6666-6666-666666666666','CRM');
\ir ../../../supabase/migrations/20270202001100_000205_tenant_member_departments.sql
do $$ begin
assert (select count(*)=3 from public.member_departments);
assert (select count(*)=4 from public.tenant_member_departments);
assert (select relrowsecurity from pg_class where oid='public.tenant_member_departments'::regclass);
assert not has_table_privilege('authenticated','public.tenant_member_departments','select');
assert not has_table_privilege('anon','public.tenant_member_departments','select');
assert not has_function_privilege('authenticated','public.save_scoped_member_departments(text,uuid,text[],uuid)','execute');
assert not has_function_privilege('anon','public.save_scoped_member_departments(text,uuid,text[],uuid)','execute');
end $$;
set role service_role;
select public.save_scoped_member_departments('a','22222222-2222-2222-2222-222222222222',array['Redação'],'11111111-1111-1111-1111-111111111111');
do $$ begin
assert (select department='Redação' from public.tenant_member_departments where client_id='a' and user_id='22222222-2222-2222-2222-222222222222');
assert (select department='Design' from public.tenant_member_departments where client_id='b' and user_id='22222222-2222-2222-2222-222222222222');
assert (select department='Design' from public.member_departments where user_id='22222222-2222-2222-2222-222222222222');
begin
perform public.save_scoped_member_departments('a','33333333-3333-3333-3333-333333333333',array['CRM'],'11111111-1111-1111-1111-111111111111');
raise exception 'unexpected internal write';
exception when insufficient_privilege then null; end;
begin
perform public.save_scoped_member_departments('a','22222222-2222-2222-2222-222222222222',array['CRM'],'55555555-5555-5555-5555-555555555555');
raise exception 'unexpected inactive write';
exception when insufficient_privilege then null; end;
begin
perform public.save_scoped_member_departments('a','66666666-6666-6666-6666-666666666666',array['CRM'],'11111111-1111-1111-1111-111111111111');
raise exception 'unexpected orphan write';
exception when insufficient_privilege then null; end;
begin
perform public.save_scoped_member_departments('a','22222222-2222-2222-2222-222222222222',array['INVALID'],'11111111-1111-1111-1111-111111111111');
raise exception 'unexpected invalid area';
exception when invalid_parameter_value then null; end;
end $$;
select public.save_scoped_member_departments('a','33333333-3333-3333-3333-333333333333',array['Operações'],'44444444-4444-4444-4444-444444444444');
select public.save_scoped_member_departments('a','22222222-2222-2222-2222-222222222222',array[]::text[],'11111111-1111-1111-1111-111111111111');
do $$ begin
assert (select department='Operações' from public.member_departments where user_id='33333333-3333-3333-3333-333333333333');
assert not exists(select 1 from public.tenant_member_departments where client_id='a' and user_id='22222222-2222-2222-2222-222222222222');
assert (select department='Design' from public.tenant_member_departments where client_id='b' and user_id='22222222-2222-2222-2222-222222222222');
end $$;
reset role;
delete from public.client_memberships where client_id='b' and user_id='22222222-2222-2222-2222-222222222222';
do $$ begin assert not exists(select 1 from public.tenant_member_departments where client_id='b' and user_id='22222222-2222-2222-2222-222222222222'); end $$;
select 'tenant_member_departments_ok';
