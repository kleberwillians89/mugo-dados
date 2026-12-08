-- Durable evidence of global provisioning; never stores credentials.
begin;
create table mugo_admin_private.independent_provisioning_attempts (
  login text primary key check(login ~ '^mgi-[a-z0-9._-]{3,14}-[0-9a-f]{12}$'),
  client_id text not null,
  actor_id uuid not null,
  target_id uuid unique,
  started_at timestamptz not null default now(),
  completed_at timestamptz,
  check(completed_at is null or target_id is not null)
);
alter table mugo_admin_private.independent_provisioning_attempts enable row level security;
revoke all on mugo_admin_private.independent_provisioning_attempts from public,anon,authenticated;
grant select,insert,update on mugo_admin_private.independent_provisioning_attempts to service_role;

create function public.independent_provisioning_attempt(
  p_client_id text,p_actor_id uuid,p_login text,p_action text,p_target_id uuid,p_expected_state jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare actual jsonb; attempt mugo_admin_private.independent_provisioning_attempts%rowtype; result jsonb;
begin
  if p_client_id is null or p_actor_id is null or p_login is null
    or p_login !~ '^mgi-[a-z0-9._-]{3,14}-[0-9a-f]{12}$'
    or p_action is null or p_action not in ('start','identify','finish','inspect','recover')
  then raise exception 'delegation_invalid' using errcode='22023'; end if;
  -- Use the existing global authorization and contract check.
  actual:=public.create_independent_support_member_link(p_client_id,p_actor_id,null,null,null);
  if p_action<>'inspect' and actual is distinct from p_expected_state then
    raise exception 'delegation_conflict' using errcode='40001'; end if;
  if p_action='start' then
    if p_target_id is not null then raise exception 'delegation_invalid' using errcode='22023'; end if;
    insert into mugo_admin_private.independent_provisioning_attempts(login,client_id,actor_id)
      values(p_login,p_client_id,p_actor_id);
    return jsonb_build_object('client_id',p_client_id,'login',p_login,'status','pending');
  end if;
  select * into attempt from mugo_admin_private.independent_provisioning_attempts
    where login=p_login and client_id=p_client_id for update nowait;
  if not found then raise exception 'delegation_denied' using errcode='42501'; end if;
  if p_action='inspect' then
    return jsonb_build_object('client_id',p_client_id,'login',p_login,'target_id',attempt.target_id,
      'status',case when attempt.completed_at is not null then 'completed'
                    when attempt.target_id is not null then 'identified' else 'pending' end);
  end if;
  if attempt.completed_at is not null or p_target_id is null or p_target_id=p_actor_id
    or (p_action<>'recover' and attempt.actor_id<>p_actor_id)
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  if p_action='identify' then
    if attempt.target_id is not null then raise exception 'delegation_conflict' using errcode='40001'; end if;
    update mugo_admin_private.independent_provisioning_attempts set target_id=p_target_id where login=p_login;
    return jsonb_build_object('client_id',p_client_id,'login',p_login,'status','identified');
  end if;
  if attempt.target_id is distinct from p_target_id then raise exception 'delegation_denied' using errcode='42501'; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(p_client_id,2081)) then
    raise exception 'delegation_conflict' using errcode='40001'; end if;
  lock table public.client_memberships,public.client_member_permissions in share row exclusive mode nowait;
  lock table public.platform_admins in share mode nowait;
  if exists(select 1 from public.platform_audit_events where event_type='independent_support_member_created'
      and details->>'target_user_id'=p_target_id::text) then
    raise exception 'delegation_denied' using errcode='42501'; end if;
  -- The original reviewed writer rechecks authority and target isolation under
  -- its existing locks; a completed attempt can never be reopened.
  result:=public.create_independent_support_member_link(p_client_id,p_actor_id,p_target_id,p_login,p_expected_state);
  if p_action='recover' then
    insert into public.platform_audit_events(actor_user_id,client_id,event_type,details)
      values(p_actor_id,p_client_id,'independent_support_member_recovered',jsonb_build_object('target_user_id',p_target_id));
  end if;
  update mugo_admin_private.independent_provisioning_attempts set completed_at=now() where login=p_login;
  return result;
end;
$$;
revoke all on function public.independent_provisioning_attempt(text,uuid,text,text,uuid,jsonb) from public,anon,authenticated;
grant execute on function public.independent_provisioning_attempt(text,uuid,text,text,uuid,jsonb) to service_role;
notify pgrst,'reload schema';
commit;
