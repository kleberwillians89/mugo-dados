-- Global support for ordinary local membership lifecycle, independent of 000215.
begin;
create function public.read_independent_support_lifecycle_state(p_client_id text,p_actor_id uuid,p_target_id uuid)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare actual jsonb; guarded boolean; marker jsonb;
begin
  if p_client_id is null or p_actor_id is null or p_target_id is null or p_actor_id=p_target_id
    or not (exists(select 1 from public.platform_admins where user_id=p_actor_id and role='platform_admin')
      or exists(select 1 from public.client_memberships where user_id=p_actor_id and role='agency_admin' and status='active'))
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  actual:=public.read_independent_delegation_state(p_client_id,p_actor_id,p_target_id);
  if actual->'contract'->>'operation_mode' is distinct from 'independent'
    or coalesce((actual->>'target_internal')::boolean,true)
    or actual->'target'->>'role' is distinct from 'viewer'
    or coalesce((actual->'target'->>'access_total')::boolean,true)
    or coalesce(actual->'target'->>'status','') not in ('active','inactive')
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  select membership_guard_enabled into guarded from public.tenant_commercial_modules where client_id=p_client_id;
  select jsonb_build_object('updated_at',m.updated_at,'username',m.username) into marker
    from public.client_memberships m where m.client_id=p_client_id and m.user_id=p_target_id;
  return actual||jsonb_build_object('membership_guard_enabled',guarded,'membership_marker',marker);
end;
$$;

create function public.change_independent_support_lifecycle(
  p_client_id text,p_actor_id uuid,p_target_id uuid,p_expected_state jsonb,p_action text
) returns jsonb language plpgsql security invoker set search_path='' as $$
declare actual jsonb; guarded boolean; current_status text; next_status text;
begin
  if p_client_id is null or p_actor_id is null or p_target_id is null or p_expected_state is null
    or p_action is null or p_action not in ('deactivate','reactivate','remove')
  then raise exception 'delegation_invalid' using errcode='22023'; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(p_client_id,2081)) then
    raise exception 'delegation_conflict' using errcode='40001'; end if;
  lock table public.client_memberships,public.client_member_permissions in share row exclusive mode nowait;
  lock table public.platform_admins in share mode nowait;
  actual:=public.read_independent_support_lifecycle_state(p_client_id,p_actor_id,p_target_id);
  if actual is distinct from p_expected_state then raise exception 'delegation_conflict' using errcode='40001'; end if;
  guarded:=(actual->>'membership_guard_enabled')::boolean;
  current_status:=actual->'target'->>'status';
  if (p_action='deactivate' and current_status<>'active') or (p_action='reactivate' and current_status<>'inactive') then
    raise exception 'delegation_conflict' using errcode='40001'; end if;
  if guarded then perform mugo_admin_private.begin_membership_write(p_client_id,p_target_id); end if;
  if p_action='remove' then
    delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id;
    delete from public.client_memberships where client_id=p_client_id and user_id=p_target_id;
  elsif p_action='reactivate' then
    -- Do not restore any latent or previously paid permissions.
    delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id;
    update public.client_memberships set status='active',permission_preset='personalizado',
      view_all=false,access_total=false,updated_at=now() where client_id=p_client_id and user_id=p_target_id;
    next_status:='active';
  else
    update public.client_memberships set status='inactive',updated_at=now()
      where client_id=p_client_id and user_id=p_target_id;
    next_status:='inactive';
  end if;
  if guarded then perform mugo_admin_private.end_membership_write(p_client_id,p_target_id); end if;
  insert into public.platform_audit_events(actor_user_id,client_id,event_type,details)
    values(p_actor_id,p_client_id,'independent_support_lifecycle_changed',
      jsonb_build_object('target_user_id',p_target_id,'action',p_action,'before',actual->'target',
        'status',next_status,'explicit_grants_reset',p_action='reactivate','membership_guard_enabled',guarded));
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'action',p_action,
    'status',next_status,'account_preserved',true,'explicit_grants_reset',p_action='reactivate');
end;
$$;
revoke all on function public.read_independent_support_lifecycle_state(text,uuid,uuid),
  public.change_independent_support_lifecycle(text,uuid,uuid,jsonb,text) from public,anon,authenticated;
grant execute on function public.read_independent_support_lifecycle_state(text,uuid,uuid),
  public.change_independent_support_lifecycle(text,uuid,uuid,jsonb,text) to service_role;
notify pgrst,'reload schema';
commit;
