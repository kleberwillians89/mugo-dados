\set ON_ERROR_STOP on
\ir independent_support_create.sql
alter table public.platform_audit_events drop constraint fixture_reject_create;
set role fixture_migrator;
\ir ../../../supabase/migrations/20270202002000_000214_independent_support_recovery.sql
do $$ begin
assert not has_function_privilege('anon','public.independent_provisioning_attempt(text,uuid,text,text,uuid,jsonb)','execute');
assert not has_function_privilege('authenticated','public.independent_provisioning_attempt(text,uuid,text,text,uuid,jsonb)','execute');
assert not has_table_privilege('authenticated','mugo_admin_private.independent_provisioning_attempts','SELECT');
assert not has_table_privilege('anon','mugo_admin_private.independent_provisioning_attempts','INSERT');
assert has_function_privilege('service_role','public.independent_provisioning_attempt(text,uuid,text,text,uuid,jsonb)','execute');
end $$;
reset role;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; u uuid:='bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'; v uuid:='cccccccc-cccc-cccc-cccc-cccccccccccc'; l text:='mgi-ana-123456789abf'; l2 text:='mgi-ana-123456789ac0'; snap jsonb; begin
snap:=public.create_independent_support_member_link('b',g,null,null,null);
assert public.independent_provisioning_attempt('b',g,l,'start',null,snap)->>'status'='pending';
assert public.independent_provisioning_attempt('b',g,l,'inspect',null,null)->>'status'='pending';
begin
perform public.independent_provisioning_attempt('b',g,l,'recover',u,snap);
raise exception 'unconfirmed identity accepted'; exception when insufficient_privilege then null; end;
begin
perform public.independent_provisioning_attempt('c',g,l,'inspect',null,null);
raise exception 'cross tenant inspection accepted'; exception when insufficient_privilege then null; end;
begin
perform public.independent_provisioning_attempt('b','66666666-6666-6666-6666-666666666666',l,'inspect',null,null);
raise exception 'scoped manager accepted'; exception when insufficient_privilege then null; end;
assert public.independent_provisioning_attempt('b',g,l,'identify',u,snap)->>'status'='identified';
begin
perform public.independent_provisioning_attempt('b',g,l,'recover',v,snap);
raise exception 'different identity accepted'; exception when insufficient_privilege then null; end;
perform public.independent_provisioning_attempt('b',g,l,'recover',u,snap);
assert public.independent_provisioning_attempt('b',g,l,'inspect',null,null)->>'status'='completed';
assert (select role='viewer' and not access_total and not view_all from public.client_memberships where client_id='b' and user_id=u);
assert (select count(*) from public.platform_audit_events where event_type='independent_support_member_recovered')=1;
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
-- Even intentional later removal cannot reopen a completed attempt.
perform mugo_admin_private.begin_membership_write('b',u);
delete from public.client_memberships where client_id='b' and user_id=u;
perform mugo_admin_private.end_membership_write('b',u);
begin
perform public.independent_provisioning_attempt('b',g,l,'recover',u,snap);
raise exception 'completed attempt reopened'; exception when insufficient_privilege then null; end;
snap:=public.create_independent_support_member_link('c',g,null,null,null);
perform public.independent_provisioning_attempt('c',g,l2,'start',null,snap);
perform public.independent_provisioning_attempt('c',g,l2,'identify',v,snap);
perform public.independent_provisioning_attempt('c',g,l2,'finish',v,snap);
assert public.independent_provisioning_attempt('c',g,l2,'inspect',null,null)->>'status'='completed';
assert not (select membership_guard_enabled from public.tenant_commercial_modules where client_id='c');
end $$;
reset role;
alter table public.platform_audit_events add constraint fixture_reject_recover check(event_type<>'independent_support_member_recovered') not valid;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; u uuid:='dddddddd-dddd-dddd-dddd-dddddddddddd'; l text:='mgi-ana-123456789ac1'; snap jsonb; begin
snap:=public.create_independent_support_member_link('b',g,null,null,null);
perform public.independent_provisioning_attempt('b',g,l,'start',null,snap);
perform public.independent_provisioning_attempt('b',g,l,'identify',u,snap);
begin
perform public.independent_provisioning_attempt('b',g,l,'recover',u,snap);
raise exception 'audit failure did not rollback'; exception when check_violation then null; end;
assert public.independent_provisioning_attempt('b',g,l,'inspect',null,null)->>'status'='identified';
assert not exists(select 1 from public.client_memberships where user_id=u);
assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
end $$;
reset role;
select 'independent_support_recovery_ok';
