-- C3b: audited global support for existing independent local administrators.
begin;
create function public.read_independent_support_admin_state(p_client_id text,p_actor_id uuid,p_target_id uuid)
returns jsonb language plpgsql stable security invoker set search_path = '' as $$
declare actual jsonb; guarded boolean;
begin
  if p_client_id is null or p_actor_id is null or p_target_id is null or p_actor_id=p_target_id
    or not (exists(select 1 from public.platform_admins where user_id=p_actor_id and role='platform_admin')
       or exists(select 1 from public.client_memberships where user_id=p_actor_id and role='agency_admin' and status='active'))
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  actual:=public.read_independent_delegation_state(p_client_id,p_actor_id,p_target_id);
  if actual->'contract'->>'operation_mode' is distinct from 'independent'
    or coalesce((actual->>'target_internal')::boolean,true)
    or actual->'target'->>'status' is distinct from 'active'
    or coalesce(actual->'target'->>'role','') not in ('viewer','client_admin','owner','admin')
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  select membership_guard_enabled into guarded from public.tenant_commercial_modules where client_id=p_client_id;
  return actual || jsonb_build_object('membership_guard_enabled',guarded);
end;
$$;

create function public.change_independent_support_admin(p_client_id text,p_actor_id uuid,p_target_id uuid,p_expected_state jsonb,p_action text)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare actual jsonb; guarded boolean; new_role text;
begin
  if p_client_id is null or p_actor_id is null or p_target_id is null or p_expected_state is null
    or p_action is null or p_action not in ('promote','demote')
  then raise exception 'delegation_invalid' using errcode='22023'; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(p_client_id,2081)) then
    raise exception 'delegation_conflict' using errcode='40001'; end if;
  lock table public.client_memberships,public.client_member_permissions in share row exclusive mode nowait;
  lock table public.platform_admins in share mode nowait;
  actual:=public.read_independent_support_admin_state(p_client_id,p_actor_id,p_target_id);
  if actual is distinct from p_expected_state then
    raise exception 'delegation_conflict' using errcode='40001'; end if;
  guarded:=(actual->>'membership_guard_enabled')::boolean;
  if p_action='demote' then
    if actual->'target'->>'role' not in ('client_admin','owner','admin')
      or not exists(select 1 from public.client_memberships m
          where m.client_id=p_client_id and m.user_id<>p_target_id and m.status='active'
          and m.role in ('client_admin','owner','admin') and m.access_total and m.permission_preset='administrador'
          and not exists(select 1 from public.platform_admins p where p.user_id=m.user_id and p.role='platform_admin')
          and not exists(select 1 from public.client_memberships g where g.user_id=m.user_id and g.role in ('agency_admin','platform_admin','account_manager')))
      then raise exception 'independent_last_local_admin' using errcode='42501'; end if;
    new_role:='viewer';
  else
    new_role:='client_admin';
  end if;
  if guarded then perform mugo_admin_private.begin_membership_write(p_client_id,p_target_id); end if;
  delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id;
  update public.client_memberships set role=new_role,
    permission_preset=case when new_role='client_admin' then 'administrador' else 'personalizado' end,
    access_total=(new_role='client_admin'),view_all=(new_role='client_admin'),updated_at=now()
    where client_id=p_client_id and user_id=p_target_id;
  if guarded then perform mugo_admin_private.end_membership_write(p_client_id,p_target_id); end if;
  insert into public.platform_audit_events(actor_user_id,client_id,event_type,details)
    values(p_actor_id,p_client_id,'independent_support_admin_changed',
      jsonb_build_object('target_user_id',p_target_id,'action',p_action,'before',actual->'target',
        'role',new_role,'access_total',new_role='client_admin','membership_guard_enabled',guarded));
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'role',new_role,
    'access_total',new_role='client_admin','explicit_grants_reset',true);
end;
$$;
revoke all on function public.read_independent_support_admin_state(text,uuid,uuid) from public,anon,authenticated;
revoke all on function public.change_independent_support_admin(text,uuid,uuid,jsonb,text) from public,anon,authenticated;
grant execute on function public.read_independent_support_admin_state(text,uuid,uuid) to service_role;
grant execute on function public.change_independent_support_admin(text,uuid,uuid,jsonb,text) to service_role;
notify pgrst,'reload schema';
commit;
