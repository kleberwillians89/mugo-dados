\set ON_ERROR_STOP on
\ir independent_legacy_fence.sql
set role fixture_migrator;
create table public.platform_audit_events(actor_user_id uuid,client_id text,event_type text,details jsonb);
grant select,insert on public.platform_audit_events to service_role;
insert into public.platform_admins values ('99999999-9999-9999-9999-999999999999','platform_admin');
insert into public.client_memberships(client_id,user_id,role,status,permission_preset,view_all,access_total) values
('b','55555555-5555-5555-5555-555555555555','agency_admin','inactive','administrador',true,true),
('b','66666666-6666-6666-6666-666666666666','account_manager','active','administrador',true,true);
update public.client_memberships set status='active' where client_id='b' and user_id='22222222-2222-2222-2222-222222222222';
insert into public.tenant_commercial_modules(client_id,version,operation_mode,module_keys,membership_guard_enabled) values ('b',1,'independent','["reports"]',false);
\ir ../../../supabase/migrations/20270202001800_000212_independent_support_admin.sql
do $$ begin
assert not has_function_privilege('anon','public.change_independent_support_admin(text,uuid,uuid,jsonb,text)','execute');
assert not has_function_privilege('authenticated','public.read_independent_support_admin_state(text,uuid,uuid)','execute');
assert has_function_privilege('service_role','public.change_independent_support_admin(text,uuid,uuid,jsonb,text)','execute');
end $$;
reset role;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; a uuid:='11111111-1111-1111-1111-111111111111'; t uuid:='22222222-2222-2222-2222-222222222222'; snap jsonb; other jsonb; begin
begin
perform public.read_independent_support_admin_state('a',a,t);
raise exception 'local admin received global support'; exception when insufficient_privilege then null; end;
begin
perform public.read_independent_support_admin_state('b','55555555-5555-5555-5555-555555555555',t);
raise exception 'inactive agency admin accepted'; exception when insufficient_privilege then null; end;
begin
perform public.read_independent_support_admin_state('b','66666666-6666-6666-6666-666666666666',t);
raise exception 'scoped manager accepted'; exception when insufficient_privilege then null; end;
other:=public.read_independent_delegation_state('a',a,t);
snap:=public.read_independent_support_admin_state('b',g,t);
perform public.change_independent_support_admin('b',g,t,snap,'promote');
assert public.read_independent_delegation_state('a',a,t)=other;
assert (select role='client_admin' and access_total and permission_preset='administrador' from public.client_memberships where client_id='b' and user_id=t);
assert not exists(select 1 from public.client_member_permissions where client_id='b' and user_id=t);
assert (select count(*) from public.platform_audit_events where client_id='b')=1;
begin
perform public.change_independent_support_admin('b',g,t,snap,'promote');
raise exception 'stale accepted'; exception when serialization_failure then null; end;
update public.tenant_commercial_modules set membership_guard_enabled=true where client_id='b';
begin
perform public.change_independent_support_admin('b',g,t,public.read_independent_support_admin_state('b',g,t),'demote');
raise exception 'last admin demoted'; exception when insufficient_privilege then null; end;
perform public.change_independent_support_admin('a',g,t,public.read_independent_support_admin_state('a',g,t),'promote');
perform public.change_independent_support_admin('a',g,a,public.read_independent_support_admin_state('a',g,a),'demote');
assert (select role='viewer' and not access_total from public.client_memberships where client_id='a' and user_id=a);
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
assert (select count(*) from public.platform_audit_events)=3;
end $$;
reset role;
-- An audit failure must roll back the target role, permission deletion and marker.
alter table public.platform_audit_events add constraint fixture_reject_promote check(details->>'action'<>'promote') not valid;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; a uuid:='11111111-1111-1111-1111-111111111111'; snap jsonb; begin
snap:=public.read_independent_support_admin_state('a',g,a);
begin
perform public.change_independent_support_admin('a',g,a,snap,'promote');
raise exception 'audit fixture did not fail'; exception when check_violation then null; end;
assert public.read_independent_support_admin_state('a',g,a)=snap;
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
assert (select count(*) from public.platform_audit_events)=3;
end $$;
reset role;
select 'independent_support_admin_ok';
