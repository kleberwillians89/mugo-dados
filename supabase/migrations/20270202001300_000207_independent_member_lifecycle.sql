-- C2c: local lifecycle of an ordinary independent-tenant membership.
-- Additive; does not mutate any existing data or Auth account on installation.
begin;
create function public.change_independent_member_lifecycle(
  p_client_id text,p_actor_id uuid,p_target_id uuid,p_expected_state jsonb,p_action text
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  actual jsonb;
  next_status text;
begin
  if p_client_id is null or p_actor_id is null or p_target_id is null or p_actor_id=p_target_id
     or p_expected_state is null or p_action is null or p_action not in ('deactivate','reactivate','remove')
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
    or actual->'target'->>'role' is distinct from 'viewer'
    or coalesce((actual->'target'->>'access_total')::boolean,true)
    or coalesce((actual->>'actor_internal')::boolean,true)
    or coalesce((actual->>'target_internal')::boolean,true)
    or coalesce(actual->'target'->>'status','') not in ('active','inactive')
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  if p_action='remove' then
    delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id;
    delete from public.client_memberships where client_id=p_client_id and user_id=p_target_id;
    return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'action',p_action,'account_preserved',true);
  end if;
  if (p_action='deactivate' and actual->'target'->>'status'<>'active')
    or (p_action='reactivate' and actual->'target'->>'status'<>'inactive') then
    raise exception 'delegation_conflict' using errcode='40001';
  end if;
  -- Reactivation cannot restore inherited or latent broad grants. The service
  -- verifies the complete explicit selection against the same contract snapshot.
  if p_action='reactivate' and (
    actual->'target'->>'permission_preset' is distinct from 'personalizado'
    or coalesce((actual->'target'->>'view_all')::boolean,true)
    or exists(select 1 from jsonb_each(actual->'target'->'overrides') v where v.value <> 'true'::jsonb)
  ) then raise exception 'delegation_denied' using errcode='42501'; end if;
  next_status := case when p_action='reactivate' then 'active' else 'inactive' end;
  update public.client_memberships set status=next_status,updated_at=now()
    where client_id=p_client_id and user_id=p_target_id;
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'action',p_action,'status',next_status);
end;
$$;
revoke all on function public.change_independent_member_lifecycle(text,uuid,uuid,jsonb,text) from public,anon,authenticated;
grant execute on function public.change_independent_member_lifecycle(text,uuid,uuid,jsonb,text) to service_role;
notify pgrst, 'reload schema';
commit;
