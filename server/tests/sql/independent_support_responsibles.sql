\set ON_ERROR_STOP on
\ir independent_support_permissions.sql
set role fixture_migrator;
\ir ../../../supabase/migrations/20270202002400_000218_independent_support_responsibles.sql
do $$ begin
assert not has_function_privilege('authenticated','public.change_independent_support_responsible(text,uuid,uuid,jsonb,text)','execute');
assert not has_function_privilege('anon','public.list_independent_support_responsibles(text,uuid)','execute');
assert has_function_privilege('service_role','public.change_independent_support_responsible(text,uuid,uuid,jsonb,text)','execute');
end $$;
reset role;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; u uuid:='66666666-6666-6666-6666-666666666666'; customer uuid:='dddddddd-dddd-dddd-dddd-dddddddddddd'; s jsonb; other jsonb; begin
assert public.list_independent_support_responsibles('c',g)->'user_ids' @> jsonb_build_array(u);
assert not (public.list_independent_support_responsibles('c',g)->'user_ids' @> jsonb_build_array(customer));
begin
perform public.list_independent_support_responsibles('c',u);
raise exception 'scoped manager can list'; exception when insufficient_privilege then null; end;
begin
perform public.read_independent_support_responsible_state('c',g,customer);
raise exception 'customer promoted'; exception when insufficient_privilege then null; end;
begin
perform public.read_independent_support_responsible_state('b',g,u);
raise exception 'last internal link can be removed'; exception when insufficient_privilege then null; end;
other:=public.read_independent_delegation_state('b',g,u);
s:=public.read_independent_support_responsible_state('c',g,u);
assert public.change_independent_support_responsible('c',g,u,s,'link')->>'account_preserved'='true';
assert (select role='account_manager' and status='active' and not access_total and not view_all from public.client_memberships where client_id='c' and user_id=u);
assert public.read_independent_delegation_state('b',g,u)=other;
assert not (public.list_independent_support_responsibles('c',g)->'user_ids' @> jsonb_build_array(u));
begin
perform public.change_independent_support_responsible('c',g,u,s,'link');
raise exception 'stale accepted'; exception when serialization_failure then null; end;
perform public.change_independent_support_responsible('c',g,u,public.read_independent_support_responsible_state('c',g,u),'unlink');
assert not exists(select 1 from public.client_memberships where client_id='c' and user_id=u);
assert public.read_independent_delegation_state('b',g,u)=other;
-- An independent company must already have a local admin before activation.
insert into public.client_memberships(client_id,user_id,role,status,permission_preset,view_all,access_total) values('c','eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee','client_admin','active','administrador',true,true);
update public.tenant_commercial_modules set membership_guard_enabled=true where client_id='c';
s:=public.read_independent_support_responsible_state('c',g,u);
assert (s->>'membership_guard_enabled')::boolean;
perform public.change_independent_support_responsible('c',g,u,s,'link');
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
assert (select count(*) from public.platform_audit_events where event_type='independent_support_responsible_changed')=3;
end $$;
reset role;
alter table public.platform_audit_events add constraint fixture_reject_responsibles check(event_type<>'independent_support_responsible_changed') not valid;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; u uuid:='66666666-6666-6666-6666-666666666666'; s jsonb; begin
s:=public.read_independent_support_responsible_state('c',g,u);
begin
perform public.change_independent_support_responsible('c',g,u,s,'unlink');
raise exception 'audit failure accepted'; exception when check_violation then null; end;
assert public.read_independent_support_responsible_state('c',g,u)=s;
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
end $$;
reset role;
select 'independent_support_responsibles_ok';
