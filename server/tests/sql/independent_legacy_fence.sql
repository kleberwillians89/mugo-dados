\set ON_ERROR_STOP on
create role anon;
create role authenticated;
create role service_role bypassrls;
create role fixture_migrator nosuperuser bypassrls;
grant create on database postgres to fixture_migrator;
grant usage,create on schema public to fixture_migrator;
grant fixture_migrator to postgres;
set role fixture_migrator;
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


create table public.user_invitations(email text,client_id text,accepted_at timestamptz,revoked_at timestamptz,expires_at timestamptz);
grant select,insert,update,delete on public.user_invitations,public.tenant_commercial_modules to service_role;
grant insert,delete on public.client_memberships to service_role;
\ir ../../../supabase/migrations/20270202001300_000207_independent_member_lifecycle.sql
\ir ../../../supabase/migrations/20270202001400_000208_independent_member_create.sql
\ir ../../../supabase/migrations/20270202001500_000209_independent_local_admin.sql
\ir ../../../supabase/migrations/20270202001600_000210_independent_admin_permissions.sql
\ir ../../../supabase/migrations/20270202001700_000211_independent_legacy_fence.sql
do $$ begin
assert not has_function_privilege('authenticated','public.guard_independent_membership_write()','execute');
assert not has_schema_privilege('authenticated','mugo_admin_private','USAGE');
assert not has_table_privilege('authenticated','mugo_admin_private.membership_writer_scope','INSERT');
assert not has_table_privilege('anon','mugo_admin_private.membership_writer_scope','SELECT');
assert not has_function_privilege('authenticated','mugo_admin_private.begin_membership_write(text,uuid)','execute');
assert not has_function_privilege('anon','public.guard_independent_membership_config()','execute');
assert not (select membership_guard_enabled from public.tenant_commercial_modules where client_id='a');
end $$;
reset role;
set role service_role;
do $$ declare a uuid:='11111111-1111-1111-1111-111111111111'; t uuid:='22222222-2222-2222-2222-222222222222'; n uuid:='77777777-7777-7777-7777-777777777777'; prior jsonb; begin
-- Declaring independent does not activate the fence.
update public.client_memberships set permission_preset='personalizado',view_all=false where client_id='a' and user_id=t;
begin
perform public.save_independent_delegation('a',a,t,public.read_independent_delegation_state('a',a,t),array['social_report.view']);
raise exception 'reviewed write before guard activation'; exception when insufficient_privilege then null; end;
begin
insert into public.tenant_commercial_modules(client_id,version,operation_mode,module_keys,membership_guard_enabled) values ('b',1,'independent','[]',true);
raise exception 'activation without local administrator'; exception when invalid_parameter_value then null; end;
insert into public.user_invitations values ('fixture@example.test','a',null,null,now()+interval '1 day');
begin
update public.tenant_commercial_modules set membership_guard_enabled=true where client_id='a';
raise exception 'activation with outstanding invitation'; exception when invalid_parameter_value then null; end;
update public.user_invitations set revoked_at=now() where client_id='a';
update public.tenant_commercial_modules set membership_guard_enabled=true where client_id='a';
begin
update public.client_memberships set role='client_admin' where client_id='a' and user_id=t;
raise exception 'legacy member write allowed'; exception when insufficient_privilege then null; end;
begin
delete from public.client_member_permissions where client_id='a' and user_id=t;
raise exception 'legacy override deletion allowed'; exception when insufficient_privilege then null; end;
begin
insert into public.user_invitations values ('other@example.test','a',null,null,now()+interval '1 day');
raise exception 'legacy invitation allowed'; exception when insufficient_privilege then null; end;
begin
update public.client_memberships set client_id='a' where client_id='b' and user_id=t;
raise exception 'tenant move allowed'; exception when insufficient_privilege then null; end;
begin
delete from public.tenant_commercial_modules where client_id='a';
raise exception 'config deletion allowed'; exception when insufficient_privilege then null; end;
-- A private marker for one target cannot authorize another target or tenant.
perform mugo_admin_private.begin_membership_write('a',t);
begin
update public.client_memberships set status='inactive' where client_id='a' and user_id=a;
raise exception 'wrong user marker accepted'; exception when insufficient_privilege then null; end;
perform mugo_admin_private.end_membership_write('a',t);
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
-- All five approved writers remain usable, and marker is not leaked.
perform public.save_independent_delegation('a',a,t,public.read_independent_delegation_state('a',a,t),array['social_report.view']);
perform public.change_independent_member_lifecycle('a',a,t,public.read_independent_delegation_state('a',a,t),'deactivate');
perform public.change_independent_member_lifecycle('a',a,t,public.read_independent_delegation_state('a',a,t),'reactivate');
perform public.change_independent_local_admin('a',a,t,public.read_independent_delegation_state('a',a,t),'promote');
perform public.save_independent_admin_permissions('a',a,t,public.read_independent_delegation_state('a',a,t),array['social_report.generate']);
prior:=public.create_independent_member_link('a',a,null,null,null);
perform public.create_independent_member_link('a',a,n,'mgi-ana-123456789abc',prior);
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
begin
delete from public.client_memberships where client_id='a' and user_id=n;
raise exception 'marker leaked'; exception when insufficient_privilege then null; end;
perform public.change_independent_member_lifecycle('a',a,n,public.read_independent_delegation_state('a',a,n),'remove');
assert not exists(select 1 from public.client_memberships where client_id='a' and user_id=n);
-- Unfenced tenant keeps its original writer behavior.
update public.client_memberships set status='inactive' where client_id='b' and user_id=t;
assert (select status='inactive' from public.client_memberships where client_id='b' and user_id=t);
end $$;
reset role;
-- Force a late failure after the scope opens: the entire operation, including
-- the private marker and earlier membership update, must roll back.
alter table public.client_member_permissions add constraint fixture_reject_report_view check(permission_code<>'social_report.view');
set role service_role;
do $$ declare a uuid:='11111111-1111-1111-1111-111111111111'; t uuid:='22222222-2222-2222-2222-222222222222'; snap jsonb; begin
perform public.change_independent_local_admin('a',a,t,public.read_independent_delegation_state('a',a,t),'demote');
snap:=public.read_independent_delegation_state('a',a,t);
begin
perform public.save_independent_delegation('a',a,t,snap,array['social_report.view']);
raise exception 'fixture did not fail'; exception when check_violation then null; end;
assert public.read_independent_delegation_state('a',a,t)=snap;
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
end $$;
reset role;
select 'independent_legacy_fence_ok';
