\set ON_ERROR_STOP on
create role anon;
create role authenticated;
create role service_role bypassrls;
create table public.client_memberships(client_id text,user_id uuid,role text,status text,permission_preset text,view_all boolean,access_total boolean,updated_at timestamptz default now(),primary key(client_id,user_id));
create table public.client_member_permissions(client_id text,user_id uuid,permission_code text,granted boolean,primary key(client_id,user_id,permission_code));
create table public.platform_admins(user_id uuid primary key,role text);
create table public.tenant_commercial_modules(client_id text primary key,version bigint,operation_mode text,module_keys jsonb);
grant select,update on public.client_memberships to service_role;
grant select,insert,delete on public.client_member_permissions to service_role;
grant select,update on public.platform_admins,public.tenant_commercial_modules to service_role;
insert into public.client_memberships(client_id,user_id,role,status,permission_preset,view_all,access_total) values
('a','11111111-1111-1111-1111-111111111111','client_admin','active','administrador',true,true),
('a','22222222-2222-2222-2222-222222222222','viewer','active','visualizacao',true,false),
('b','22222222-2222-2222-2222-222222222222','viewer','active','visualizacao',true,false);
insert into public.client_member_permissions values
('a','22222222-2222-2222-2222-222222222222','meta.view',true),
('b','22222222-2222-2222-2222-222222222222','google.view',true);
insert into public.tenant_commercial_modules values ('a',1,'independent','["reports"]');
\ir ../../../supabase/migrations/20270202001200_000206_independent_delegation_atomic.sql
do $$ begin
assert not has_function_privilege('authenticated','public.read_independent_delegation_state(text,uuid,uuid)','execute');
assert not has_function_privilege('anon','public.save_independent_delegation(text,uuid,uuid,jsonb,text[])','execute');
assert not has_function_privilege('authenticated','public.save_independent_delegation(text,uuid,uuid,jsonb,text[])','execute');
end $$;
set role service_role;
select public.read_independent_delegation_state('a','11111111-1111-1111-1111-111111111111','22222222-2222-2222-2222-222222222222') as saved \gset
select public.save_independent_delegation('a','11111111-1111-1111-1111-111111111111','22222222-2222-2222-2222-222222222222',:'saved'::jsonb,array['social_report.view','social_report.generate']);
do $$ declare actual jsonb; begin
assert (select count(*)=2 from public.client_member_permissions where client_id='a');
assert (select count(*)=1 from public.client_member_permissions where client_id='b' and permission_code='google.view');
assert (select permission_preset='personalizado' and not view_all and not access_total from public.client_memberships where client_id='a' and user_id='22222222-2222-2222-2222-222222222222');
actual := public.read_independent_delegation_state('a','11111111-1111-1111-1111-111111111111','22222222-2222-2222-2222-222222222222');
begin
perform public.save_independent_delegation('a','11111111-1111-1111-1111-111111111111','22222222-2222-2222-2222-222222222222',actual||'{"client_id":"b"}',array[]::text[]);
raise exception 'unexpected stale write';
exception when serialization_failure then null; end;
assert (select count(*)=2 from public.client_member_permissions where client_id='a');
end $$;
reset role;
update public.client_memberships set status='inactive' where client_id='a' and user_id='11111111-1111-1111-1111-111111111111';
set role service_role;
do $$ declare actual jsonb; begin
actual:=public.read_independent_delegation_state('a','11111111-1111-1111-1111-111111111111','22222222-2222-2222-2222-222222222222');
begin
perform public.save_independent_delegation('a','11111111-1111-1111-1111-111111111111','22222222-2222-2222-2222-222222222222',actual,array[]::text[]);
raise exception 'unexpected inactive write';
exception when insufficient_privilege then null; end;
assert (select count(*)=2 from public.client_member_permissions where client_id='a');
end $$;
reset role;
select 'independent_delegation_atomic_ok';
