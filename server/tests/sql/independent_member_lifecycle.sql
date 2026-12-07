\set ON_ERROR_STOP on
create role anon;
create role authenticated;
create role service_role bypassrls;
create table public.client_memberships(client_id text,user_id uuid,role text,status text,permission_preset text,view_all boolean,access_total boolean,updated_at timestamptz default now(),primary key(client_id,user_id));
create table public.client_member_permissions(client_id text,user_id uuid,permission_code text,granted boolean,primary key(client_id,user_id,permission_code));
create table public.platform_admins(user_id uuid primary key,role text);
create table public.tenant_commercial_modules(client_id text primary key,version bigint,operation_mode text,module_keys jsonb);
grant select,update,delete on public.client_memberships to service_role;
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

\ir ../../../supabase/migrations/20270202001300_000207_independent_member_lifecycle.sql
update public.client_memberships set permission_preset='personalizado',view_all=false where client_id='a' and user_id='22222222-2222-2222-2222-222222222222';
delete from public.client_member_permissions where client_id='a';
insert into public.client_member_permissions values ('a','22222222-2222-2222-2222-222222222222','social_report.view',true);
do $$ begin
assert not has_function_privilege('anon','public.change_independent_member_lifecycle(text,uuid,uuid,jsonb,text)','execute');
assert not has_function_privilege('authenticated','public.change_independent_member_lifecycle(text,uuid,uuid,jsonb,text)','execute');
end $$;
set role service_role;
do $$ declare a uuid:='11111111-1111-1111-1111-111111111111'; t uuid:='22222222-2222-2222-2222-222222222222'; prior jsonb; begin
prior:=public.read_independent_delegation_state('a',a,t);
perform public.change_independent_member_lifecycle('a',a,t,prior,'deactivate');
assert (select status='inactive' from public.client_memberships where client_id='a' and user_id=t);
assert (select count(*)=1 from public.client_member_permissions where client_id='a' and user_id=t);
begin
perform public.change_independent_member_lifecycle('a',a,t,prior,'remove');
raise exception 'stale write'; exception when serialization_failure then null; end;
perform public.change_independent_member_lifecycle('a',a,t,public.read_independent_delegation_state('a',a,t),'reactivate');
assert (select status='active' from public.client_memberships where client_id='a' and user_id=t);
perform public.change_independent_member_lifecycle('a',a,t,public.read_independent_delegation_state('a',a,t),'remove');
assert not exists(select 1 from public.client_memberships where client_id='a' and user_id=t);
assert not exists(select 1 from public.client_member_permissions where client_id='a' and user_id=t);
assert (select status='active' from public.client_memberships where client_id='b' and user_id=t);
assert (select count(*)=1 from public.client_member_permissions where client_id='b' and user_id=t);
end $$;
reset role;
select 'independent_member_lifecycle_ok';
