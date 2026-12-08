-- C2f: explicit special grants for active local administrators only.
begin;
create function public.save_independent_admin_permissions(
  p_client_id text,p_actor_id uuid,p_target_id uuid,p_expected_state jsonb,p_codes text[]
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  actual jsonb;
  wanted text[];
begin
  if p_client_id is null or p_actor_id is null or p_target_id is null
     or p_expected_state is null or p_codes is null or cardinality(p_codes)>4
     or exists(select 1 from unnest(p_codes) c where c is null or c not in
       ('social_media.view','social_media.edit','tasks.approve','social_report.generate'))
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
    or coalesce(actual->'target'->>'role','') not in ('client_admin','owner','admin')
    or not coalesce((actual->'target'->>'access_total')::boolean,false)
    or actual->'target'->>'permission_preset' is distinct from 'administrador'
    or coalesce((actual->>'actor_internal')::boolean,true)
    or coalesce((actual->>'target_internal')::boolean,true)
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  -- The service checks eligibility against this exact snapshot; repeat the
  -- narrow commercial prerequisites here as defense in depth.
  if (p_codes && array['social_media.view','social_media.edit','tasks.approve']
      and not coalesce((actual->'contract'->'module_keys') ? 'social_media',false))
    or ('social_report.generate'=any(p_codes) and not coalesce((actual->'contract'->'module_keys') ? 'reports',false))
    or ('social_media.edit'=any(p_codes) and not ('social_media.view'=any(p_codes)))
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  select coalesce(array_agg(distinct c order by c),array[]::text[]) into wanted from unnest(p_codes)c;
  delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id
    and permission_code in ('social_media.view','social_media.edit','tasks.approve','social_report.generate');
  insert into public.client_member_permissions(client_id,user_id,permission_code,granted)
    select p_client_id,p_target_id,c,true from unnest(wanted)c;
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'codes',to_jsonb(wanted));
end;
$$;
revoke all on function public.save_independent_admin_permissions(text,uuid,uuid,jsonb,text[]) from public,anon,authenticated;
grant execute on function public.save_independent_admin_permissions(text,uuid,uuid,jsonb,text[]) to service_role;
notify pgrst, 'reload schema';
commit;
