-- C3a: dormant database write fence for the independent pilot.
-- Activation is separate from selecting the commercial operating mode.
begin;
alter table public.tenant_commercial_modules
  add column membership_guard_enabled boolean not null default false,
  add constraint commercial_membership_guard_independent_only
    check (not membership_guard_enabled or operation_mode='independent');

-- Private, transaction-scoped authorization marker. No custom GUC, new
-- superuser privilege, or security definer is required. The service role is
-- already trusted; this marker separates reviewed RPCs from legacy DML.
create schema mugo_admin_private;
revoke all on schema mugo_admin_private from public,anon,authenticated;
grant usage on schema mugo_admin_private to service_role;
create table mugo_admin_private.membership_writer_scope (
  backend_pid integer not null,
  transaction_id xid8 not null,
  client_id text not null,
  user_id uuid not null,
  primary key (backend_pid,transaction_id,client_id,user_id)
);
alter table mugo_admin_private.membership_writer_scope enable row level security;
revoke all on mugo_admin_private.membership_writer_scope from public,anon,authenticated;
grant select,insert,delete on mugo_admin_private.membership_writer_scope to service_role;

create function mugo_admin_private.require_membership_guard(p_client_id text)
returns void language plpgsql security invoker set search_path = '' as $$
begin
  if current_user<>'service_role' or not exists(select 1 from public.tenant_commercial_modules
      where client_id=p_client_id and membership_guard_enabled)
  then raise exception 'independent_membership_guard_disabled' using errcode='42501'; end if;
end;
$$;
create function mugo_admin_private.begin_membership_write(p_client_id text,p_user_id uuid)
returns void language plpgsql security invoker set search_path = '' as $$
begin
  perform mugo_admin_private.require_membership_guard(p_client_id);
  insert into mugo_admin_private.membership_writer_scope(backend_pid,transaction_id,client_id,user_id)
    values(pg_backend_pid(),pg_current_xact_id(),p_client_id,p_user_id);
end;
$$;
create function mugo_admin_private.end_membership_write(p_client_id text,p_user_id uuid)
returns void language plpgsql security invoker set search_path = '' as $$
begin
  delete from mugo_admin_private.membership_writer_scope
    where backend_pid=pg_backend_pid() and transaction_id=pg_current_xact_id()
      and client_id=p_client_id and user_id=p_user_id;
  if not found then raise exception 'independent_writer_scope_missing' using errcode='42501'; end if;
end;
$$;
revoke all on function mugo_admin_private.require_membership_guard(text) from public,anon,authenticated;
revoke all on function mugo_admin_private.begin_membership_write(text,uuid) from public,anon,authenticated;
revoke all on function mugo_admin_private.end_membership_write(text,uuid) from public,anon,authenticated;
grant execute on function mugo_admin_private.require_membership_guard(text) to service_role;
grant execute on function mugo_admin_private.begin_membership_write(text,uuid) to service_role;
grant execute on function mugo_admin_private.end_membership_write(text,uuid) to service_role;

-- Replace only reviewed RPCs with their existing bodies plus narrow markers.
-- Any failure rolls back marker and writes together. All return paths close
-- the marker before returning. Existing signatures and ACLs remain intact.
create or replace function public.save_independent_delegation(p_client_id text,p_actor_id uuid,p_target_id uuid,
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
  perform mugo_admin_private.begin_membership_write(p_client_id,p_target_id);
  update public.client_memberships set permission_preset='personalizado',view_all=false,access_total=false,updated_at=now()
    where client_id=p_client_id and user_id=p_target_id;
  delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id;
  insert into public.client_member_permissions(client_id,user_id,permission_code,granted)
    select p_client_id,p_target_id,c,true from unnest(wanted)c;
  perform mugo_admin_private.end_membership_write(p_client_id,p_target_id);
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'codes',to_jsonb(wanted));
end;
$$;

create or replace function public.change_independent_member_lifecycle(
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
    perform mugo_admin_private.begin_membership_write(p_client_id,p_target_id);
    delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id;
    delete from public.client_memberships where client_id=p_client_id and user_id=p_target_id;
    perform mugo_admin_private.end_membership_write(p_client_id,p_target_id);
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
  perform mugo_admin_private.begin_membership_write(p_client_id,p_target_id);
  update public.client_memberships set status=next_status,updated_at=now()
    where client_id=p_client_id and user_id=p_target_id;
  perform mugo_admin_private.end_membership_write(p_client_id,p_target_id);
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'action',p_action,'status',next_status);
end;
$$;

create or replace function public.create_independent_member_link(
  p_client_id text,p_actor_id uuid,p_target_id uuid,p_username text,p_expected_state jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  actual jsonb;
  actor_state jsonb;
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
    lock table public.client_memberships in share row exclusive mode nowait;
    lock table public.client_member_permissions in share row exclusive mode nowait;
    lock table public.platform_admins in share mode nowait;
  elsif p_username is not null or p_expected_state is not null then
    raise exception 'delegation_invalid' using errcode='22023';
  end if;
  actual := public.read_independent_delegation_state(p_client_id,p_actor_id,p_actor_id);
  actor_state := actual - 'target' - 'target_internal';
  if actual->'contract'->>'operation_mode' is distinct from 'independent'
    or actual->'actor'->>'status' is distinct from 'active'
    or coalesce(actual->'actor'->>'role','') not in ('client_admin','owner','admin')
    or not coalesce((actual->'actor'->>'access_total')::boolean,false)
    or coalesce((actual->>'actor_internal')::boolean,true) then
    raise exception 'delegation_denied' using errcode='42501';
  end if;
  perform mugo_admin_private.require_membership_guard(p_client_id);
  if p_target_id is null then return actor_state; end if;
  if actor_state is distinct from p_expected_state then
    raise exception 'delegation_conflict' using errcode='40001';
  end if;
  -- This path is exclusively for an identity just created by the Auth Admin API.
  -- Refuse any pre-existing membership, latent permissions or internal role.
  if exists(select 1 from public.client_memberships where user_id=p_target_id)
    or exists(select 1 from public.client_member_permissions where user_id=p_target_id)
    or exists(select 1 from public.platform_admins where user_id=p_target_id)
    then raise exception 'delegation_denied' using errcode='42501'; end if;
  perform mugo_admin_private.begin_membership_write(p_client_id,p_target_id);
  insert into public.client_memberships(client_id,user_id,username,role,status,permission_preset,view_all,access_total)
    values(p_client_id,p_target_id,p_username,'viewer','active','personalizado',false,false);
  perform mugo_admin_private.end_membership_write(p_client_id,p_target_id);
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'login',p_username,'codes','[]'::jsonb);
end;
$$;

create or replace function public.change_independent_local_admin(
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
  perform mugo_admin_private.begin_membership_write(p_client_id,p_target_id);
  delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id;
  update public.client_memberships
    set role=new_role,
      permission_preset=case when new_role='client_admin' then 'administrador' else 'personalizado' end,
      access_total=(new_role='client_admin'),view_all=(new_role='client_admin'),updated_at=now()
    where client_id=p_client_id and user_id=p_target_id;
  perform mugo_admin_private.end_membership_write(p_client_id,p_target_id);
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'role',new_role,
    'access_total',new_role='client_admin','explicit_grants_reset',true);
end;
$$;

create or replace function public.save_independent_admin_permissions(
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
  perform mugo_admin_private.begin_membership_write(p_client_id,p_target_id);
  delete from public.client_member_permissions where client_id=p_client_id and user_id=p_target_id
    and permission_code in ('social_media.view','social_media.edit','tasks.approve','social_report.generate');
  insert into public.client_member_permissions(client_id,user_id,permission_code,granted)
    select p_client_id,p_target_id,c,true from unnest(wanted)c;
  perform mugo_admin_private.end_membership_write(p_client_id,p_target_id);
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'codes',to_jsonb(wanted));
end;
$$;

-- Use the commercial transaction lock, also for unfenced tenants, so an
-- activation cannot race a single legacy write. NOWAIT avoids lock inversion
-- with the reviewed RPCs that also take table locks.
create function public.guard_independent_membership_write()
returns trigger language plpgsql security invoker set search_path = '' as $$
declare
  cid text;
  cids text[];
  guarded boolean;
  reviewed boolean;
  target_uid uuid;
begin
  if tg_op='INSERT' then
    cids:=array[new.client_id];
  elsif tg_op='DELETE' then
    cids:=array[old.client_id];
  else
    cids:=array[old.client_id,new.client_id];
  end if;
  for cid in select distinct item from unnest(cids) item order by item loop
    if not pg_try_advisory_xact_lock(hashtextextended(cid,2081)) then
      raise exception 'delegation_conflict' using errcode='40001';
    end if;
    guarded:=exists(select 1 from public.tenant_commercial_modules c
              where c.client_id=cid and c.membership_guard_enabled);
    reviewed:=false;
    if current_user='service_role' and tg_table_name in ('client_memberships','client_member_permissions') then
      -- A reviewed operation cannot move a membership to another tenant or user.
      if tg_op='UPDATE' and (old.client_id is distinct from new.client_id or old.user_id is distinct from new.user_id) then
        target_uid:=null;
      elsif tg_op='DELETE' then target_uid:=old.user_id;
      else target_uid:=new.user_id;
      end if;
      reviewed:=exists(select 1 from mugo_admin_private.membership_writer_scope w
        where w.backend_pid=pg_backend_pid() and w.transaction_id=pg_current_xact_id_if_assigned()
          and w.client_id=cid and w.user_id=target_uid);
    end if;
    if guarded and not reviewed then
      raise exception 'independent_legacy_write_blocked' using errcode='42501';
    elsif reviewed and not guarded then
      raise exception 'independent_membership_guard_disabled' using errcode='42501';
    end if;
  end loop;
  if tg_op='DELETE' then return old; end if;
  return new;
end;
$$;
revoke all on function public.guard_independent_membership_write() from public,anon,authenticated;
grant execute on function public.guard_independent_membership_write() to service_role;
create trigger independent_membership_write_guard before insert or update or delete
  on public.client_memberships for each row execute function public.guard_independent_membership_write();
create trigger independent_permission_write_guard before insert or update or delete
  on public.client_member_permissions for each row execute function public.guard_independent_membership_write();
-- Legacy invitation acceptance can rewrite membership roles, including the Auth
-- confirmation trigger. No legacy invitations are written for a fenced tenant.
create trigger independent_invitation_write_guard before insert or update or delete
  on public.user_invitations for each row execute function public.guard_independent_membership_write();

create function public.guard_independent_membership_config()
returns trigger language plpgsql security invoker set search_path = '' as $$
declare
  cid text;
begin
  if tg_op='DELETE' then
    cid:=old.client_id;
  else
    cid:=new.client_id;
    if tg_op='UPDATE' and old.client_id is distinct from new.client_id then
      raise exception 'commercial_config_client_immutable' using errcode='22023';
    end if;
  end if;
  if not pg_try_advisory_xact_lock(hashtextextended(cid,2081)) then
    raise exception 'delegation_conflict' using errcode='40001';
  end if;
  if tg_op='DELETE' then
    if old.membership_guard_enabled then
      raise exception 'independent_legacy_write_blocked' using errcode='42501';
    end if;
    return old;
  end if;
  if new.membership_guard_enabled then
    if exists(select 1 from public.user_invitations i
      where i.client_id=cid and i.accepted_at is null and i.revoked_at is null and i.expires_at>now())
    then raise exception 'independent_pending_invitation' using errcode='22023'; end if;
    if not exists(select 1 from public.client_memberships m where m.client_id=cid
      and m.status='active' and m.role in ('client_admin','owner','admin')
      and m.access_total and m.permission_preset='administrador'
      and not exists(select 1 from public.platform_admins p where p.user_id=m.user_id and p.role='platform_admin')
      and not exists(select 1 from public.client_memberships g where g.user_id=m.user_id and g.role in ('agency_admin','platform_admin','account_manager')))
    then raise exception 'independent_local_admin_required' using errcode='22023'; end if;
  end if;
  return new;
end;
$$;
revoke all on function public.guard_independent_membership_config() from public,anon,authenticated;
grant execute on function public.guard_independent_membership_config() to service_role;
create trigger independent_membership_config_guard before insert or update or delete
  on public.tenant_commercial_modules for each row execute function public.guard_independent_membership_config();

notify pgrst, 'reload schema';
commit;
