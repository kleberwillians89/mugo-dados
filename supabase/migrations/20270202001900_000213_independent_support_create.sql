-- C3c: audited global provisioning of a newly created synthetic identity.
begin;
create function public.create_independent_support_member_link(
  p_client_id text,p_actor_id uuid,p_target_id uuid,p_username text,p_expected_state jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare actual jsonb; snap jsonb; guarded boolean;
begin
  if p_client_id is null or p_actor_id is null then
    raise exception 'delegation_invalid' using errcode='22023';
  end if;
  if p_target_id is not null then
    if p_target_id=p_actor_id or p_username is null
      or p_username !~ '^mgi-[a-z0-9._-]{3,14}-[0-9a-f]{12}$' or p_expected_state is null then
      raise exception 'delegation_invalid' using errcode='22023';
    end if;
    if not pg_try_advisory_xact_lock(hashtextextended(p_client_id,2081)) then
      raise exception 'delegation_conflict' using errcode='40001';
    end if;
    lock table public.client_memberships,public.client_member_permissions in share row exclusive mode nowait;
    lock table public.platform_admins in share mode nowait;
  elsif p_username is not null or p_expected_state is not null then
    raise exception 'delegation_invalid' using errcode='22023';
  end if;
  if not (exists(select 1 from public.platform_admins where user_id=p_actor_id and role='platform_admin')
    or exists(select 1 from public.client_memberships where user_id=p_actor_id and role='agency_admin' and status='active')) then
    raise exception 'delegation_denied' using errcode='42501';
  end if;
  actual:=public.read_independent_delegation_state(p_client_id,p_actor_id,p_actor_id);
  if actual->'contract'->>'operation_mode' is distinct from 'independent' then
    raise exception 'delegation_denied' using errcode='42501';
  end if;
  select membership_guard_enabled into guarded from public.tenant_commercial_modules where client_id=p_client_id;
  if guarded is null then raise exception 'delegation_denied' using errcode='42501'; end if;
  snap:=(actual-'target'-'target_internal') || jsonb_build_object('membership_guard_enabled',guarded,'actor_id',p_actor_id);
  if p_target_id is null then return snap; end if;
  if snap is distinct from p_expected_state then
    raise exception 'delegation_conflict' using errcode='40001';
  end if;
  if exists(select 1 from public.client_memberships where user_id=p_target_id)
    or exists(select 1 from public.client_member_permissions where user_id=p_target_id)
    or exists(select 1 from public.platform_admins where user_id=p_target_id) then
    raise exception 'delegation_denied' using errcode='42501';
  end if;
  if guarded then perform mugo_admin_private.begin_membership_write(p_client_id,p_target_id); end if;
  insert into public.client_memberships(client_id,user_id,username,role,status,permission_preset,view_all,access_total)
    values(p_client_id,p_target_id,p_username,'viewer','active','personalizado',false,false);
  if guarded then perform mugo_admin_private.end_membership_write(p_client_id,p_target_id); end if;
  insert into public.platform_audit_events(actor_user_id,client_id,event_type,details)
    values(p_actor_id,p_client_id,'independent_support_member_created',
      jsonb_build_object('target_user_id',p_target_id,'role','viewer','membership_guard_enabled',guarded));
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'login',p_username,'codes','[]'::jsonb);
end;
$$;
revoke all on function public.create_independent_support_member_link(text,uuid,uuid,text,jsonb) from public,anon,authenticated;
grant execute on function public.create_independent_support_member_link(text,uuid,uuid,text,jsonb) to service_role;
notify pgrst,'reload schema';
commit;
