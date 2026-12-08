\set ON_ERROR_STOP on
\ir independent_support_lifecycle.sql
-- Remove the deliberate fault injected by the earlier rollback fixture.
alter table public.client_member_permissions drop constraint fixture_reject_report_view;
set role fixture_migrator;
\ir ../../../supabase/migrations/20270202002300_000217_independent_support_permissions.sql
do $$ begin
assert not has_function_privilege('authenticated','public.save_independent_support_permissions(text,uuid,uuid,jsonb,text[])','execute');
assert not has_function_privilege('anon','public.read_independent_support_permission_state(text,uuid,uuid)','execute');
assert has_function_privilege('service_role','public.save_independent_support_permissions(text,uuid,uuid,jsonb,text[])','execute');
end $$;
reset role;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; u uuid:='dddddddd-dddd-dddd-dddd-dddddddddddd'; s jsonb; prior jsonb; adm uuid; begin
-- Fixture 'b' is guarded and 'u' is inactive after C3e.
begin
perform public.read_independent_support_permission_state('b',g,u);
raise exception 'inactive allowed'; exception when insufficient_privilege then null; end;
-- Re-enable the ordinary member through the reviewed lifecycle operation.
perform mugo_admin_private.begin_membership_write('b',u);
update public.client_memberships set status='active' where client_id='b' and user_id=u;
perform mugo_admin_private.end_membership_write('b',u);
s:=public.read_independent_support_permission_state('b',g,u);
assert (s->>'membership_guard_enabled')::boolean;
begin
perform public.read_independent_support_permission_state('b','66666666-6666-6666-6666-666666666666',u);
raise exception 'scoped actor allowed'; exception when insufficient_privilege then null; end;
begin
perform public.save_independent_support_permissions('b',g,u,s,array['brand_ai.view']);
raise exception 'unreviewed permission allowed'; exception when insufficient_privilege then null; end;
begin
perform public.save_independent_support_permissions('b',g,u,s,array['team.edit']);
raise exception 'missing view allowed'; exception when insufficient_privilege then null; end;
begin
perform public.save_independent_support_permissions('b',g,u,s,array['team.view','team.view']);
raise exception 'duplicate allowed'; exception when invalid_parameter_value then null; end;
assert public.save_independent_support_permissions('b',g,u,s,array['team.view','tasks.view'])->'codes'='["tasks.view","team.view"]'::jsonb;
begin
perform public.save_independent_support_permissions('b',g,u,s,array[]::text[]);
raise exception 'stale allowed'; exception when serialization_failure then null; end;
assert (select count(*) from public.client_member_permissions where client_id='b' and user_id=u)=2;
s:=public.read_independent_support_permission_state('b',g,u);
begin
perform public.save_independent_support_permissions('b',g,u,s,array['social_report.generate']);
raise exception 'paid permission without view allowed'; exception when insufficient_privilege then null; end;
begin
perform public.save_independent_support_permissions('b',g,u,s,array['google.view']);
raise exception 'uncontracted module allowed'; exception when insufficient_privilege then null; end;
perform public.save_independent_support_permissions('b',g,u,s,array['social_report.view','social_report.generate']);
assert exists(select 1 from public.client_member_permissions where client_id='b' and user_id=u and permission_code='social_report.generate' and granted);
perform public.save_independent_support_permissions('b',g,u,public.read_independent_support_permission_state('b',g,u),array['social_report.view']);
assert not exists(select 1 from public.client_member_permissions where client_id='b' and user_id=u and permission_code='social_report.generate');
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
-- Canonical local administrator: only explicit special rights, role preserved.
select user_id into adm from public.client_memberships where client_id='b' and role='client_admin' and status='active' and access_total and permission_preset='administrador' limit 1;
assert adm is not null;
s:=public.read_independent_support_permission_state('b',g,adm);
begin
perform public.save_independent_support_permissions('b',g,adm,s,array['team.view']);
raise exception 'ordinary right for admin allowed'; exception when insufficient_privilege then null; end;
perform public.save_independent_support_permissions('b',g,adm,s,array['social_report.generate']);
assert exists(select 1 from public.client_member_permissions where client_id='b' and user_id=adm and permission_code='social_report.generate' and granted);
perform public.save_independent_support_permissions('b',g,adm,public.read_independent_support_permission_state('b',g,adm),array[]::text[]);
assert not exists(select 1 from public.client_member_permissions where client_id='b' and user_id=adm and permission_code='social_report.generate');
assert (select role='client_admin' and access_total and view_all from public.client_memberships where client_id='b' and user_id=adm);
assert (select count(*) from public.platform_audit_events where event_type='independent_support_permissions_changed')=5;
end $$;
reset role;
alter table public.platform_audit_events add constraint fixture_reject_permissions check(event_type<>'independent_support_permissions_changed') not valid;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; u uuid:='dddddddd-dddd-dddd-dddd-dddddddddddd'; s jsonb; begin
s:=public.read_independent_support_permission_state('b',g,u);
begin
perform public.save_independent_support_permissions('b',g,u,s,array[]::text[]);
raise exception 'audit failure accepted'; exception when check_violation then null; end;
assert public.read_independent_support_permission_state('b',g,u)=s;
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
end $$;
reset role;
select 'independent_support_permissions_ok';
