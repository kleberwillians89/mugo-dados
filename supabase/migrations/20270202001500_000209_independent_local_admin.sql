-- C2e: administrator transitions within one independent tenant.
-- Service-only. No data changes during installation.
begin;
create function public.change_independent_local_admin(
  p_client_id text,p_actor_id uuid,p_target_id uuid,p_expected_state jsonb,p_action text
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  actual jsonb;
  new_role text;
begin
  if p_client_id is null or p_actor_id is null or p_target_id is null or p_actor_id=p_target_id
     or p_expected_state is null or p_action is null or p_action not in ('promote','demote')
  then raise exception 'delegation_invalid' using errcode='22023'; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(p_client_id,2081)) then
    raise exception 'delegation_conflict' using errcode='40001';
  end if;
  lock table public.client_memberships in share row exclusive mode nowait;
  lock table public.client_member_permissions in share row exclusive mode nowait;
  lock table public.platform_admins in share mode nowait;
  actual := public.read_independent_delegation_state(p_client_id,p_actor_id,p_target_id);
  if actual is distinct from p_expected_state then
    raise exception 'delegation_conflict' using errcode='40001';
  end if;
  if actual->'contract'->>'operation_mode' is distinct from 'independent'
    or actual->'actor'->>'status' is distinct from 'active'
    or coalesce(actual->'actor'->>'role','') not in ('client_admin','owner','admin')
    or not coalesce((actual->'actor'->>'access_total')::boolean,false)
    or actual->'target'->>'status' is distinct from 'active'
    or coalesce((actual->>'actor_internal')::boolean,true)
    or coalesce((actual->>'target_internal')::boolean,true)
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  if p_action='promote' then
    if actual->'target'->>'role' is distinct from 'viewer'
       or coalesce((actual->'target'->>'access_total')::boolean,true)
    then raise exception 'delegation_denied' using errcode='42501'; end if;
    new_role := 'client_admin';
  else
    if coalesce(actual->'target'->>'role','') not in ('client_admin','owner','admin')
      or not coalesce((actual->'target'->>'access_total')::boolean,false)
    then raise exception 'delegation_denied' using errcode='42501'; end if;
    new_role := 'viewer';
  end if;
  -- The actor remains a separate, active local administrator under the locks.
  -- Remove explicit grants including paid AI and restricted opt-ins on both
  -- transitions; demotion leaves no hidden inherited access.
  delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id;
  update public.client_memberships
    set role=new_role,
      permission_preset=case when new_role='client_admin' then 'administrador' else 'personalizado' end,
      access_total=(new_role='client_admin'),view_all=(new_role='client_admin'),updated_at=now()
    where client_id=p_client_id and user_id=p_target_id;
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'role',new_role,
    'access_total',new_role='client_admin','explicit_grants_reset',true);
end;
$$;
revoke all on function public.change_independent_local_admin(text,uuid,uuid,jsonb,text) from public,anon,authenticated;
grant execute on function public.change_independent_local_admin(text,uuid,uuid,jsonb,text) to service_role;
notify pgrst, 'reload schema';
commit;
