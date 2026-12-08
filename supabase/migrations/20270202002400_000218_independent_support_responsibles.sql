-- C3g: audited, tenant-specific links of existing internal Mugô staff.
begin;
create function public.read_independent_support_responsible_state(p_client_id text,p_actor_id uuid,p_target_id uuid)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare actual jsonb; guarded boolean; anchored boolean; marker jsonb;
begin
  if p_client_id is null or p_actor_id is null or p_target_id is null or p_actor_id=p_target_id
    or not (exists(select 1 from public.platform_admins where user_id=p_actor_id and role='platform_admin')
      or exists(select 1 from public.client_memberships where user_id=p_actor_id and role='agency_admin' and status='active'))
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  actual:=public.read_independent_delegation_state(p_client_id,p_actor_id,p_target_id);
  if actual->'contract'->>'operation_mode' is distinct from 'independent'
    or coalesce((actual->>'target_internal')::boolean,false) is not true
    or (actual->'target'<>'null'::jsonb and actual->'target'->>'role' is distinct from 'account_manager')
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  -- Require an independently established internal identity, not a new role
  -- inferred from a client account or an inactive legacy assignment.
  anchored:=exists(select 1 from public.platform_admins where user_id=p_target_id and role='platform_admin')
    or exists(select 1 from public.client_memberships where user_id=p_target_id and client_id<>p_client_id
      and role in ('agency_admin','platform_admin','account_manager') and status='active');
  if not anchored then raise exception 'responsible_anchor_required' using errcode='42501'; end if;
  select membership_guard_enabled into guarded from public.tenant_commercial_modules where client_id=p_client_id;
  select jsonb_build_object('updated_at',updated_at,'username',username) into marker
    from public.client_memberships where client_id=p_client_id and user_id=p_target_id;
  return actual||jsonb_build_object('membership_guard_enabled',guarded,'membership_marker',marker,'anchored',anchored);
end;
$$;
create function public.change_independent_support_responsible(
 p_client_id text,p_actor_id uuid,p_target_id uuid,p_expected_state jsonb,p_action text
) returns jsonb language plpgsql security invoker set search_path='' as $$
declare actual jsonb; guarded boolean;
begin
  if p_client_id is null or p_actor_id is null or p_target_id is null or p_expected_state is null
    or p_action is null or p_action not in ('link','unlink')
  then raise exception 'delegation_invalid' using errcode='22023'; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(p_client_id,2081)) then
    raise exception 'delegation_conflict' using errcode='40001'; end if;
  lock table public.client_memberships,public.client_member_permissions in share row exclusive mode nowait;
  lock table public.platform_admins in share mode nowait;
  actual:=public.read_independent_support_responsible_state(p_client_id,p_actor_id,p_target_id);
  if actual is distinct from p_expected_state then raise exception 'delegation_conflict' using errcode='40001'; end if;
  if (p_action='link' and (actual->'target'<>'null'::jsonb or exists(select 1 from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id)))
    or (p_action='unlink' and actual->'target'->>'role' is distinct from 'account_manager')
  then raise exception 'delegation_conflict' using errcode='40001'; end if;
  guarded:=(actual->>'membership_guard_enabled')::boolean;
  if guarded then perform mugo_admin_private.begin_membership_write(p_client_id,p_target_id); end if;
  if p_action='link' then
    insert into public.client_memberships(client_id,user_id,role,status,permission_preset,view_all,access_total)
      values(p_client_id,p_target_id,'account_manager','active',null,false,false);
  else
    delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id;
    delete from public.client_memberships where client_id=p_client_id and user_id=p_target_id;
  end if;
  if guarded then perform mugo_admin_private.end_membership_write(p_client_id,p_target_id); end if;
  insert into public.platform_audit_events(actor_user_id,client_id,event_type,details)
    values(p_actor_id,p_client_id,'independent_support_responsible_changed',
      jsonb_build_object('target_user_id',p_target_id,'action',p_action,'before',actual->'target',
        'membership_guard_enabled',guarded));
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'action',p_action,'account_preserved',true);
end;
$$;
-- Candidate directory contains only already-established active internal identities,
-- and excludes users already linked to the selected company.
create function public.list_independent_support_responsibles(p_client_id text,p_actor_id uuid)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare candidates jsonb;
begin
  if p_client_id is null or p_actor_id is null
    or not exists(select 1 from public.tenant_commercial_modules where client_id=p_client_id and operation_mode='independent')
    or not (exists(select 1 from public.platform_admins where user_id=p_actor_id and role='platform_admin')
      or exists(select 1 from public.client_memberships where user_id=p_actor_id and role='agency_admin' and status='active'))
  then raise exception 'delegation_denied' using errcode='42501'; end if;
  select coalesce(jsonb_agg(u.user_id order by u.user_id),'[]'::jsonb) into candidates from (
    select user_id from public.platform_admins where role='platform_admin'
    union select user_id from public.client_memberships where client_id<>p_client_id
      and role in ('agency_admin','platform_admin','account_manager') and status='active'
  ) u where u.user_id<>p_actor_id
    and not exists(select 1 from public.client_memberships m where m.client_id=p_client_id and m.user_id=u.user_id)
    and not exists(select 1 from public.client_member_permissions p where p.client_id=p_client_id and p.user_id=u.user_id);
  return jsonb_build_object('client_id',p_client_id,'user_ids',candidates);
end;
$$;
revoke all on function public.read_independent_support_responsible_state(text,uuid,uuid),
 public.change_independent_support_responsible(text,uuid,uuid,jsonb,text),
 public.list_independent_support_responsibles(text,uuid) from public,anon,authenticated;
grant execute on function public.read_independent_support_responsible_state(text,uuid,uuid),
 public.change_independent_support_responsible(text,uuid,uuid,jsonb,text),
 public.list_independent_support_responsibles(text,uuid) to service_role;
notify pgrst,'reload schema';
commit;
