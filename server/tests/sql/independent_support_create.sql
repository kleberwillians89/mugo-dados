\set ON_ERROR_STOP on
\ir independent_support_admin.sql
set role fixture_migrator;
\ir ../../../supabase/migrations/20270202001900_000213_independent_support_create.sql
do $$ begin
assert not has_function_privilege('anon','public.create_independent_support_member_link(text,uuid,uuid,text,jsonb)','execute');
assert not has_function_privilege('authenticated','public.create_independent_support_member_link(text,uuid,uuid,text,jsonb)','execute');
assert has_function_privilege('service_role','public.create_independent_support_member_link(text,uuid,uuid,text,jsonb)','execute');
end $$;
reset role;
insert into public.tenant_commercial_modules(client_id,version,operation_mode,module_keys,membership_guard_enabled) values ('c',1,'independent','["reports"]',false);
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; t uuid:='77777777-7777-7777-7777-777777777777'; u uuid:='88888888-8888-8888-8888-888888888888'; snap jsonb; begin
begin
perform public.create_independent_support_member_link('b','66666666-6666-6666-6666-666666666666',null,null,null);
raise exception 'scoped manager accepted'; exception when insufficient_privilege then null; end;
snap:=public.create_independent_support_member_link('b',g,null,null,null);
assert (snap->>'membership_guard_enabled')::boolean;
perform public.create_independent_support_member_link('b',g,t,'mgi-ana-123456789abc',snap);
assert (select role='viewer' and not access_total and not view_all and status='active' from public.client_memberships where client_id='b' and user_id=t);
assert not exists(select 1 from public.client_memberships where client_id<>'b' and user_id=t);
assert not exists(select 1 from public.client_member_permissions where user_id=t);
assert (select count(*) from public.platform_audit_events where event_type='independent_support_member_created')=1;
begin
perform public.create_independent_support_member_link('b',g,t,'mgi-ana-123456789abc',snap);
raise exception 'existing identity accepted'; exception when insufficient_privilege then null; end;
begin
perform public.create_independent_support_member_link('b',g,u,'mgi-ana-123456789abd',snap || '{"membership_guard_enabled":false}'::jsonb);
raise exception 'stale accepted'; exception when serialization_failure then null; end;
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
perform public.create_independent_support_member_link('c',g,'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa','mgi-ana-123456789abe',public.create_independent_support_member_link('c',g,null,null,null));
assert (select role='viewer' and not access_total from public.client_memberships where client_id='c' and user_id='aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa');
assert not (select membership_guard_enabled from public.tenant_commercial_modules where client_id='c');
end $$;
reset role;
alter table public.platform_audit_events add constraint fixture_reject_create check(event_type<>'independent_support_member_created') not valid;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; u uuid:='88888888-8888-8888-8888-888888888888'; begin
begin
perform public.create_independent_support_member_link('b',g,u,'mgi-ana-123456789abd',public.create_independent_support_member_link('b',g,null,null,null));
raise exception 'audit failure did not rollback'; exception when check_violation then null; end;
assert not exists(select 1 from public.client_memberships where user_id=u);
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
end $$;
reset role;
select 'independent_support_create_ok';
