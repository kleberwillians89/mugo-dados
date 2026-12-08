\set ON_ERROR_STOP on
\ir independent_support_recovery.sql
set role fixture_migrator;
-- Mirror production's scoped department cascade.
create table public.tenant_member_departments(client_id text,user_id uuid,department text,
  primary key(client_id,user_id,department),
  foreign key(client_id,user_id) references public.client_memberships(client_id,user_id) on delete cascade);
grant select,insert,delete on public.tenant_member_departments to service_role;
\ir ../../../supabase/migrations/20270202002200_000216_independent_support_lifecycle.sql
do $$ begin
assert not has_function_privilege('anon','public.read_independent_support_lifecycle_state(text,uuid,uuid)','execute');
assert not has_function_privilege('authenticated','public.change_independent_support_lifecycle(text,uuid,uuid,jsonb,text)','execute');
assert has_function_privilege('service_role','public.change_independent_support_lifecycle(text,uuid,uuid,jsonb,text)','execute');
end $$;
reset role;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; u uuid:='cccccccc-cccc-cccc-cccc-cccccccccccc'; t uuid:='dddddddd-dddd-dddd-dddd-dddddddddddd'; s jsonb; other jsonb; begin
insert into public.client_memberships(client_id,user_id,role,status,permission_preset,view_all,access_total)
 values('legacy',u,'viewer','active','visualizacao',true,false);
insert into public.client_member_permissions values('legacy',u,'meta.view',true),('c',u,'social_report.generate',true);
insert into public.tenant_member_departments values('legacy',u,'Design'),('c',u,'CRM');
other:=public.read_independent_delegation_state('legacy',g,u);
begin
perform public.read_independent_support_lifecycle_state('c','66666666-6666-6666-6666-666666666666',u);
raise exception 'scoped actor accepted'; exception when insufficient_privilege then null; end;
begin
perform public.read_independent_support_lifecycle_state('legacy',g,u);
raise exception 'agency tenant accepted'; exception when insufficient_privilege then null; end;
begin
perform public.read_independent_support_lifecycle_state('a',g,'22222222-2222-2222-2222-222222222222');
raise exception 'local admin accepted'; exception when insufficient_privilege then null; end;
s:=public.read_independent_support_lifecycle_state('c',g,u);
assert (s->>'membership_guard_enabled')::boolean=false;
assert public.change_independent_support_lifecycle('c',g,u,s,'deactivate')->>'status'='inactive';
assert exists(select 1 from public.client_member_permissions where client_id='c' and user_id=u);
begin
perform public.change_independent_support_lifecycle('c',g,u,s,'remove');
raise exception 'stale snapshot accepted'; exception when serialization_failure then null; end;
s:=public.read_independent_support_lifecycle_state('c',g,u);
assert public.change_independent_support_lifecycle('c',g,u,s,'reactivate')->>'explicit_grants_reset'='true';
assert not exists(select 1 from public.client_member_permissions where client_id='c' and user_id=u);
assert (select status='active' and permission_preset='personalizado' and not view_all and not access_total from public.client_memberships where client_id='c' and user_id=u);
assert public.read_independent_delegation_state('legacy',g,u)=other;
assert public.change_independent_support_lifecycle('c',g,u,public.read_independent_support_lifecycle_state('c',g,u),'remove')->>'account_preserved'='true';
assert not exists(select 1 from public.client_memberships where client_id='c' and user_id=u);
assert not exists(select 1 from public.tenant_member_departments where client_id='c' and user_id=u);
assert exists(select 1 from public.tenant_member_departments where client_id='legacy' and user_id=u);
assert public.read_independent_delegation_state('legacy',g,u)=other;
-- Protected tenant; add an ordinary membership using the existing reviewed scope.
perform mugo_admin_private.begin_membership_write('b',t);
insert into public.client_memberships(client_id,user_id,role,status,permission_preset,view_all,access_total)
 values('b',t,'viewer','active','personalizado',false,false);
perform mugo_admin_private.end_membership_write('b',t);
s:=public.read_independent_support_lifecycle_state('b',g,t);
assert (s->>'membership_guard_enabled')::boolean=true;
assert public.change_independent_support_lifecycle('b',g,t,s,'deactivate')->>'status'='inactive';
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
assert (select count(*) from public.platform_audit_events where event_type='independent_support_lifecycle_changed')=4;
end $$;
reset role;
alter table public.platform_audit_events add constraint fixture_reject_lifecycle check(event_type<>'independent_support_lifecycle_changed') not valid;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; t uuid:='dddddddd-dddd-dddd-dddd-dddddddddddd'; s jsonb; begin
s:=public.read_independent_support_lifecycle_state('b',g,t);
begin
perform public.change_independent_support_lifecycle('b',g,t,s,'remove');
raise exception 'audit failure not rolled back'; exception when check_violation then null; end;
assert public.read_independent_support_lifecycle_state('b',g,t)=s;
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
end $$;
reset role;
select 'independent_support_lifecycle_ok';
