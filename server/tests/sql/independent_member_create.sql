\set ON_ERROR_STOP on
create role anon;
create role authenticated;
create role service_role bypassrls;
create table public.client_memberships(client_id text,user_id uuid,role text,status text,permission_preset text,view_all boolean,access_total boolean,updated_at timestamptz default now(),username text,primary key(client_id,user_id));
create table public.client_member_permissions(client_id text,user_id uuid,permission_code text,granted boolean,primary key(client_id,user_id,permission_code));
create table public.platform_admins(user_id uuid primary key,role text);
create table public.tenant_commercial_modules(client_id text primary key,version bigint,operation_mode text,module_keys jsonb);
grant select,update,insert on public.client_memberships to service_role;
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

create table public.user_invitations(email text);
\ir ../../../supabase/migrations/20270202001400_000208_independent_member_create.sql
do $$ begin
assert not has_function_privilege('authenticated','public.create_independent_member_link(text,uuid,uuid,text,jsonb)','execute');
assert not has_function_privilege('anon','public.create_independent_member_link(text,uuid,uuid,text,jsonb)','execute');
begin
insert into public.user_invitations values ('MGI-ana-123456789abc@acesso.mugo.ag');
raise exception 'reserved invite accepted'; exception when check_violation then null; end;
insert into public.user_invitations values ('ana@example.com');
end $$;
set role service_role;
do $$ declare a uuid:='11111111-1111-1111-1111-111111111111'; t uuid:='77777777-7777-7777-7777-777777777777'; snap jsonb; begin
snap:=public.create_independent_member_link('a',a,null,null,null);
begin
perform public.create_independent_member_link('a',a,t,'mgi-ana-123456789abc',snap||'{"client_id":"b"}');
raise exception 'stale accepted'; exception when serialization_failure then null; end;
perform public.create_independent_member_link('a',a,t,'mgi-ana-123456789abc',snap);
assert (select role='viewer' and status='active' and permission_preset='personalizado' and not view_all and not access_total from public.client_memberships where client_id='a' and user_id=t);
assert not exists(select 1 from public.client_member_permissions where user_id=t);
begin
perform public.create_independent_member_link('a',a,'22222222-2222-2222-2222-222222222222','mgi-ana-123456789abc',snap);
raise exception 'existing user accepted'; exception when insufficient_privilege then null; end;
end $$;
reset role;
select 'independent_member_create_ok';
