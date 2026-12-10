-- Dormant administrative grouping; no operational authorization inheritance.
begin;
-- The SECURITY DEFINER functions below read auth.users (identity quarantine,
-- invitation e-mail, reserved login). Current Auth versions enable RLS on that
-- table; an owner that cannot bypass it would read no rows, and a pending
-- identity check could silently pass. Refuse to install in that case.
do $$
begin
 if (select relrowsecurity from pg_class where oid='auth.users'::regclass)
    and not (select rolsuper or rolbypassrls from pg_roles where rolname=current_user)
 then raise exception 'organization_migration_requires_auth_users_visibility: role % cannot bypass RLS on auth.users', current_user
   using errcode='42501';
 end if;
end $$;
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
  event_type text not null check (event_type in ('created','member_changed','client_changed','invitation_created','invitation_revoked','invitation_accepted','provision_reserved','provision_linked','provision_cancelled','first_access_completed','operational_granted','operational_revoked','operational_changed','departments_changed')),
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
    or mugo_organization_private.is_pending_identity(p_initial_admin)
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
     (p_status='active' and (mugo_organization_private.is_internal(p_target_id)
       or mugo_organization_private.is_pending_identity(p_target_id)))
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
-- Consent-based organizational enrollment. No Auth account lookup, creation,
-- password reset, metadata changes, or operational tenant membership writes.
create table public.organization_invitations (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete restrict,
  email text not null check (email=lower(btrim(email)) and char_length(email) between 3 and 254),
  token_hash text not null unique check (token_hash ~ '^[0-9a-f]{64}$'),
  invited_by uuid not null,
  inviter_version bigint,
  status text not null default 'pending' check (status in ('pending','accepted','revoked')),
  expires_at timestamptz not null,
  created_at timestamptz not null default now(),
  accepted_by uuid,
  check ((status='accepted')=(accepted_by is not null))
);
create unique index organization_invites_one_pending_email
  on public.organization_invitations(organization_id,email) where status='pending';
alter table public.organization_invitations enable row level security;
revoke all on public.organization_invitations from public, anon, authenticated, service_role;
grant select(id,organization_id,email,status,expires_at,created_at) on public.organization_invitations to service_role;

create function mugo_organization_private.invite_member(p_org uuid,p_actor_id uuid,p_email text,p_token_hash text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
  invite public.organization_invitations%rowtype;
  marker bigint;
  email_value text:=lower(btrim(p_email));
begin
 if p_org is null or p_actor_id is null or email_value is null or char_length(email_value)>254
   or email_value !~ '^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$'
   or email_value ~ '^mgi-[a-z0-9._-]{3,14}-[0-9a-f]{12}@acesso[.]mugo[.]ag$'
   or p_token_hash is null or p_token_hash !~ '^[0-9a-f]{64}$'
 then raise exception 'organization_invalid' using errcode='22023'; end if;
 lock table public.platform_admins,public.client_memberships in share mode nowait;
 perform 1 from public.organizations where id=p_org and status='active' for update nowait;
 if not found then raise exception 'organization_denied' using errcode='42501'; end if;
 if not mugo_organization_private.is_global(p_actor_id) then
   if mugo_organization_private.is_internal(p_actor_id) then raise exception 'organization_denied' using errcode='42501'; end if;
   select version into marker from public.organization_memberships where organization_id=p_org and user_id=p_actor_id
     and status='active' and role='organization_admin';
   if not found then raise exception 'organization_denied' using errcode='42501'; end if;
 end if;
 -- Never query Auth by email or reveal whether the account already exists.
 -- Pending invitations must be explicitly revoked before a replacement.
 insert into public.organization_invitations(organization_id,email,token_hash,invited_by,inviter_version,expires_at)
   values(p_org,email_value,p_token_hash,p_actor_id,marker,clock_timestamp()+interval '72 hours') returning * into invite;
 insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,after_state)
   values(p_org,p_actor_id,'invitation_created',invite.id::text,jsonb_build_object('status','pending','expires_at',invite.expires_at));
 return jsonb_build_object('invitation_id',invite.id,'status','pending','expires_at',invite.expires_at);
end;
$$;

create function mugo_organization_private.revoke_invitation(p_org uuid,p_actor_id uuid,p_invitation_id uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
 lock table public.platform_admins,public.client_memberships in share mode nowait;
 perform 1 from public.organizations where id=p_org and status='active' for update nowait;
 if not found then raise exception 'organization_denied' using errcode='42501'; end if;
 if not mugo_organization_private.is_global(p_actor_id) and
    (mugo_organization_private.is_internal(p_actor_id) or not exists(
      select 1 from public.organization_memberships where organization_id=p_org and user_id=p_actor_id
        and role='organization_admin' and status='active'))
 then raise exception 'organization_denied' using errcode='42501'; end if;
 -- The ID alone conveys no authority.
 update public.organization_invitations set status='revoked'
   where id=p_invitation_id and organization_id=p_org and status='pending';
 if not found then raise exception 'organization_denied' using errcode='42501'; end if;
 insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,before_state,after_state)
   values(p_org,p_actor_id,'invitation_revoked',p_invitation_id::text,'{"status":"pending"}','{"status":"revoked"}');
 return jsonb_build_object('invitation_id',p_invitation_id,'status','revoked');
end;
$$;

create function mugo_organization_private.accept_invitation(p_org uuid,p_actor_id uuid,p_invitation_id uuid,p_token_hash text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
 invite public.organization_invitations%rowtype;
 verified_email text;
begin
 lock table public.platform_admins,public.client_memberships in share mode nowait;
 perform 1 from public.organizations where id=p_org and status='active' for update nowait;
 if not found then raise exception 'organization_denied' using errcode='42501'; end if;
 select * into invite from public.organization_invitations where id=p_invitation_id and organization_id=p_org
   and status='pending' and expires_at>clock_timestamp() and token_hash=p_token_hash;
 if not found or mugo_organization_private.is_internal(p_actor_id)
 then raise exception 'organization_denied' using errcode='42501'; end if;
 -- A changed or revoked inviter cannot confer authority via an old link.
 if invite.inviter_version is null then
   if not mugo_organization_private.is_global(invite.invited_by) then raise exception 'organization_denied' using errcode='42501'; end if;
 elsif mugo_organization_private.is_internal(invite.invited_by) or not exists(
   select 1 from public.organization_memberships where organization_id=p_org and user_id=invite.invited_by
     and status='active' and role='organization_admin' and version=invite.inviter_version)
 then raise exception 'organization_denied' using errcode='42501'; end if;
 -- Verify the current confirmed email of the authenticated account, not JWT
 -- metadata, an email supplied by the browser, or an Auth directory search.
 select lower(btrim(email)) into verified_email from auth.users
   where id=p_actor_id and email_confirmed_at is not null
     and (banned_until is null or banned_until<=clock_timestamp()) for share nowait;
 if verified_email is distinct from invite.email then raise exception 'organization_denied' using errcode='42501'; end if;
 if exists(select 1 from public.organization_memberships where organization_id=p_org and user_id=p_actor_id)
   or exists(select 1 from public.organization_provisioning where target_user_id=p_actor_id
       or login||'@acesso.mugo.ag'=verified_email)
 then raise exception 'organization_denied' using errcode='42501'; end if;
 -- Invites confer only the lowest organizational role, never a tenant role.
 insert into public.organization_memberships(organization_id,user_id,role,status)
   values(p_org,p_actor_id,'organization_member','active');
 update public.organization_invitations set status='accepted',accepted_by=p_actor_id where id=p_invitation_id;
 insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,before_state,after_state)
   values(p_org,p_actor_id,'invitation_accepted',p_invitation_id::text,'{"status":"pending"}',
     jsonb_build_object('status','accepted','user_id',p_actor_id,'role','organization_member'));
 return jsonb_build_object('organization_id',p_org,'user_id',p_actor_id,'role','organization_member','status','active','version',1);
end;
$$;

revoke all on function mugo_organization_private.invite_member(uuid,uuid,text,text),
 mugo_organization_private.revoke_invitation(uuid,uuid,uuid),
 mugo_organization_private.accept_invitation(uuid,uuid,uuid,text) from public,anon,authenticated,service_role;
grant execute on function mugo_organization_private.invite_member(uuid,uuid,text,text),
 mugo_organization_private.revoke_invitation(uuid,uuid,uuid),
 mugo_organization_private.accept_invitation(uuid,uuid,uuid,text) to service_role;

create function public.create_organization_invitation(p_org uuid,p_actor_id uuid,p_email text,p_token_hash text)
returns jsonb language sql security invoker set search_path='' as $$
 select mugo_organization_private.invite_member(p_org,p_actor_id,p_email,p_token_hash)
$$;
create function public.revoke_organization_invitation(p_org uuid,p_actor_id uuid,p_invitation_id uuid)
returns jsonb language sql security invoker set search_path='' as $$
 select mugo_organization_private.revoke_invitation(p_org,p_actor_id,p_invitation_id)
$$;
create function public.accept_organization_invitation(p_org uuid,p_actor_id uuid,p_invitation_id uuid,p_token_hash text)
returns jsonb language sql security invoker set search_path='' as $$
 select mugo_organization_private.accept_invitation(p_org,p_actor_id,p_invitation_id,p_token_hash)
$$;
revoke all on function public.create_organization_invitation(uuid,uuid,text,text),
 public.revoke_organization_invitation(uuid,uuid,uuid),
 public.accept_organization_invitation(uuid,uuid,uuid,text) from public,anon,authenticated,service_role;
grant execute on function public.create_organization_invitation(uuid,uuid,text,text),
 public.revoke_organization_invitation(uuid,uuid,uuid),
 public.accept_organization_invitation(uuid,uuid,uuid,text) to service_role;

-- Direct provisioning, using the existing internal-login namespace.
-- A reservation precedes Auth creation. An uncertain creation is resumed only
-- for the exact reserved, never-used login (Auth enforces e-mail uniqueness).
-- The resulting membership stays inactive until the server-verified first
-- access (password change + session revocation) or an explicit platform
-- test-account waiver. Planned company access is applied only at completion.
create table public.organization_provisioning (
  request_id uuid primary key,
  organization_id uuid not null references public.organizations(id) on delete restrict,
  actor_user_id uuid not null,
  actor_version bigint,
  login text not null unique check (login ~ '^mgi-[a-z0-9._-]{3,14}-[0-9a-f]{12}$'),
  target_user_id uuid unique references auth.users(id) on delete restrict,
  status text not null default 'reserved' check (status in ('reserved','pending_first_access','completed','cancelled')),
  first_access text not null default 'required' check (first_access in ('required','waived_for_test')),
  -- Intended grants only; never effective rights. Re-validated at completion.
  planned_access jsonb not null default '[]'::jsonb check (jsonb_typeof(planned_access)='array' and jsonb_array_length(planned_access)<=50),
  created_at timestamptz not null default now(),
  completed_at timestamptz,
  check (status in ('reserved','cancelled') or target_user_id is not null),
  check (status<>'reserved' or target_user_id is null),
  check ((status='completed')=(completed_at is not null))
);
alter table public.organization_provisioning enable row level security;
revoke all on public.organization_provisioning from public, anon, authenticated, service_role;
grant select on public.organization_provisioning to service_role;

-- Pending identities must not acquire operational or global authority through
-- an older Cadastro writer while Auth provisioning is still incomplete.
-- Reserved, pending and cancelled identities stay quarantined; only a
-- server-completed first access releases the identity.
create function mugo_organization_private.is_pending_identity(p_user_id uuid)
returns boolean language sql stable security invoker set search_path='' as $$
 select exists(select 1 from public.organization_provisioning p where p.target_user_id=p_user_id and p.status<>'completed')
   or exists(select 1 from auth.users u join public.organization_provisioning p
        on p.login=split_part(lower(u.email),'@',1)
      where u.id=p_user_id and lower(u.email)=p.login||'@acesso.mugo.ag' and p.status<>'completed')
$$;
revoke all on function mugo_organization_private.is_pending_identity(uuid) from public, anon, authenticated, service_role;

create function mugo_organization_private.guard_pending_identity_write()
returns trigger language plpgsql security definer set search_path='' as $$
begin
 if mugo_organization_private.is_pending_identity(new.user_id) then
   raise exception 'organization_first_access_pending' using errcode='42501';
 end if;
 return new;
end;
$$;
revoke all on function mugo_organization_private.guard_pending_identity_write() from public, anon, authenticated, service_role;
create trigger organization_pending_membership_guard before insert or update on public.client_memberships
 for each row execute function mugo_organization_private.guard_pending_identity_write();
create trigger organization_pending_permission_guard before insert or update on public.client_member_permissions
 for each row execute function mugo_organization_private.guard_pending_identity_write();
create trigger organization_pending_platform_guard before insert or update on public.platform_admins
 for each row execute function mugo_organization_private.guard_pending_identity_write();

-- Preserve the immutable reserved login even between a successful Auth create
-- and the later linking RPC. No password hash or credential is read or stored.
create function mugo_organization_private.guard_pending_email()
returns trigger language plpgsql security definer set search_path='' as $$
begin
 if old.email is distinct from new.email and mugo_organization_private.is_pending_identity(old.id)
 then raise exception 'organization_first_access_pending' using errcode='42501'; end if;
 return new;
end;
$$;
revoke all on function mugo_organization_private.guard_pending_email() from public, anon, authenticated, service_role;
create trigger organization_pending_email_guard before update of email on auth.users
 for each row execute function mugo_organization_private.guard_pending_email();

-- Validates intended company access at reservation. Grants are not written
-- here; completion re-validates everything through the canonical writer.
create function mugo_organization_private.normalize_planned_access(p_org uuid,p_planned jsonb)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare item jsonb; result jsonb:='[]'::jsonb; cid text; codes text[]; deps text[]; seen text[]:=array[]::text[];
 contract public.tenant_commercial_modules%rowtype;
begin
 if p_planned is null then return result; end if;
 if jsonb_typeof(p_planned)<>'array' or jsonb_array_length(p_planned)>50
 then raise exception 'organization_invalid' using errcode='22023'; end if;
 for item in select value from jsonb_array_elements(p_planned) loop
  if jsonb_typeof(item)<>'object' or jsonb_typeof(item->'client_id') is distinct from 'string'
    or jsonb_typeof(item->'codes') is distinct from 'array'
    or (item ? 'departments' and jsonb_typeof(item->'departments')<>'array')
    or exists(select 1 from jsonb_object_keys(item) k where k not in ('client_id','codes','departments'))
    or exists(select 1 from jsonb_array_elements(item->'codes') v where jsonb_typeof(v)<>'string')
    or exists(select 1 from jsonb_array_elements(coalesce(item->'departments','[]'::jsonb)) v where jsonb_typeof(v)<>'string')
  then raise exception 'organization_invalid' using errcode='22023'; end if;
  cid:=item->>'client_id';
  if cid=any(seen) then raise exception 'organization_invalid' using errcode='22023'; end if;
  seen:=seen||cid;
  select coalesce(array_agg(v order by v),array[]::text[]) into codes from jsonb_array_elements_text(item->'codes') v;
  select coalesce(array_agg(v order by v),array[]::text[]) into deps from jsonb_array_elements_text(coalesce(item->'departments','[]'::jsonb)) v;
  if cardinality(deps)>11 or cardinality(deps)<>(select count(distinct d) from unnest(deps)d)
    or exists(select 1 from unnest(deps)d where d not in ('Atendimento','CRM','Criação','Dados','Design','Desenvolvimento','Estratégia','Mídia','Operações','Redação','Social Media'))
  then raise exception 'organization_invalid' using errcode='22023'; end if;
  perform 1 from public.organization_clients oc join public.clients c on c.id=oc.client_id
    where oc.organization_id=p_org and oc.client_id=cid and oc.status='active' and c.status='active';
  if not found then raise exception 'organization_denied' using errcode='42501'; end if;
  select * into contract from public.tenant_commercial_modules where client_id=cid;
  if contract.operation_mode is distinct from 'independent' or contract.membership_guard_enabled is not true
  then raise exception 'organization_denied' using errcode='42501'; end if;
  perform mugo_organization_private.validate_operational_codes(codes,contract.module_keys);
  result:=result||jsonb_build_array(jsonb_build_object('client_id',cid,'codes',to_jsonb(codes),'departments',to_jsonb(deps)));
 end loop;
 return result;
end;
$$;
revoke all on function mugo_organization_private.normalize_planned_access(uuid,jsonb) from public, anon, authenticated, service_role;

create function mugo_organization_private.provision_member(p_org uuid,p_actor_id uuid,p_request_id uuid,p_login text,p_target_id uuid,
  p_planned jsonb default null,p_waive_first_access boolean default false)
returns jsonb language plpgsql security definer set search_path='' as $$
declare attempt public.organization_provisioning%rowtype; marker bigint; actual_email text; planned jsonb;
begin
 if p_org is null or p_actor_id is null or p_request_id is null or p_login is null or p_waive_first_access is null
   or p_login !~ '^mgi-[a-z0-9._-]{3,14}-[0-9a-f]{12}$'
 then raise exception 'organization_invalid' using errcode='22023'; end if;
 lock table public.platform_admins,public.client_memberships,public.client_member_permissions in share mode nowait;
 perform 1 from public.organizations where id=p_org and status='active' for update nowait;
 if not found then raise exception 'organization_denied' using errcode='42501'; end if;
 if not mugo_organization_private.is_global(p_actor_id) then
   if mugo_organization_private.is_internal(p_actor_id) or p_waive_first_access then raise exception 'organization_denied' using errcode='42501'; end if;
   select version into marker from public.organization_memberships where organization_id=p_org and user_id=p_actor_id
      and status='active' and role='organization_admin';
   if not found then raise exception 'organization_denied' using errcode='42501'; end if;
 end if;
 select * into attempt from public.organization_provisioning where request_id=p_request_id for update;
 if p_target_id is null then
   if found then
     if attempt.organization_id<>p_org or attempt.actor_user_id<>p_actor_id
       then raise exception 'organization_denied' using errcode='42501'; end if;
     return jsonb_build_object('request_id',p_request_id,'login',attempt.login,'status',attempt.status,
       'user_id',attempt.target_user_id,'first_access',attempt.first_access,'new_reservation',false);
   end if;
   if exists(select 1 from auth.users where lower(email)=p_login||'@acesso.mugo.ag')
      or exists(select 1 from public.user_invitations where lower(email)=p_login||'@acesso.mugo.ag'
        and accepted_at is null and revoked_at is null and expires_at>clock_timestamp())
   then raise exception 'organization_conflict' using errcode='40001'; end if;
   planned:=mugo_organization_private.normalize_planned_access(p_org,p_planned);
   insert into public.organization_provisioning(request_id,organization_id,actor_user_id,actor_version,login,first_access,planned_access)
      values(p_request_id,p_org,p_actor_id,marker,p_login,case when p_waive_first_access then 'waived_for_test' else 'required' end,planned);
   insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,after_state)
     values(p_org,p_actor_id,'provision_reserved',p_request_id::text,jsonb_build_object('status','reserved','login',p_login,
       'first_access',case when p_waive_first_access then 'waived_for_test' else 'required' end,'planned_access',planned));
   return jsonb_build_object('request_id',p_request_id,'login',p_login,'status','reserved','user_id',null,
     'first_access',case when p_waive_first_access then 'waived_for_test' else 'required' end,'new_reservation',true);
 end if;
 if not found or attempt.organization_id<>p_org or attempt.actor_user_id<>p_actor_id
    or attempt.actor_version is distinct from marker or attempt.login<>p_login or attempt.status<>'reserved'
    or p_target_id=p_actor_id or mugo_organization_private.is_internal(p_target_id)
    or exists(select 1 from public.organization_memberships where user_id=p_target_id)
    or exists(select 1 from public.client_memberships where user_id=p_target_id)
    or exists(select 1 from public.client_member_permissions where user_id=p_target_id)
 then raise exception 'organization_denied' using errcode='42501'; end if;
 select lower(email) into actual_email from auth.users where id=p_target_id and email_confirmed_at is not null
   and last_sign_in_at is null and (banned_until is null or banned_until<=clock_timestamp())
   and created_at>=attempt.created_at for share nowait;
 if actual_email is distinct from p_login||'@acesso.mugo.ag'
 then raise exception 'organization_denied' using errcode='42501'; end if;
 insert into public.organization_memberships(organization_id,user_id,role,status)
   values(p_org,p_target_id,'organization_member','inactive');
 update public.organization_provisioning set status='pending_first_access',target_user_id=p_target_id where request_id=p_request_id;
 insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,after_state)
   values(p_org,p_actor_id,'provision_linked',p_target_id::text,jsonb_build_object('status','pending_first_access','request_id',p_request_id));
 return jsonb_build_object('request_id',p_request_id,'login',p_login,'user_id',p_target_id,'status','pending_first_access',
   'first_access',attempt.first_access,'new_reservation',false);
end;
$$;
revoke all on function mugo_organization_private.provision_member(uuid,uuid,uuid,text,uuid,jsonb,boolean) from public, anon, authenticated, service_role;
grant execute on function mugo_organization_private.provision_member(uuid,uuid,uuid,text,uuid,jsonb,boolean) to service_role;
create function public.provision_organization_member(p_org uuid,p_actor_id uuid,p_request_id uuid,p_login text,p_target_id uuid,
  p_planned jsonb default null,p_waive_first_access boolean default false)
returns jsonb language sql security invoker set search_path='' as $$
 select mugo_organization_private.provision_member(p_org,p_actor_id,p_request_id,p_login,p_target_id,p_planned,p_waive_first_access)
$$;
revoke all on function public.provision_organization_member(uuid,uuid,uuid,text,uuid,jsonb,boolean) from public, anon, authenticated, service_role;
grant execute on function public.provision_organization_member(uuid,uuid,uuid,text,uuid,jsonb,boolean) to service_role;

-- Administrative read model. No directory outside this organization.
create function mugo_organization_private.read_roster(p_org uuid,p_actor_id uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare payload jsonb;
begin
 select jsonb_build_object('organization_id',o.id,'name',o.name,
   'invitations',coalesce((select jsonb_agg(jsonb_build_object('invitation_id',i.id,'email',i.email,
     'status',i.status,'expires_at',i.expires_at) order by i.created_at desc)
     from public.organization_invitations i where i.organization_id=o.id and i.status='pending'),'[]'::jsonb),
   'provisioning',coalesce((select jsonb_agg(jsonb_build_object('request_id',p.request_id,'login',p.login,
     'status',p.status,'user_id',p.target_user_id,'first_access',p.first_access) order by p.created_at desc)
     from public.organization_provisioning p where p.organization_id=o.id),'[]'::jsonb),
   'members',coalesce((select jsonb_agg(jsonb_build_object(
     'user_id',m.user_id,'role',m.role,'status',m.status,'version',m.version,
       'name',case when jsonb_typeof(u.raw_user_meta_data->'full_name')='string' then nullif(left(btrim(u.raw_user_meta_data->>'full_name'),120),'')
                   when jsonb_typeof(u.raw_user_meta_data->'name')='string' then nullif(left(btrim(u.raw_user_meta_data->>'name'),120),'') else null end) order by m.user_id)
     from public.organization_memberships m join auth.users u on u.id=m.user_id where m.organization_id=o.id),'[]'::jsonb),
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
revoke all on function mugo_organization_private.read_roster(uuid,uuid) from public, anon, authenticated, service_role;
grant execute on function mugo_organization_private.read_roster(uuid,uuid) to service_role;
create function public.read_organization_roster(p_org uuid,p_actor_id uuid)
returns jsonb language sql stable security invoker set search_path='' as $$
 select mugo_organization_private.read_roster(p_org,p_actor_id)
$$;
revoke all on function public.read_organization_roster(uuid,uuid) from public,anon,authenticated,service_role;
grant execute on function public.read_organization_roster(uuid,uuid) to service_role;

-- Provenance only. Effective rights remain in the canonical membership and
-- permission tables. A direct membership is never converted into an owned one.
create table public.organization_operational_links (
 organization_id uuid not null,
 client_id text not null,
 user_id uuid not null,
 membership_id uuid not null unique references public.client_memberships(id) deferrable initially deferred,
 created_at timestamptz not null default now(),
 primary key(client_id,user_id),
 foreign key(organization_id,user_id) references public.organization_memberships(organization_id,user_id) on delete restrict,
 foreign key(organization_id,client_id) references public.organization_clients(organization_id,client_id) on delete restrict
);
alter table public.organization_operational_links enable row level security;
revoke all on public.organization_operational_links from public, anon, authenticated, service_role;
grant select on public.organization_operational_links to service_role;
-- Durable marker on the canonical row, read in the existing membership query.
-- Null for every direct/legacy membership. No preexisting data is rewritten.
alter table public.client_memberships add column organization_origin uuid references public.organizations(id) on delete restrict;
create function mugo_organization_private.check_membership_origin()
returns trigger language plpgsql security definer set search_path='' as $$
declare expected uuid;
begin
 select organization_id into expected from public.organization_operational_links
   where membership_id=new.id and client_id=new.client_id and user_id=new.user_id;
 if new.organization_origin is distinct from expected
 then raise exception 'organization_origin_mismatch' using errcode='42501'; end if;
 return new;
end;
$$;
revoke all on function mugo_organization_private.check_membership_origin() from public, anon, authenticated, service_role;
create trigger organization_membership_origin_guard before insert or update on public.client_memberships
 for each row execute function mugo_organization_private.check_membership_origin();

create table mugo_organization_private.operational_writer_scope (
 backend_pid integer not null, transaction_id xid8 not null,
 client_id text not null, user_id uuid not null,
 previous_codes jsonb not null default '[]'::jsonb,
 primary key(backend_pid,transaction_id,client_id,user_id)
);
alter table mugo_organization_private.operational_writer_scope enable row level security;
revoke all on mugo_organization_private.operational_writer_scope from public, anon, authenticated, service_role;

-- Preserve the independent fence. Its existing reviewed writers must not
-- overwrite an organization-owned grant, even with their own valid marker.
create function mugo_organization_private.guard_owned_operational_write()
returns trigger language plpgsql security definer set search_path='' as $$
declare old_owned boolean:=false; new_owned boolean:=false; cid text; uid uuid;
begin
 if tg_op<>'INSERT' then
  old_owned:=exists(select 1 from public.organization_operational_links where client_id=old.client_id and user_id=old.user_id);
  cid:=old.client_id; uid:=old.user_id;
 end if;
 if tg_op<>'DELETE' then
  new_owned:=exists(select 1 from public.organization_operational_links where client_id=new.client_id and user_id=new.user_id);
  cid:=new.client_id; uid:=new.user_id;
 end if;
 if old_owned or new_owned then
  if tg_op='UPDATE' and (old.client_id is distinct from new.client_id or old.user_id is distinct from new.user_id)
  then raise exception 'organization_owned_access' using errcode='42501'; end if;
  if not exists(select 1 from mugo_organization_private.operational_writer_scope
    where backend_pid=pg_backend_pid() and transaction_id=pg_current_xact_id_if_assigned()
      and client_id=cid and user_id=uid)
  then raise exception 'organization_owned_access' using errcode='42501'; end if;
 end if;
 if tg_op='DELETE' then return old; end if;
 return new;
end;
$$;
revoke all on function mugo_organization_private.guard_owned_operational_write() from public, anon, authenticated, service_role;
create trigger organization_owned_membership_guard before insert or update or delete on public.client_memberships
 for each row execute function mugo_organization_private.guard_owned_operational_write();
create trigger organization_owned_permission_guard before insert or update or delete on public.client_member_permissions
 for each row execute function mugo_organization_private.guard_owned_operational_write();
create trigger organization_owned_department_guard before insert or update or delete on public.tenant_member_departments
 for each row execute function mugo_organization_private.guard_owned_operational_write();

-- The contract fence cannot be switched off while a managed grant exists.
create function mugo_organization_private.guard_owned_contract()
returns trigger language plpgsql security definer set search_path='' as $$
begin
 if exists(select 1 from public.organization_operational_links where client_id=old.client_id) then
  if tg_op='DELETE' then raise exception 'organization_owned_access' using errcode='42501'; end if;
  if new.operation_mode is distinct from 'independent' or new.membership_guard_enabled is not true
  then raise exception 'organization_owned_access' using errcode='42501'; end if;
 end if;
 if tg_op='DELETE' then return old; end if;
 return new;
end;
$$;
revoke all on function mugo_organization_private.guard_owned_contract() from public, anon, authenticated, service_role;
create trigger organization_owned_contract_guard before update or delete on public.tenant_commercial_modules
 for each row execute function mugo_organization_private.guard_owned_contract();

-- Deferred check permits an atomic lifecycle command to revoke its grants in
-- the same transaction, but prevents orphaned operational authority at commit.
create function mugo_organization_private.check_owned_lifecycle()
returns trigger language plpgsql security definer set search_path='' as $$
declare oid uuid;
begin
 if tg_table_name='organizations' then oid:=new.id; else oid:=new.organization_id; end if;
 if exists(select 1 from public.organization_operational_links l
   join public.organizations o on o.id=l.organization_id
   join public.organization_clients c on c.organization_id=l.organization_id and c.client_id=l.client_id
   join public.organization_memberships m on m.organization_id=l.organization_id and m.user_id=l.user_id
   where l.organization_id=oid and (o.status<>'active' or c.status<>'active' or m.status<>'active'))
 then raise exception 'organization_owned_access' using errcode='42501'; end if;
 return null;
end;
$$;
revoke all on function mugo_organization_private.check_owned_lifecycle() from public, anon, authenticated, service_role;
create constraint trigger organization_owned_org_lifecycle after update on public.organizations
 deferrable initially deferred for each row execute function mugo_organization_private.check_owned_lifecycle();
create constraint trigger organization_owned_client_lifecycle after update on public.organization_clients
 deferrable initially deferred for each row execute function mugo_organization_private.check_owned_lifecycle();
create constraint trigger organization_owned_member_lifecycle after update on public.organization_memberships
 deferrable initially deferred for each row execute function mugo_organization_private.check_owned_lifecycle();

-- A deliberately narrow reviewed grant set. No local admin, opt-in paid
-- generation, mixed-source or integration rights in this initial writer.
create function mugo_organization_private.validate_operational_codes(p_codes text[],p_modules jsonb)
returns void language plpgsql immutable security invoker set search_path='' as $$
declare code text; required text[];
begin
 if p_codes is null or cardinality(p_codes)<1 or cardinality(p_codes)>40 or
    cardinality(p_codes)<>(select count(distinct c) from unnest(p_codes)c) or jsonb_typeof(p_modules) is distinct from 'array'
 then raise exception 'organization_invalid' using errcode='22023'; end if;
 foreach code in array p_codes loop
  required:=case code
   when 'tasks.view' then array[]::text[] when 'tasks.edit' then array[]::text[] when 'tasks.all' then array[]::text[]
   when 'tasks.approve' then array['social_media']
   when 'calendar.view' then array['social_media'] when 'calendar.edit' then array['social_media']
   when 'final_approval.view' then array['social_media'] when 'final_approval.edit' then array['social_media']
   when 'social_media.view' then array['social_media'] when 'social_media.edit' then array['social_media']
   when 'meta.view' then array['meta'] when 'google.view' then array['google'] when 'ecommerce.view' then array['ecommerce']
   when 'customers.view' then array['crm','email_marketing'] when 'origins.view' then array['crm','whatsapp']
   when 'media.view' then array['media'] when 'media.edit' then array['media']
   when 'social_report.view' then array['reports'] when 'social_report.edit' then array['reports']
   when 'clipping.view' then array['clipping','benchmark'] when 'clipping.edit' then array['clipping','benchmark']
   when 'creators.view' then array['creators'] when 'creators.edit' then array['creators']
   when 'engagement.view' then array['engagement'] when 'engagement.edit' then array['engagement']
   else null end;
  if required is null or (cardinality(required)>0 and not (p_modules ?| required))
  then raise exception 'organization_denied' using errcode='42501'; end if;
  if (code like '%.edit' or code in ('tasks.all','tasks.approve')) and not (split_part(code,'.',1)||'.view'=any(p_codes))
  then raise exception 'organization_denied' using errcode='42501'; end if;
 end loop;
 if 'calendar.view'=any(p_codes) and not array['final_approval.view','final_approval.edit']<@p_codes
 then raise exception 'organization_denied' using errcode='42501'; end if;
end;
$$;
revoke all on function mugo_organization_private.validate_operational_codes(text[],jsonb) from public, anon, authenticated, service_role;

-- Private preparation locks the same tenant and authority tables as the
-- existing independent writer, plus the organization. The caller is the
-- trusted server with the verified actor; never accept actor from browser.
create function mugo_organization_private.prepare_operational_write(
 p_org uuid,p_actor uuid,p_target uuid,p_client text,p_member_version bigint,p_client_version bigint,p_contract_version bigint,
 p_expected_link uuid,p_codes text[],p_expected_codes text[])
returns uuid language plpgsql security definer set search_path='' as $$
declare oid uuid; target_version bigint; assoc_version bigint; contract public.tenant_commercial_modules%rowtype; owned public.organization_operational_links%rowtype;
begin
 if p_org is null or p_actor is null or p_target is null or p_actor=p_target or p_client is null
 then raise exception 'organization_invalid' using errcode='22023'; end if;
 if not pg_try_advisory_xact_lock(hashtextextended(p_client,2081))
 then raise exception 'organization_conflict' using errcode='40001'; end if;
 lock table public.platform_admins in share mode nowait;
 lock table public.client_memberships,public.client_member_permissions in share row exclusive mode nowait;
 lock table public.tenant_commercial_modules in share mode nowait;
 perform 1 from public.organizations where id=p_org and status='active' for update nowait;
 if not found then raise exception 'organization_denied' using errcode='42501'; end if;
 if not mugo_organization_private.is_global(p_actor) and
   (mugo_organization_private.is_internal(p_actor) or not exists(select 1 from public.organization_memberships
      where organization_id=p_org and user_id=p_actor and role='organization_admin' and status='active'))
 then raise exception 'organization_denied' using errcode='42501'; end if;
 select * into contract from public.tenant_commercial_modules where client_id=p_client;
 if contract.operation_mode is distinct from 'independent' or contract.membership_guard_enabled is not true
 then raise exception 'organization_denied' using errcode='42501'; end if;
 select * into owned from public.organization_operational_links where client_id=p_client and user_id=p_target;
 if p_expected_link is not null then
  if owned.organization_id is distinct from p_org or owned.membership_id is distinct from p_expected_link
   or not exists(select 1 from public.client_memberships where id=p_expected_link and client_id=p_client and user_id=p_target and role='viewer' and status='active' and organization_origin=p_org and not access_total and not view_all and permission_preset='personalizado')
  then raise exception 'organization_denied' using errcode='42501'; end if;
  oid:=p_expected_link;
 end if;
 if p_codes is not null then
  if mugo_organization_private.is_internal(p_target)
    or mugo_organization_private.is_pending_identity(p_target)
  then raise exception 'organization_denied' using errcode='42501'; end if;
  perform 1 from public.clients where id=p_client and status='active' for share nowait;
  if not found then raise exception 'organization_denied' using errcode='42501'; end if;
  select version into target_version from public.organization_memberships where organization_id=p_org and user_id=p_target and status='active';
  select version into assoc_version from public.organization_clients where organization_id=p_org and client_id=p_client and status='active';
  if target_version is null or assoc_version is null then raise exception 'organization_denied' using errcode='42501'; end if;
  if p_member_version is distinct from target_version or p_client_version is distinct from assoc_version or p_contract_version is distinct from contract.version
  then raise exception 'organization_conflict' using errcode='40001'; end if;
  perform mugo_organization_private.validate_operational_codes(p_codes,contract.module_keys);
  if p_expected_link is null then
   if p_expected_codes is not null or owned.membership_id is not null
     or exists(select 1 from public.client_memberships where client_id=p_client and user_id=p_target)
     or exists(select 1 from public.client_member_permissions where client_id=p_client and user_id=p_target)
   then raise exception 'organization_denied' using errcode='42501'; end if;
   oid:=gen_random_uuid();
   insert into public.organization_operational_links(organization_id,client_id,user_id,membership_id) values(p_org,p_client,p_target,oid);
  else
   -- Edit preserves the immutable membership UUID, department assignments,
   -- and all direct links. Compare the complete previously displayed rights.
   if p_expected_codes is null or cardinality(p_expected_codes)<>(select count(distinct c) from unnest(p_expected_codes)c)
    or (select coalesce(array_agg(permission_code order by permission_code),array[]::text[]) from public.client_member_permissions
      where client_id=p_client and user_id=p_target and granted) is distinct from
      (select coalesce(array_agg(c order by c),array[]::text[]) from unnest(p_expected_codes)c)
    or exists(select 1 from public.client_member_permissions where client_id=p_client and user_id=p_target and not granted)
   then raise exception 'organization_conflict' using errcode='40001'; end if;
  end if;
 elsif p_expected_link is null or p_expected_codes is not null then
  raise exception 'organization_invalid' using errcode='22023';
 end if;
 insert into mugo_organization_private.operational_writer_scope(backend_pid,transaction_id,client_id,user_id,previous_codes)
 values(pg_backend_pid(),pg_current_xact_id(),p_client,p_target,
   (select coalesce(jsonb_agg(permission_code order by permission_code),'[]'::jsonb)
    from public.client_member_permissions where client_id=p_client and user_id=p_target and granted));
 return oid;
end;
$$;

create function mugo_organization_private.finish_operational_write(
 p_org uuid,p_actor uuid,p_target uuid,p_client text,p_link uuid,p_codes text[])
returns void language plpgsql security definer set search_path='' as $$
declare previous jsonb;
begin
 delete from mugo_organization_private.operational_writer_scope where backend_pid=pg_backend_pid()
   and transaction_id=pg_current_xact_id() and client_id=p_client and user_id=p_target returning previous_codes into previous;
 if not found then raise exception 'organization_denied' using errcode='42501'; end if;
 if p_codes is null then
  if exists(select 1 from public.client_memberships where id=p_link or (client_id=p_client and user_id=p_target))
    or exists(select 1 from public.client_member_permissions where client_id=p_client and user_id=p_target)
  then raise exception 'organization_conflict' using errcode='40001'; end if;
  delete from public.organization_operational_links where organization_id=p_org and client_id=p_client and user_id=p_target and membership_id=p_link;
  if not found then raise exception 'organization_conflict' using errcode='40001'; end if;
 else
  if not exists(select 1 from public.client_memberships where id=p_link and client_id=p_client and user_id=p_target
        and role='viewer' and status='active' and organization_origin=p_org and permission_preset='personalizado' and not view_all and not access_total)
   or (select coalesce(array_agg(permission_code order by permission_code),array[]::text[]) from public.client_member_permissions where client_id=p_client and user_id=p_target and granted)
      is distinct from (select array_agg(c order by c) from unnest(p_codes)c)
  then raise exception 'organization_conflict' using errcode='40001'; end if;
 end if;
 insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,before_state,after_state)
 values(p_org,p_actor,case when p_codes is null then 'operational_revoked' when previous='[]'::jsonb then 'operational_granted' else 'operational_changed' end,p_target::text,
   jsonb_build_object('client_id',p_client,'membership_id',p_link,'codes',previous),
   jsonb_build_object('client_id',p_client,'membership_id',p_link,'codes',coalesce(to_jsonb(p_codes),'[]'::jsonb)));
end;
$$;
revoke all on function mugo_organization_private.prepare_operational_write(uuid,uuid,uuid,text,bigint,bigint,bigint,uuid,text[],text[]),
 mugo_organization_private.finish_operational_write(uuid,uuid,uuid,text,uuid,text[]) from public, anon, authenticated, service_role;
grant execute on function mugo_organization_private.prepare_operational_write(uuid,uuid,uuid,text,bigint,bigint,bigint,uuid,text[],text[]),
 mugo_organization_private.finish_operational_write(uuid,uuid,uuid,text,uuid,text[]) to service_role;

create function mugo_organization_private.change_departments(
 p_org uuid,p_actor uuid,p_target uuid,p_client text,p_link uuid,p_expected text[],p_departments text[])
returns jsonb language plpgsql security definer set search_path='' as $$
declare previous text[]; wanted text[];
begin
 if not exists(select 1 from mugo_organization_private.operational_writer_scope
   where backend_pid=pg_backend_pid() and transaction_id=pg_current_xact_id_if_assigned()
   and client_id=p_client and user_id=p_target)
 then raise exception 'organization_denied' using errcode='42501'; end if;
 if p_expected is null or p_departments is null or cardinality(p_departments)>11 or cardinality(p_expected)>11
   or cardinality(p_departments)<>(select count(distinct d) from unnest(p_departments)d)
   or cardinality(p_expected)<>(select count(distinct d) from unnest(p_expected)d)
   or exists(select 1 from unnest(p_departments)d where d not in ('Atendimento','CRM','Criação','Dados','Design','Desenvolvimento','Estratégia','Mídia','Operações','Redação','Social Media'))
 then raise exception 'organization_invalid' using errcode='22023'; end if;
 if not pg_try_advisory_xact_lock(hashtextextended('tenant-department:'||p_client||':'||p_target::text,205))
 then raise exception 'organization_conflict' using errcode='40001'; end if;
 lock table public.tenant_member_departments in share row exclusive mode nowait;
 select coalesce(array_agg(department order by department),array[]::text[]) into previous from public.tenant_member_departments where client_id=p_client and user_id=p_target;
 if previous is distinct from (select coalesce(array_agg(d order by d),array[]::text[]) from unnest(p_expected)d)
 then raise exception 'organization_conflict' using errcode='40001'; end if;
 select coalesce(array_agg(d order by d),array[]::text[]) into wanted from unnest(p_departments)d;
 delete from public.tenant_member_departments where client_id=p_client and user_id=p_target;
 insert into public.tenant_member_departments(client_id,user_id,department,updated_by)
  select p_client,p_target,d,p_actor from unnest(wanted)d;
 insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,before_state,after_state)
 values(p_org,p_actor,'departments_changed',p_target::text,
   jsonb_build_object('client_id',p_client,'membership_id',p_link,'departments',to_jsonb(previous)),
   jsonb_build_object('client_id',p_client,'membership_id',p_link,'departments',to_jsonb(wanted)));
 return jsonb_build_object('departments',to_jsonb(wanted));
end;
$$;
revoke all on function mugo_organization_private.change_departments(uuid,uuid,uuid,text,uuid,text[],text[]) from public, anon, authenticated, service_role;
grant execute on function mugo_organization_private.change_departments(uuid,uuid,uuid,text,uuid,text[],text[]) to service_role;

-- SECURITY INVOKER deliberately retains the original independent service-role
-- marker and its protections. No second effective permission store.
create function public.change_organization_operational_access(
 p_org uuid,p_actor uuid,p_target uuid,p_client text,p_member_version bigint,p_client_version bigint,p_contract_version bigint,
 p_expected_link uuid,p_codes text[],p_expected_codes text[] default null,
 p_departments text[] default null,p_expected_departments text[] default null)
returns jsonb language plpgsql security invoker set search_path='' as $$
declare link uuid;
begin
 link:=mugo_organization_private.prepare_operational_write(p_org,p_actor,p_target,p_client,p_member_version,p_client_version,p_contract_version,p_expected_link,p_codes,p_expected_codes);
 perform mugo_admin_private.begin_membership_write(p_client,p_target);
 if p_expected_link is null then
  insert into public.client_memberships(id,user_id,client_id,role,status,permission_preset,view_all,access_total,organization_origin)
    values(link,p_target,p_client,'viewer','active','personalizado',false,false,p_org);
  insert into public.client_member_permissions(client_id,user_id,permission_code,granted)
    select p_client,p_target,c,true from unnest(p_codes)c;
 elsif p_codes is not null then
  delete from public.client_member_permissions where client_id=p_client and user_id=p_target;
  insert into public.client_member_permissions(client_id,user_id,permission_code,granted)
    select p_client,p_target,c,true from unnest(p_codes)c;
 else
  delete from public.client_member_permissions where client_id=p_client and user_id=p_target;
  delete from public.client_memberships where id=link and client_id=p_client and user_id=p_target;
 end if;
 perform mugo_admin_private.end_membership_write(p_client,p_target);
 if p_departments is not null or p_expected_departments is not null then
  if p_codes is null then raise exception 'organization_invalid' using errcode='22023'; end if;
  perform mugo_organization_private.change_departments(p_org,p_actor,p_target,p_client,link,p_expected_departments,p_departments);
 end if;
 perform mugo_organization_private.finish_operational_write(p_org,p_actor,p_target,p_client,link,p_codes);
 return jsonb_build_object('client_id',p_client,'user_id',p_target,'membership_id',link,'status',
   case when p_codes is not null then 'active' else 'revoked' end);
end;
$$;
revoke all on function public.change_organization_operational_access(uuid,uuid,uuid,text,bigint,bigint,bigint,uuid,text[],text[],text[],text[]) from public, anon, authenticated, service_role;
grant execute on function public.change_organization_operational_access(uuid,uuid,uuid,text,bigint,bigint,bigint,uuid,text[],text[],text[],text[]) to service_role;

-- Lifecycle operations revoke only links owned by this organization. Any
-- failure rolls back the lifecycle update and every canonical revocation.
create or replace function public.change_organization_member(p_org uuid,p_actor_id uuid,p_target_id uuid,p_expected_version bigint,p_role text,p_status text)
returns jsonb language plpgsql security invoker set search_path='' as $$
declare result jsonb; link record;
begin
 result:=mugo_organization_private.change_member(p_org,p_actor_id,p_target_id,p_expected_version,p_role,p_status);
 if p_status='inactive' then
  for link in select * from public.organization_operational_links where organization_id=p_org and user_id=p_target_id order by client_id loop
   perform public.change_organization_operational_access(p_org,p_actor_id,p_target_id,link.client_id,null,null,null,link.membership_id,null);
  end loop;
 end if;
 return result;
end;
$$;
create or replace function public.change_organization_client(p_org uuid,p_actor_id uuid,p_client_id text,p_expected_version bigint,p_status text)
returns jsonb language plpgsql security invoker set search_path='' as $$
declare result jsonb; link record;
begin
 result:=mugo_organization_private.change_client(p_org,p_actor_id,p_client_id,p_expected_version,p_status);
 if p_status='inactive' then
  for link in select * from public.organization_operational_links where organization_id=p_org and client_id=p_client_id order by user_id loop
   perform public.change_organization_operational_access(p_org,p_actor_id,link.user_id,p_client_id,null,null,null,link.membership_id,null);
  end loop;
 end if;
 return result;
end;
$$;

-- Read-only preparation for Cadastro. No membership is created, inherited,
-- replaced, activated, or revoked here. Existing direct grants are protected.
create function public.read_organization_operational_state(p_org uuid,p_actor_id uuid,p_target_id uuid)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare result jsonb;
begin
 select jsonb_build_object(
   'organization_id',o.id,'user_id',t.user_id,'member_status',t.status,'member_version',t.version,
   'first_access_pending',exists(select 1 from public.organization_provisioning p where p.target_user_id=t.user_id and p.status='pending_first_access'),
   'clients',coalesce((
     select jsonb_agg(jsonb_build_object(
       'client_id',c.id,'name',c.name,'client_status',c.status,
       'association_version',oc.version,
       'access_origin',case
         when own.membership_id=m.id then 'organization'
         when m.user_id is not null then 'existing_direct'
         when exists(select 1 from public.client_member_permissions p where p.client_id=c.id and p.user_id=t.user_id) then 'latent_permissions'
         else 'none' end,
       'membership_status',m.status,'organization_link_id',own.membership_id,
       'organization_departments',case when own.membership_id=m.id then
         (select coalesce(jsonb_agg(d.department order by d.department),'[]'::jsonb)
           from public.tenant_member_departments d where d.client_id=c.id and d.user_id=t.user_id)
         else null end,
       'organization_codes',case when own.membership_id=m.id then
         (select coalesce(jsonb_agg(p.permission_code order by p.permission_code),'[]'::jsonb)
          from public.client_member_permissions p where p.client_id=c.id and p.user_id=t.user_id and p.granted)
         else null end,
       'contract_configured',cm.client_id is not null,'membership_guard_enabled',cm.membership_guard_enabled,
       'operation_mode',cm.operation_mode,
       'contract_version',cm.version,'contract_modules',cm.module_keys,
       'state',case
         when t.status<>'active' or exists(select 1 from public.organization_provisioning p where p.target_user_id=t.user_id and p.status='pending_first_access')
           then 'member_not_ready'
         when p_actor_id=p_target_id then 'self_protected'
         when c.status<>'active' then 'company_not_active'
         when own.membership_id=m.id then 'organization_managed'
         when m.user_id is not null then 'direct_access_protected'
         when exists(select 1 from public.client_member_permissions p where p.client_id=c.id and p.user_id=t.user_id) then 'latent_permissions_protected'
         when cm.client_id is null then 'contract_review_required'
         else 'unassigned' end
     ) order by c.name,c.id)
     from public.organization_clients oc
     join public.clients c on c.id=oc.client_id
     left join public.client_memberships m on m.client_id=c.id and m.user_id=t.user_id
     left join public.organization_operational_links own on own.organization_id=o.id and own.client_id=c.id and own.user_id=t.user_id
     left join public.tenant_commercial_modules cm on cm.client_id=c.id
     where oc.organization_id=o.id and oc.status='active'
   ),'[]'::jsonb))
 into result
 from public.organizations o
 join public.organization_memberships t on t.organization_id=o.id and t.user_id=p_target_id
 where o.id=p_org and o.status='active'
   and (exists(select 1 from public.platform_admins a where a.user_id=p_actor_id and a.role='platform_admin')
        or (exists(select 1 from public.organization_memberships a where a.organization_id=o.id and a.user_id=p_actor_id
             and a.role='organization_admin' and a.status='active')
            and not exists(select 1 from public.client_memberships a where a.user_id=p_actor_id
              and a.role in ('agency_admin','platform_admin','account_manager'))))
   and not exists(select 1 from public.platform_admins a where a.user_id=t.user_id and a.role='platform_admin')
   and not exists(select 1 from public.client_memberships a where a.user_id=t.user_id
     and a.role in ('agency_admin','platform_admin','account_manager'));
 if result is null then raise exception 'organization_denied' using errcode='42501'; end if;
 return result;
end;
$$;
revoke all on function public.read_organization_operational_state(uuid,uuid,uuid) from public, anon, authenticated, service_role;
grant execute on function public.read_organization_operational_state(uuid,uuid,uuid) to service_role;

-- Narrow the existing RLS helper for organization-managed memberships only.
-- Those memberships use the reviewed server path, not broad direct RLS grants.
-- Both signatures verified against the deployed definitions.
create or replace function public.is_client_member(p_client_id text)
returns boolean language sql stable security definer set search_path='' as $$
 select exists(select 1 from public.client_memberships m
   where m.client_id=p_client_id and m.user_id=auth.uid() and m.organization_origin is null);
$$;
create or replace function public.is_client_member(p_client_id uuid)
returns boolean language sql stable security definer set search_path='' as $$
 select exists(select 1 from public.client_memberships m
   where m.client_id=p_client_id::text and m.user_id=auth.uid() and m.organization_origin is null);
$$;
-- Discover only the actor's eligible management contexts within the server
-- pilot scope. Organizations are never returned as operational client IDs.
create function public.list_organization_management_contexts(p_actor_id uuid,p_allowed_ids uuid[])
returns jsonb language sql stable security invoker set search_path='' as $$
 select jsonb_build_object('organizations',coalesce(jsonb_agg(
   jsonb_build_object('organization_id',o.id,'name',o.name,'role',
    case when g.is_global then 'platform_admin' else m.role end)
   order by o.name,o.id),'[]'::jsonb))
 from public.organizations o
 cross join lateral (select exists(select 1 from public.platform_admins a where a.user_id=p_actor_id and a.role='platform_admin') as is_global) g
 left join public.organization_memberships m on m.organization_id=o.id and m.user_id=p_actor_id
 where o.status='active' and o.id=any(p_allowed_ids)
  and (g.is_global or (m.status='active' and m.role in ('organization_admin','organization_manager')
    and not exists(select 1 from public.client_memberships a where a.user_id=p_actor_id
      and a.role in ('agency_admin','platform_admin','account_manager'))))
$$;
revoke all on function public.list_organization_management_contexts(uuid,uuid[]) from public, anon, authenticated, service_role;
grant execute on function public.list_organization_management_contexts(uuid,uuid[]) to service_role;

-- First access. The trusted backend verifies the current password, changes it
-- through Auth and revokes every refresh session before calling this; the
-- database independently re-checks the reserved identity and its state. A
-- browser flag or user metadata is never accepted as evidence. The waiver is
-- accepted only when a platform administrator reserved the account as such.
create function mugo_organization_private.activate_first_access(p_target uuid,p_allowed_orgs uuid[],p_mode text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare attempt public.organization_provisioning%rowtype; new_version bigint; actual_email text;
begin
 if p_target is null or p_allowed_orgs is null or p_mode is null or p_mode not in ('password_changed','waived_for_test')
 then raise exception 'organization_invalid' using errcode='22023'; end if;
 -- Same lock order as the canonical operational writer used afterwards.
 lock table public.platform_admins in share mode nowait;
 lock table public.client_memberships,public.client_member_permissions in share row exclusive mode nowait;
 lock table public.tenant_commercial_modules in share mode nowait;
 select * into attempt from public.organization_provisioning where target_user_id=p_target;
 if not found or not (attempt.organization_id=any(p_allowed_orgs))
 then raise exception 'organization_denied' using errcode='42501'; end if;
 perform 1 from public.organizations where id=attempt.organization_id and status='active' for update nowait;
 if not found then raise exception 'organization_denied' using errcode='42501'; end if;
 select * into attempt from public.organization_provisioning where request_id=attempt.request_id for update nowait;
 if attempt.status='completed' then
   return jsonb_build_object('organization_id',attempt.organization_id,'user_id',p_target,'status','completed','already_completed',true);
 end if;
 if attempt.status<>'pending_first_access'
   or (p_mode='waived_for_test') is distinct from (attempt.first_access='waived_for_test')
 then raise exception 'organization_denied' using errcode='42501'; end if;
 select lower(email) into actual_email from auth.users where id=p_target and email_confirmed_at is not null
   and (banned_until is null or banned_until<=clock_timestamp())
   and (p_mode='waived_for_test' or last_sign_in_at is not null) for share nowait;
 if actual_email is distinct from attempt.login||'@acesso.mugo.ag' or mugo_organization_private.is_internal(p_target)
   or exists(select 1 from public.client_memberships where user_id=p_target)
   or exists(select 1 from public.client_member_permissions where user_id=p_target)
 then raise exception 'organization_denied' using errcode='42501'; end if;
 update public.organization_provisioning set status='completed',completed_at=clock_timestamp() where request_id=attempt.request_id;
 update public.organization_memberships set status='active',version=version+1
   where organization_id=attempt.organization_id and user_id=p_target and status='inactive' and role='organization_member'
   returning version into new_version;
 if new_version is null then raise exception 'organization_denied' using errcode='42501'; end if;
 insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,before_state,after_state)
   values(attempt.organization_id,p_target,'first_access_completed',p_target::text,
     jsonb_build_object('status','pending_first_access','request_id',attempt.request_id),
     jsonb_build_object('status','completed','mode',p_mode,'member_version',new_version));
 return jsonb_build_object('organization_id',attempt.organization_id,'user_id',p_target,'status','completed',
   'already_completed',false,'creator',attempt.actor_user_id,'member_version',new_version,'planned_access',attempt.planned_access);
end;
$$;
revoke all on function mugo_organization_private.activate_first_access(uuid,uuid[],text) from public, anon, authenticated, service_role;
grant execute on function mugo_organization_private.activate_first_access(uuid,uuid[],text) to service_role;

-- Planned grants are applied by the existing canonical writer, as the creator,
-- under current authority, versions, contract and backend allowlist. A grant
-- that is no longer authorized is skipped and reported, never forced; a
-- transient conflict rolls back the whole completion so it can be retried.
create function public.complete_organization_first_access(p_target uuid,p_allowed_orgs uuid[],p_allowed_clients text[],p_mode text)
returns jsonb language plpgsql security invoker set search_path='' as $$
declare state jsonb; item jsonb; applied text[]:=array[]::text[]; skipped jsonb:='[]'::jsonb; assoc bigint; contract bigint; deps text[]; codes text[];
begin
 state:=mugo_organization_private.activate_first_access(p_target,p_allowed_orgs,p_mode);
 if (state->>'already_completed')::boolean then return state; end if;
 for item in select value from jsonb_array_elements(state->'planned_access') loop
  if not ((item->>'client_id')=any(coalesce(p_allowed_clients,array[]::text[]))) then
   skipped:=skipped||jsonb_build_array(jsonb_build_object('client_id',item->>'client_id','reason','not_enabled'));
   continue;
  end if;
  select version into assoc from public.organization_clients where organization_id=(state->>'organization_id')::uuid and client_id=item->>'client_id' and status='active';
  select version into contract from public.tenant_commercial_modules where client_id=item->>'client_id';
  select coalesce(array_agg(v),array[]::text[]) into codes from jsonb_array_elements_text(item->'codes') v;
  select coalesce(array_agg(v),array[]::text[]) into deps from jsonb_array_elements_text(item->'departments') v;
  begin
   perform public.change_organization_operational_access((state->>'organization_id')::uuid,(state->>'creator')::uuid,p_target,
     item->>'client_id',(state->>'member_version')::bigint,assoc,contract,null,codes,null,
     case when cardinality(deps)>0 then deps end,case when cardinality(deps)>0 then array[]::text[] end);
   applied:=applied||(item->>'client_id');
  exception when insufficient_privilege or invalid_parameter_value then
   skipped:=skipped||jsonb_build_array(jsonb_build_object('client_id',item->>'client_id','reason','no_longer_authorized'));
  end;
 end loop;
 return jsonb_build_object('organization_id',state->'organization_id','user_id',p_target,'status','completed',
   'already_completed',false,'applied',to_jsonb(applied),'skipped',skipped);
end;
$$;
revoke all on function public.complete_organization_first_access(uuid,uuid[],text[],text) from public, anon, authenticated, service_role;
grant execute on function public.complete_organization_first_access(uuid,uuid[],text[],text) to service_role;

-- Identity-scoped state for the first-access screen. No other user's data.
create function public.read_organization_first_access(p_actor uuid,p_allowed_orgs uuid[])
returns jsonb language sql stable security invoker set search_path='' as $$
 select coalesce((select jsonb_build_object('pending',p.status='pending_first_access','status',p.status,
     'organization_id',o.id,'organization_name',o.name,'login',p.login,'first_access',p.first_access)
   from public.organization_provisioning p join public.organizations o on o.id=p.organization_id
   where p.target_user_id=p_actor and o.id=any(p_allowed_orgs) and o.status='active'),
   jsonb_build_object('pending',false,'status','none'))
$$;
revoke all on function public.read_organization_first_access(uuid,uuid[]) from public, anon, authenticated, service_role;
grant execute on function public.read_organization_first_access(uuid,uuid[]) to service_role;

-- Cancelling keeps the identity quarantined (no rights can ever be released)
-- and never deletes or alters the Auth account.
create function mugo_organization_private.cancel_provisioning(p_org uuid,p_actor_id uuid,p_request_id uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
declare attempt public.organization_provisioning%rowtype;
begin
 if p_org is null or p_actor_id is null or p_request_id is null then raise exception 'organization_invalid' using errcode='22023'; end if;
 lock table public.platform_admins,public.client_memberships in share mode nowait;
 perform 1 from public.organizations where id=p_org and status='active' for update nowait;
 if not found then raise exception 'organization_denied' using errcode='42501'; end if;
 if not mugo_organization_private.is_global(p_actor_id) and
    (mugo_organization_private.is_internal(p_actor_id) or not exists(select 1 from public.organization_memberships
      where organization_id=p_org and user_id=p_actor_id and role='organization_admin' and status='active'))
 then raise exception 'organization_denied' using errcode='42501'; end if;
 select * into attempt from public.organization_provisioning where request_id=p_request_id and organization_id=p_org for update nowait;
 if not found or attempt.status not in ('reserved','pending_first_access') then raise exception 'organization_denied' using errcode='42501'; end if;
 update public.organization_provisioning set status='cancelled' where request_id=p_request_id;
 insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,before_state,after_state)
   values(p_org,p_actor_id,'provision_cancelled',p_request_id::text,jsonb_build_object('status',attempt.status),jsonb_build_object('status','cancelled'));
 return jsonb_build_object('request_id',p_request_id,'status','cancelled');
end;
$$;
revoke all on function mugo_organization_private.cancel_provisioning(uuid,uuid,uuid) from public, anon, authenticated, service_role;
grant execute on function mugo_organization_private.cancel_provisioning(uuid,uuid,uuid) to service_role;
create function public.cancel_organization_provisioning(p_org uuid,p_actor_id uuid,p_request_id uuid)
returns jsonb language sql security invoker set search_path='' as $$
 select mugo_organization_private.cancel_provisioning(p_org,p_actor_id,p_request_id)
$$;
revoke all on function public.cancel_organization_provisioning(uuid,uuid,uuid) from public, anon, authenticated, service_role;
grant execute on function public.cancel_organization_provisioning(uuid,uuid,uuid) to service_role;

-- In-app invitation delivery: pending invitations addressed to the
-- authenticated account's current confirmed e-mail, within the server pilot.
-- The secret is never returned; acceptance still requires it.
create function mugo_organization_private.list_my_invitations(p_actor uuid,p_allowed_orgs uuid[])
returns jsonb language sql stable security definer set search_path='' as $$
 select jsonb_build_object('invitations',coalesce(jsonb_agg(jsonb_build_object('invitation_id',i.id,
   'organization_id',o.id,'organization_name',o.name,'expires_at',i.expires_at) order by i.created_at desc),'[]'::jsonb))
 from auth.users u
 join public.organization_invitations i on i.email=lower(btrim(u.email)) and i.status='pending' and i.expires_at>clock_timestamp()
 join public.organizations o on o.id=i.organization_id and o.status='active' and o.id=any(p_allowed_orgs)
 where u.id=p_actor and u.email_confirmed_at is not null and (u.banned_until is null or u.banned_until<=clock_timestamp())
$$;
revoke all on function mugo_organization_private.list_my_invitations(uuid,uuid[]) from public, anon, authenticated, service_role;
grant execute on function mugo_organization_private.list_my_invitations(uuid,uuid[]) to service_role;
create function public.list_my_organization_invitations(p_actor uuid,p_allowed_orgs uuid[])
returns jsonb language sql stable security invoker set search_path='' as $$
 select mugo_organization_private.list_my_invitations(p_actor,p_allowed_orgs)
$$;
revoke all on function public.list_my_organization_invitations(uuid,uuid[]) from public, anon, authenticated, service_role;
grant execute on function public.list_my_organization_invitations(uuid,uuid[]) to service_role;

-- Company options for the direct-creation form: active associations and the
-- contract projection the server needs to offer reviewed codes. Admin only.
create function public.read_organization_provisioning_options(p_org uuid,p_actor_id uuid)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare result jsonb;
begin
 select jsonb_build_object('organization_id',o.id,'clients',coalesce((select jsonb_agg(jsonb_build_object(
     'client_id',c.id,'name',c.name,'operation_mode',cm.operation_mode,'membership_guard_enabled',cm.membership_guard_enabled,
     'contract_modules',cm.module_keys) order by c.name,c.id)
   from public.organization_clients oc join public.clients c on c.id=oc.client_id and c.status='active'
   left join public.tenant_commercial_modules cm on cm.client_id=c.id
   where oc.organization_id=o.id and oc.status='active'),'[]'::jsonb))
 into result from public.organizations o
 where o.id=p_org and o.status='active'
   and (exists(select 1 from public.platform_admins a where a.user_id=p_actor_id and a.role='platform_admin')
        or (exists(select 1 from public.organization_memberships a where a.organization_id=o.id and a.user_id=p_actor_id
             and a.role='organization_admin' and a.status='active')
            and not exists(select 1 from public.client_memberships a where a.user_id=p_actor_id
              and a.role in ('agency_admin','platform_admin','account_manager'))));
 if result is null then raise exception 'organization_denied' using errcode='42501'; end if;
 return result;
end;
$$;
revoke all on function public.read_organization_provisioning_options(uuid,uuid) from public, anon, authenticated, service_role;
grant execute on function public.read_organization_provisioning_options(uuid,uuid) to service_role;

notify pgrst, 'reload schema';
commit;
