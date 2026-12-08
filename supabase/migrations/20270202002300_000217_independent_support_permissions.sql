-- C3f: audited support of contract-scoped explicit local permissions.
begin;
create function public.read_independent_support_permission_state(p_client_id text,p_actor_id uuid,p_target_id uuid)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare actual jsonb; marker jsonb;
begin
  actual:=public.read_independent_support_admin_state(p_client_id,p_actor_id,p_target_id);
  if not coalesce((
    (actual->'target'->>'role'='viewer' and (actual->'target'->>'access_total')::boolean is false)
    or (actual->'target'->>'role' in ('client_admin','owner','admin')
      and (actual->'target'->>'access_total')::boolean is true
      and actual->'target'->>'permission_preset'='administrador')
  ),false) then raise exception 'delegation_denied' using errcode='42501'; end if;
  select jsonb_build_object('updated_at',m.updated_at,'username',m.username) into marker
    from public.client_memberships m where m.client_id=p_client_id and m.user_id=p_target_id;
  return actual||jsonb_build_object('membership_marker',marker);
end;
$$;
create function public.save_independent_support_permissions(
  p_client_id text,p_actor_id uuid,p_target_id uuid,p_expected_state jsonb,p_codes text[]
) returns jsonb language plpgsql security invoker set search_path='' as $$
declare actual jsonb; guarded boolean; special boolean; wanted text[]; modules jsonb; c text; grp text;
begin
  if p_client_id is null or p_actor_id is null or p_target_id is null or p_expected_state is null
    or p_codes is null or cardinality(p_codes)>100 or exists(select 1 from unnest(p_codes) x where x is null)
    or cardinality(p_codes)<>(select count(distinct x) from unnest(p_codes)x)
  then raise exception 'delegation_invalid' using errcode='22023'; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(p_client_id,2081)) then
    raise exception 'delegation_conflict' using errcode='40001'; end if;
  lock table public.client_memberships,public.client_member_permissions in share row exclusive mode nowait;
  lock table public.platform_admins in share mode nowait;
  actual:=public.read_independent_support_permission_state(p_client_id,p_actor_id,p_target_id);
  if actual is distinct from p_expected_state then raise exception 'delegation_conflict' using errcode='40001'; end if;
  guarded:=(actual->>'membership_guard_enabled')::boolean;
  special:=(actual->'target'->>'access_total')::boolean;
  modules:=actual->'contract'->'module_keys';
  foreach c in array p_codes loop
    grp:=split_part(c,'.',1);
    if c not in ('team.view','team.edit','tasks.view','tasks.edit','tasks.all','tasks.approve',
      'calendar.view','calendar.edit','final_approval.view','final_approval.edit','social_media.view','social_media.edit',
      'ecommerce.view','meta.view','google.view','customers.view','origins.view','media.view','media.edit',
      'social_report.view','social_report.edit','social_report.generate','clipping.view','clipping.edit',
      'creators.view','creators.edit','engagement.view','engagement.edit')
      or (special and c not in ('social_media.view','social_media.edit','tasks.approve','social_report.generate'))
      or not coalesce(case
        when c='tasks.approve' then modules ? 'social_media'
        when grp in ('team','tasks') then true
        when grp in ('calendar','final_approval','social_media') then modules ? 'social_media'
        when grp='customers' then modules ?| array['crm','email_marketing']
        when grp='origins' then modules ?| array['crm','whatsapp']
        when grp='clipping' then modules ?| array['clipping','benchmark']
        when grp='social_report' then modules ? 'reports'
        else modules ? grp end,false)
      then raise exception 'delegation_denied' using errcode='42501'; end if;
    if (not special and (c like '%.edit' or c in ('tasks.all','tasks.approve','social_report.generate'))
        and not ((grp||'.view')=any(p_codes)))
      or (c='social_media.edit' and not ('social_media.view'=any(p_codes)))
      or (c='calendar.view' and not array['final_approval.view','final_approval.edit']<@p_codes)
      then raise exception 'delegation_denied' using errcode='42501'; end if;
  end loop;
  select coalesce(array_agg(x order by x),array[]::text[]) into wanted from unnest(p_codes)x;
  if guarded then perform mugo_admin_private.begin_membership_write(p_client_id,p_target_id); end if;
  if special then
    delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id
      and permission_code in ('social_media.view','social_media.edit','tasks.approve','social_report.generate');
  else
    update public.client_memberships set permission_preset='personalizado',view_all=false,access_total=false,updated_at=now()
      where client_id=p_client_id and user_id=p_target_id;
    delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id;
  end if;
  insert into public.client_member_permissions(client_id,user_id,permission_code,granted)
    select p_client_id,p_target_id,x,true from unnest(wanted)x;
  if guarded then perform mugo_admin_private.end_membership_write(p_client_id,p_target_id); end if;
  insert into public.platform_audit_events(actor_user_id,client_id,event_type,details)
    values(p_actor_id,p_client_id,'independent_support_permissions_changed',
      jsonb_build_object('target_user_id',p_target_id,'before',actual->'target','codes',to_jsonb(wanted),
        'admin_special',special,'membership_guard_enabled',guarded));
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'codes',to_jsonb(wanted),'admin_special',special);
end;
$$;
revoke all on function public.read_independent_support_permission_state(text,uuid,uuid),
 public.save_independent_support_permissions(text,uuid,uuid,jsonb,text[]) from public,anon,authenticated;
grant execute on function public.read_independent_support_permission_state(text,uuid,uuid),
 public.save_independent_support_permissions(text,uuid,uuid,jsonb,text[]) to service_role;
notify pgrst,'reload schema';
commit;
