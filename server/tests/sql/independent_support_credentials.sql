\set ON_ERROR_STOP on
\ir independent_support_recovery.sql
set role fixture_migrator;
grant insert on public.platform_admins to service_role;
\ir ../../../supabase/migrations/20270202002100_000215_independent_support_credentials.sql
do $$ begin
assert not has_function_privilege('anon','public.independent_credential_operation(text,uuid,uuid,uuid,text,text)','execute');
assert not has_function_privilege('authenticated','public.independent_credential_operation(text,uuid,uuid,uuid,text,text)','execute');
assert has_function_privilege('service_role','public.independent_credential_operation(text,uuid,uuid,uuid,text,text)','execute');
assert not has_table_privilege('authenticated','mugo_admin_private.independent_credential_operations','SELECT');
assert not has_table_privilege('anon','mugo_admin_private.independent_credential_operations','INSERT');
assert (select relrowsecurity from pg_class where oid='mugo_admin_private.independent_credential_operations'::regclass);
end $$;
reset role;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; u uuid:='cccccccc-cccc-cccc-cccc-cccccccccccc'; op uuid:='eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee'; login text:='mgi-ana-123456789ac0'; begin
assert public.independent_credential_operation('c',g,u,null,'inspect',null)->>'status'='eligible';
begin
perform public.independent_credential_operation('b',g,'22222222-2222-2222-2222-222222222222',null,'inspect',null);
raise exception 'shared account accepted'; exception when insufficient_privilege then assert sqlerrm='credential_shared_account'; end;
begin
perform public.independent_credential_operation('c','66666666-6666-6666-6666-666666666666',u,null,'inspect',null);
raise exception 'scoped manager accepted'; exception when insufficient_privilege then null; end;
begin
perform public.independent_credential_operation('c',g,u,op,'begin','mgi-ana-123456789ac9');
raise exception 'mismatched login accepted'; exception when serialization_failure then null; end;
assert public.independent_credential_operation('c',g,u,op,'begin',login)->>'status'='reserved';
begin
perform public.independent_credential_operation('c',g,u,null,'inspect',null);
raise exception 'pending accepted'; exception when serialization_failure then assert sqlerrm='credential_operation_pending'; end;
begin
insert into public.client_memberships(client_id,user_id,role,status) values('legacy',u,'viewer','active');
raise exception 'cross tenant membership accepted'; exception when serialization_failure then assert sqlerrm='credential_operation_pending'; end;
begin
update public.client_memberships set role='client_admin' where client_id='c' and user_id=u;
raise exception 'promotion accepted'; exception when serialization_failure then null; end;
begin
insert into public.platform_admins values(u,'platform_admin');
raise exception 'global role accepted'; exception when serialization_failure then null; end;
-- Unrelated identities unaffected.
insert into public.client_memberships(client_id,user_id,role,status) values('legacy','12345678-1234-1234-1234-123456789abc','viewer','active');
-- Emergency revocation is allowed, reactivation and relinking are not.
update public.client_memberships set status='inactive' where client_id='c' and user_id=u;
assert (select status='inactive' from public.client_memberships where client_id='c' and user_id=u);
begin
update public.client_memberships set status='active' where client_id='c' and user_id=u;
raise exception 'reactivation accepted'; exception when serialization_failure then null; end;
delete from public.client_memberships where client_id='c' and user_id=u;
assert not exists(select 1 from public.client_memberships where user_id=u);
begin
perform public.independent_credential_operation('c',g,u,'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa','confirm',login);
raise exception 'wrong operation confirmed'; exception when insufficient_privilege then null; end;
assert public.independent_credential_operation('c',g,u,op,'confirm',login)->>'status'='confirmed';
assert (select count(*) from public.platform_audit_events where event_type='independent_credential_begin')=1;
assert (select count(*) from public.platform_audit_events where event_type='independent_credential_confirm')=1;
insert into public.client_memberships(client_id,user_id,role,status,username) values('c',u,'viewer','active',login);
assert public.independent_credential_operation('c',g,u,null,'inspect',null)->>'status'='eligible';
end $$;
reset role;
alter table public.platform_audit_events add constraint fixture_reject_credential_confirm check(event_type<>'independent_credential_confirm') not valid;
set role service_role;
do $$ declare g uuid:='99999999-9999-9999-9999-999999999999'; u uuid:='cccccccc-cccc-cccc-cccc-cccccccccccc'; op uuid:='eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeef'; login text:='mgi-ana-123456789ac0'; begin
perform public.independent_credential_operation('c',g,u,op,'begin',login);
begin
perform public.independent_credential_operation('c',g,u,op,'confirm',login);
raise exception 'audit failure not rolled back'; exception when check_violation then null; end;
assert exists(select 1 from mugo_admin_private.independent_credential_operations where operation_id=op and completed_at is null);
assert public.independent_credential_operation('c',g,u,op,'cancel',login)->>'status'='cancelled';
assert not exists(select 1 from mugo_admin_private.independent_credential_operations where completed_at is null);
end $$;
reset role;
select 'independent_support_credentials_ok';
