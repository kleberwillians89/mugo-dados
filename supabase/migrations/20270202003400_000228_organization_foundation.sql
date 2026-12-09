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
  from public.organizations o join public.organization_memberships m on m.organization_id=o.id
  where o.id=p_organization_id and o.status='active' and m.user_id=p_actor_id
    and m.status='active' and m.role in ('organization_admin','organization_manager');
  if result is null then
    raise exception 'organization_overview_denied' using errcode='42501';
  end if;
  return result;
end;
$$;
revoke all on function public.read_organization_overview_scope(uuid,uuid) from public,anon,authenticated;
grant execute on function public.read_organization_overview_scope(uuid,uuid) to service_role;
-- No operational access, write API, legacy data changes or new user grants.
notify pgrst, 'reload schema';
commit;
