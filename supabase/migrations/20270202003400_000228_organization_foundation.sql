-- Dormant administrative grouping; no operational authorization inheritance.
begin;
create table public.organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null check (char_length(btrim(name)) between 1 and 160),
  status text not null default 'active' check (status in ('active','inactive')),
  created_at timestamptz not null default now()
);
create table public.organization_clients (
  organization_id uuid not null references public.organizations(id) on delete restrict,
  client_id text not null references public.clients(id) on delete restrict,
  status text not null default 'active' check (status in ('active','inactive')),
  created_at timestamptz not null default now(),
  primary key (organization_id,client_id)
);
create unique index organization_clients_one_active_owner
  on public.organization_clients(client_id) where status='active';
create table public.organization_memberships (
  organization_id uuid not null references public.organizations(id) on delete restrict,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null check (role in ('organization_admin','organization_manager','organization_member')),
  status text not null default 'active' check (status in ('active','inactive')),
  created_at timestamptz not null default now(),
  primary key (organization_id,user_id)
);
create index organization_memberships_user_id_idx on public.organization_memberships(user_id);
alter table public.organizations enable row level security;
alter table public.organization_clients enable row level security;
alter table public.organization_memberships enable row level security;
revoke all on public.organizations,public.organization_clients,public.organization_memberships
  from public,anon,authenticated,service_role;
grant select on public.organizations,public.organization_clients,public.organization_memberships to service_role;
-- Managerial scope only; callers must bind p_actor_id to authenticated identity.
-- Never use this result as an operational tenant authorization.
create function public.read_organization_overview_scope(p_organization_id uuid,p_actor_id uuid)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare result jsonb;
begin
  -- A single SQL snapshot checks authority and projects the minimum data.
  select jsonb_build_object('organization_id',o.id,'organization_name',o.name,
    'clients',coalesce((
      select jsonb_agg(jsonb_build_object('client_id',c.id,'name',c.name,'status',c.status) order by c.name,c.id)
      from public.organization_clients oc join public.clients c on c.id=oc.client_id
      where oc.organization_id=o.id and oc.status='active'
    ),'[]'::jsonb))
  into result
  from public.organizations o
  where o.id=p_organization_id and o.status='active' and (
    exists(select 1 from public.platform_admins a where a.user_id=p_actor_id and a.role='platform_admin')
    or (exists(select 1 from public.organization_memberships m where m.organization_id=o.id and m.user_id=p_actor_id
         and m.status='active' and m.role in ('organization_admin','organization_manager'))
        and not exists(select 1 from public.client_memberships a where a.user_id=p_actor_id
          and a.role in ('agency_admin','platform_admin','account_manager'))));
  if result is null then
    raise exception 'organization_overview_denied' using errcode='42501';
  end if;
  return result;
end;
$$;
revoke all on function public.read_organization_overview_scope(uuid,uuid) from public,anon,authenticated;
grant execute on function public.read_organization_overview_scope(uuid,uuid) to service_role;
-- No operational access, legacy data changes or new user grants.
-- No direct writes for the service role. A private, non-exposed schema contains
-- the narrow write capabilities; the exposed wrappers remain SECURITY INVOKER.
-- The trusted backend must supply the actor from verified authentication.
alter table public.organization_memberships
  add column version bigint not null default 1 check (version>0),
  drop constraint organization_memberships_user_id_fkey,
  add constraint organization_memberships_user_id_fkey
    foreign key (user_id) references auth.users(id) on delete restrict;
alter table public.organization_clients
  add column version bigint not null default 1 check (version>0);
create table public.organization_audit_events (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete restrict,
  actor_user_id uuid not null,
  event_type text not null check (event_type in ('created','member_changed','client_changed')),
  target_id text not null,
  before_state jsonb,
  after_state jsonb not null,
  created_at timestamptz not null default now()
);
create index organization_audit_events_org_idx on public.organization_audit_events(organization_id,created_at);
alter table public.organization_audit_events enable row level security;
revoke all on public.organization_audit_events from public,anon,authenticated,service_role;
grant select on public.organization_audit_events to service_role;

create schema mugo_organization_private;
revoke all on schema mugo_organization_private from public,anon,authenticated,service_role;
grant usage on schema mugo_organization_private to service_role;

-- Called only inside the private write functions, with legacy authority tables
-- held against concurrent writers. Do not classify by metadata or a global cache.
create function mugo_organization_private.is_global(p_actor_id uuid)
returns boolean language sql stable security invoker set search_path='' as $$
  select exists(select 1 from public.platform_admins where user_id=p_actor_id and role='platform_admin')
$$;
create function mugo_organization_private.is_internal(p_user_id uuid)
returns boolean language sql stable security invoker set search_path='' as $$
  select mugo_organization_private.is_global(p_user_id)
    or exists(select 1 from public.client_memberships where user_id=p_user_id and role in ('agency_admin','platform_admin','account_manager'))
$$;

create function mugo_organization_private.create_organization(p_actor_id uuid,p_name text,p_initial_admin uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
declare oid uuid;
begin
  if p_actor_id is null or p_initial_admin is null or p_name is null or char_length(btrim(p_name)) not between 1 and 160
  then raise exception 'organization_invalid' using errcode='22023'; end if;
  lock table public.platform_admins,public.client_memberships in share mode nowait;
  if not mugo_organization_private.is_global(p_actor_id) or mugo_organization_private.is_internal(p_initial_admin)
  then raise exception 'organization_denied' using errcode='42501'; end if;
  insert into public.organizations(name) values(btrim(p_name)) returning id into oid;
  insert into public.organization_memberships(organization_id,user_id,role,status)
    values(oid,p_initial_admin,'organization_admin','active');
  insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,after_state)
    values(oid,p_actor_id,'created',p_initial_admin::text,jsonb_build_object('name',btrim(p_name),'role','organization_admin','status','active','version',1));
  return jsonb_build_object('organization_id',oid,'user_id',p_initial_admin,'version',1);
end;
$$;

create function mugo_organization_private.change_member(p_org uuid,p_actor_id uuid,p_target_id uuid,p_expected_version bigint,p_role text,p_status text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
  old_row public.organization_memberships%rowtype;
  new_row public.organization_memberships%rowtype;
  global_actor boolean;
begin
  if p_org is null or p_actor_id is null or p_target_id is null or p_actor_id=p_target_id
    or p_expected_version is null or p_expected_version<0
    or p_role is null or p_role not in ('organization_admin','organization_manager','organization_member')
    or p_status is null or p_status not in ('active','inactive')
  then raise exception 'organization_invalid' using errcode='22023'; end if;
  lock table public.platform_admins,public.client_memberships in share mode nowait;
  perform 1 from public.organizations where id=p_org and status='active' for update nowait;
  if not found then raise exception 'organization_denied' using errcode='42501'; end if;
  global_actor:=mugo_organization_private.is_global(p_actor_id);
  if not global_actor and (mugo_organization_private.is_internal(p_actor_id) or not exists(
    select 1 from public.organization_memberships where organization_id=p_org and user_id=p_actor_id
      and status='active' and role='organization_admin'))
  then raise exception 'organization_denied' using errcode='42501'; end if;
  select * into old_row from public.organization_memberships where organization_id=p_org and user_id=p_target_id;
  -- Only the platform may enroll or re-enroll an identity. Local administrators
  -- cannot discover users outside the roster, or resurrect a revoked identity.
  if not global_actor and (old_row.user_id is null or old_row.status<>'active')
  then raise exception 'organization_denied' using errcode='42501'; end if;
  if coalesce(old_row.version,0)<>p_expected_version
  then raise exception 'organization_conflict' using errcode='40001'; end if;
  if (old_row.user_id is null and p_status<>'active') or
     (p_status='active' and mugo_organization_private.is_internal(p_target_id))
  then raise exception 'organization_denied' using errcode='42501'; end if;
  if old_row.status='active' and old_row.role='organization_admin' and (p_status<>'active' or p_role<>'organization_admin')
     and not exists(select 1 from public.organization_memberships where organization_id=p_org and user_id<>p_target_id
          and status='active' and role='organization_admin' and not mugo_organization_private.is_internal(user_id))
  then raise exception 'organization_last_admin' using errcode='42501'; end if;
  if old_row.user_id is null then
    insert into public.organization_memberships(organization_id,user_id,role,status)
      values(p_org,p_target_id,p_role,p_status) returning * into new_row;
  else
    update public.organization_memberships set role=p_role,status=p_status,version=version+1
      where organization_id=p_org and user_id=p_target_id returning * into new_row;
  end if;
  insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,before_state,after_state)
    values(p_org,p_actor_id,'member_changed',p_target_id::text,
      case when old_row.user_id is null then null else to_jsonb(old_row) end,to_jsonb(new_row));
  return to_jsonb(new_row);
end;
$$;

create function mugo_organization_private.change_client(p_org uuid,p_actor_id uuid,p_client_id text,p_expected_version bigint,p_status text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
  old_row public.organization_clients%rowtype;
  new_row public.organization_clients%rowtype;
begin
  if p_org is null or p_actor_id is null or p_client_id is null or btrim(p_client_id)=''
    or p_expected_version is null or p_expected_version<0 or p_status is null or p_status not in ('active','inactive')
  then raise exception 'organization_invalid' using errcode='22023'; end if;
  lock table public.platform_admins in share mode nowait;
  if not mugo_organization_private.is_global(p_actor_id)
  then raise exception 'organization_denied' using errcode='42501'; end if;
  perform 1 from public.organizations where id=p_org and status='active' for update nowait;
  if not found then raise exception 'organization_denied' using errcode='42501'; end if;
  select * into old_row from public.organization_clients where organization_id=p_org and client_id=p_client_id;
  if coalesce(old_row.version,0)<>p_expected_version
  then raise exception 'organization_conflict' using errcode='40001'; end if;
  if old_row.client_id is null and p_status<>'active'
  then raise exception 'organization_denied' using errcode='42501'; end if;
  -- The partial unique index arbitrates competing organizations atomically.
  if old_row.client_id is null then
    insert into public.organization_clients(organization_id,client_id,status)
      values(p_org,p_client_id,p_status) returning * into new_row;
  else
    update public.organization_clients set status=p_status,version=version+1
      where organization_id=p_org and client_id=p_client_id returning * into new_row;
  end if;
  insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,before_state,after_state)
    values(p_org,p_actor_id,'client_changed',p_client_id,
      case when old_row.client_id is null then null else to_jsonb(old_row) end,to_jsonb(new_row));
  return to_jsonb(new_row);
end;
$$;

-- Private helpers are not executable by service_role; only the three bounded
-- capabilities are. No authenticated user can call either layer.
revoke all on function mugo_organization_private.is_global(uuid),mugo_organization_private.is_internal(uuid),
 mugo_organization_private.create_organization(uuid,text,uuid),
 mugo_organization_private.change_member(uuid,uuid,uuid,bigint,text,text),
 mugo_organization_private.change_client(uuid,uuid,text,bigint,text)
 from public,anon,authenticated,service_role;
grant execute on function mugo_organization_private.create_organization(uuid,text,uuid),
 mugo_organization_private.change_member(uuid,uuid,uuid,bigint,text,text),
 mugo_organization_private.change_client(uuid,uuid,text,bigint,text) to service_role;

create function public.create_organization(p_actor_id uuid,p_name text,p_initial_admin uuid)
returns jsonb language sql security invoker set search_path='' as $$
 select mugo_organization_private.create_organization(p_actor_id,p_name,p_initial_admin)
$$;
create function public.change_organization_member(p_org uuid,p_actor_id uuid,p_target_id uuid,p_expected_version bigint,p_role text,p_status text)
returns jsonb language sql security invoker set search_path='' as $$
 select mugo_organization_private.change_member(p_org,p_actor_id,p_target_id,p_expected_version,p_role,p_status)
$$;
create function public.change_organization_client(p_org uuid,p_actor_id uuid,p_client_id text,p_expected_version bigint,p_status text)
returns jsonb language sql security invoker set search_path='' as $$
 select mugo_organization_private.change_client(p_org,p_actor_id,p_client_id,p_expected_version,p_status)
$$;
revoke all on function public.create_organization(uuid,text,uuid),
 public.change_organization_member(uuid,uuid,uuid,bigint,text,text),
 public.change_organization_client(uuid,uuid,text,bigint,text) from public,anon,authenticated,service_role;
grant execute on function public.create_organization(uuid,text,uuid),
 public.change_organization_member(uuid,uuid,uuid,bigint,text,text),
 public.change_organization_client(uuid,uuid,text,bigint,text) to service_role;
-- Administrative read model. No directory outside this organization.
create function public.read_organization_roster(p_org uuid,p_actor_id uuid)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare payload jsonb;
begin
 select jsonb_build_object('organization_id',o.id,'name',o.name,
   'members',coalesce((select jsonb_agg(jsonb_build_object(
     'user_id',m.user_id,'role',m.role,'status',m.status,'version',m.version) order by m.user_id)
     from public.organization_memberships m where m.organization_id=o.id),'[]'::jsonb),
   'clients',coalesce((select jsonb_agg(jsonb_build_object(
     'client_id',c.id,'name',c.name,'status',oc.status,'version',oc.version) order by c.name,c.id)
     from public.organization_clients oc join public.clients c on c.id=oc.client_id
     where oc.organization_id=o.id and (oc.status='active'
       or exists(select 1 from public.platform_admins a where a.user_id=p_actor_id and a.role='platform_admin'))),'[]'::jsonb))
 into payload from public.organizations o
 where o.id=p_org and o.status='active' and (
   exists(select 1 from public.platform_admins a where a.user_id=p_actor_id and a.role='platform_admin')
   or (exists(select 1 from public.organization_memberships a where a.organization_id=o.id and a.user_id=p_actor_id and a.role='organization_admin' and a.status='active')
      and not exists(select 1 from public.client_memberships a where a.user_id=p_actor_id and a.role in ('agency_admin','platform_admin','account_manager'))));
 if payload is null then raise exception 'organization_denied' using errcode='42501'; end if;
 return payload;
end;
$$;
revoke all on function public.read_organization_roster(uuid,uuid) from public,anon,authenticated,service_role;
grant execute on function public.read_organization_roster(uuid,uuid) to service_role;

notify pgrst, 'reload schema';
commit;
