-- C3d.2: scoped identity recovery reservation. No Auth tables are changed.
begin;
create table mugo_admin_private.independent_credential_operations (
  operation_id uuid primary key,
  client_id text not null,
  actor_id uuid not null,
  target_id uuid not null,
  login text not null check(login ~ '^mgi-[a-z0-9._-]{3,14}-[0-9a-f]{12}$'),
  started_at timestamptz not null default now(),
  completed_at timestamptz,
  outcome text check(outcome in ('confirmed','cancelled')),
  check((completed_at is null)=(outcome is null))
);
create unique index independent_credential_pending_target
  on mugo_admin_private.independent_credential_operations(target_id) where completed_at is null;
alter table mugo_admin_private.independent_credential_operations enable row level security;
revoke all on mugo_admin_private.independent_credential_operations from public,anon,authenticated;
grant select,insert,update on mugo_admin_private.independent_credential_operations to service_role;

-- Private invoker trigger: no new privileges, no public RPC. Existing
-- authorized writers can read the reservation, unauthorized DML fails closed.
create function mugo_admin_private.guard_credential_operation()
returns trigger language plpgsql security invoker set search_path='' as $$
begin
  if tg_op='UPDATE' and tg_table_name='client_memberships' then
    -- Revocation remains possible during uncertain recovery.
    if new.status='inactive' and
      (to_jsonb(new)-'status'-'updated_at')=(to_jsonb(old)-'status'-'updated_at')
    then return new; end if;
  end if;
  if exists(select 1 from mugo_admin_private.independent_credential_operations
    where target_id=new.user_id and completed_at is null)
    then raise exception 'credential_operation_pending' using errcode='40001'; end if;
  if tg_op='UPDATE' and old.user_id is distinct from new.user_id and exists(
    select 1 from mugo_admin_private.independent_credential_operations
    where target_id=old.user_id and completed_at is null)
    then raise exception 'credential_operation_pending' using errcode='40001'; end if;
  return new;
end;
$$;
revoke all on function mugo_admin_private.guard_credential_operation() from public,anon,authenticated;
grant execute on function mugo_admin_private.guard_credential_operation() to service_role;
create trigger independent_credential_membership_guard before insert or update
  on public.client_memberships for each row execute function mugo_admin_private.guard_credential_operation();
create trigger independent_credential_platform_guard before insert or update
  on public.platform_admins for each row execute function mugo_admin_private.guard_credential_operation();

create function public.independent_credential_operation(
  p_client_id text,p_actor_id uuid,p_target_id uuid,p_operation_id uuid,p_action text,p_login text
) returns jsonb language plpgsql security invoker set search_path='' as $$
declare actual jsonb; login text; op mugo_admin_private.independent_credential_operations%rowtype;
begin
  if p_client_id is null or p_actor_id is null or p_target_id is null or p_actor_id=p_target_id
    or p_action is null or p_action not in ('inspect','begin','confirm','cancel')
    or (p_action<>'inspect' and p_operation_id is null)
  then raise exception 'credential_invalid' using errcode='22023'; end if;
  -- Completion only records the outcome of a previously authorized operation.
  -- It cannot start a new one, even if the initiating administrator lost access.
  if p_action in ('confirm','cancel') then
    select * into op from mugo_admin_private.independent_credential_operations
      where operation_id=p_operation_id and client_id=p_client_id and actor_id=p_actor_id
        and target_id=p_target_id and completed_at is null for update nowait;
    if not found or op.login is distinct from p_login then
      raise exception 'credential_operation_missing' using errcode='42501'; end if;
    update mugo_admin_private.independent_credential_operations set completed_at=now(),
      outcome=case when p_action='confirm' then 'confirmed' else 'cancelled' end
      where operation_id=p_operation_id;
    insert into public.platform_audit_events(actor_user_id,client_id,event_type,details)
      values(p_actor_id,p_client_id,'independent_credential_'||p_action,
        jsonb_build_object('target_user_id',p_target_id,'operation_id',p_operation_id));
    return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'operation_id',p_operation_id,
      'status',case when p_action='confirm' then 'confirmed' else 'cancelled' end);
  end if;
  if p_action='begin' then
    if not pg_try_advisory_xact_lock(hashtextextended(p_client_id,2081)) then
      raise exception 'delegation_conflict' using errcode='40001'; end if;
    lock table public.client_memberships,public.client_member_permissions in share row exclusive mode nowait;
    lock table public.platform_admins in share row exclusive mode nowait;
  end if;
  actual:=public.read_independent_support_admin_state(p_client_id,p_actor_id,p_target_id);
  if exists(select 1 from public.client_memberships where user_id=p_target_id and client_id<>p_client_id)
    or exists(select 1 from public.client_member_permissions where user_id=p_target_id and client_id<>p_client_id)
    or exists(select 1 from public.platform_admins where user_id=p_target_id)
  then raise exception 'credential_shared_account' using errcode='42501'; end if;
  select m.username into login from public.client_memberships m where m.client_id=p_client_id and m.user_id=p_target_id;
  if login is null or login !~ '^mgi-[a-z0-9._-]{3,14}-[0-9a-f]{12}$' then
    raise exception 'credential_not_generated' using errcode='42501'; end if;
  if exists(select 1 from mugo_admin_private.independent_credential_operations
    where target_id=p_target_id and completed_at is null) then
    raise exception 'credential_operation_pending' using errcode='40001'; end if;
  if p_action='begin' then
    if login is distinct from p_login then raise exception 'delegation_conflict' using errcode='40001'; end if;
    insert into mugo_admin_private.independent_credential_operations(operation_id,client_id,actor_id,target_id,login)
      values(p_operation_id,p_client_id,p_actor_id,p_target_id,login);
    insert into public.platform_audit_events(actor_user_id,client_id,event_type,details)
      values(p_actor_id,p_client_id,'independent_credential_begin',
        jsonb_build_object('target_user_id',p_target_id,'operation_id',p_operation_id));
  end if;
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'login',login,'operation_id',p_operation_id,
    'status',case when p_action='begin' then 'reserved' else 'eligible' end);
end;
$$;
revoke all on function public.independent_credential_operation(text,uuid,uuid,uuid,text,text) from public,anon,authenticated;
grant execute on function public.independent_credential_operation(text,uuid,uuid,uuid,text,text) to service_role;
notify pgrst,'reload schema';
commit;
