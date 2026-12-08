-- C3a: dormant database write fence for the independent pilot.
-- Activation is separate from selecting the commercial operating mode.
begin;
alter table public.tenant_commercial_modules
  add column membership_guard_enabled boolean not null default false,
  add constraint commercial_membership_guard_independent_only
    check (not membership_guard_enabled or operation_mode='independent');

-- Only the five already reviewed service RPCs carry this function-local flag.
-- PostgreSQL restores function SET configuration upon return; it does not
-- authorize any caller or expose a new RPC to the browser.
alter function public.save_independent_delegation(text,uuid,uuid,jsonb,text[])
  set mugo.independent_membership_writer = 'reviewed';
alter function public.change_independent_member_lifecycle(text,uuid,uuid,jsonb,text)
  set mugo.independent_membership_writer = 'reviewed';
alter function public.create_independent_member_link(text,uuid,uuid,text,jsonb)
  set mugo.independent_membership_writer = 'reviewed';
alter function public.change_independent_local_admin(text,uuid,uuid,jsonb,text)
  set mugo.independent_membership_writer = 'reviewed';
alter function public.save_independent_admin_permissions(text,uuid,uuid,jsonb,text[])
  set mugo.independent_membership_writer = 'reviewed';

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
    reviewed:=(current_user='service_role'
        and coalesce(current_setting('mugo.independent_membership_writer',true),'')='reviewed'
        and tg_table_name in ('client_memberships','client_member_permissions'));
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
