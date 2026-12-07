-- C2b: service-only compare-and-swap for ordinary independent-tenant members.
-- No role promotion, account creation, route activation or existing data change.
begin;
create function public.read_independent_delegation_state(p_client_id text,p_actor_id uuid,p_target_id uuid)
returns jsonb language sql stable security invoker set search_path = '' as $$
  select jsonb_build_object(
    'client_id',p_client_id,
    'contract',(select jsonb_build_object('version',c.version,'operation_mode',c.operation_mode,'module_keys',c.module_keys)
      from public.tenant_commercial_modules c where c.client_id=p_client_id),
    'actor',(select jsonb_build_object('user_id',m.user_id,'role',m.role,'status',m.status,'permission_preset',m.permission_preset,
      'view_all',m.view_all,'access_total',m.access_total,
      'overrides',coalesce((select jsonb_object_agg(p.permission_code,p.granted) from public.client_member_permissions p
        where p.client_id=m.client_id and p.user_id=m.user_id),'{}'::jsonb))
      from public.client_memberships m where m.client_id=p_client_id and m.user_id=p_actor_id),
    'target',(select jsonb_build_object('user_id',m.user_id,'role',m.role,'status',m.status,'permission_preset',m.permission_preset,
      'view_all',m.view_all,'access_total',m.access_total,
      'overrides',coalesce((select jsonb_object_agg(p.permission_code,p.granted) from public.client_member_permissions p
        where p.client_id=m.client_id and p.user_id=m.user_id),'{}'::jsonb))
      from public.client_memberships m where m.client_id=p_client_id and m.user_id=p_target_id),
    'actor_internal',exists(select 1 from public.platform_admins where user_id=p_actor_id and role='platform_admin')
      or exists(select 1 from public.client_memberships where user_id=p_actor_id and role in ('agency_admin','platform_admin','account_manager')),
    'target_internal',exists(select 1 from public.platform_admins where user_id=p_target_id and role='platform_admin')
      or exists(select 1 from public.client_memberships where user_id=p_target_id and role in ('agency_admin','platform_admin','account_manager'))
  )
$$;

create function public.save_independent_delegation(p_client_id text,p_actor_id uuid,p_target_id uuid,
    p_expected_state jsonb,p_codes text[])
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  actual jsonb;
  wanted text[];
begin
  if p_client_id is null or p_actor_id is null or p_target_id is null or p_actor_id=p_target_id
    or p_expected_state is null or p_codes is null or cardinality(p_codes)>100
    or exists(select 1 from unnest(p_codes) c where c is null or c not in (
      'team.view','team.edit','tasks.view','tasks.edit','tasks.all','tasks.approve',
      'calendar.view','calendar.edit','final_approval.view','final_approval.edit','social_media.view','social_media.edit',
      'ecommerce.view','meta.view','google.view','customers.view','origins.view','media.view','media.edit',
      'social_report.view','social_report.edit','social_report.generate','clipping.view','clipping.edit',
      'creators.view','creators.edit','engagement.view','engagement.edit'))
  then raise exception 'delegation_invalid' using errcode='22023'; end if;
  -- Same contract lock as the existing commercial config writer. NOWAIT table
  -- locks prevent a legacy multi-statement permission writer from interleaving
  -- within this short pilot transaction. Contention is a retryable conflict.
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
    or actual->'target'->>'status' is distinct from 'active'
    or actual->'target'->>'role' is distinct from 'viewer'
    or coalesce((actual->'target'->>'access_total')::boolean,true)
    or coalesce((actual->>'actor_internal')::boolean,true)
    or coalesce((actual->>'target_internal')::boolean,true)
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  -- The service has already checked the canonical permission policy against
  -- this exact snapshot. Store explicit rights only, no inherited broad flags.
  select coalesce(array_agg(distinct c order by c),array[]::text[]) into wanted from unnest(p_codes) c;
  update public.client_memberships set permission_preset='personalizado',view_all=false,access_total=false,updated_at=now()
    where client_id=p_client_id and user_id=p_target_id;
  delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id;
  insert into public.client_member_permissions(client_id,user_id,permission_code,granted)
    select p_client_id,p_target_id,c,true from unnest(wanted)c;
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'codes',to_jsonb(wanted));
end;
$$;
revoke all on function public.read_independent_delegation_state(text,uuid,uuid) from public,anon,authenticated;
revoke all on function public.save_independent_delegation(text,uuid,uuid,jsonb,text[]) from public,anon,authenticated;
grant execute on function public.read_independent_delegation_state(text,uuid,uuid) to service_role;
grant execute on function public.save_independent_delegation(text,uuid,uuid,jsonb,text[]) to service_role;
notify pgrst, 'reload schema';
commit;
