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
  role text not null check (role in ('organization_admin','organization_member')),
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
-- No policies, RPCs, legacy data changes or new user grants.
notify pgrst, 'reload schema';
commit;
