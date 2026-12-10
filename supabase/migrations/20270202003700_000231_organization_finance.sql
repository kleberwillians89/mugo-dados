-- Draft financial foundation. No financial data, grants to people, or changes
-- to the operational model are seeded by this migration.
begin;
create schema mugo_finance_private;
revoke all on schema mugo_finance_private from public,anon,authenticated,service_role;

-- Independent, explicit authority. Organization and global administrators
-- do not inherit it. Initial grants and revocations require an approved DBA
-- operation; no grant-management endpoint is introduced by this migration.
create table mugo_finance_private.authorities (
 organization_id uuid not null references public.organizations(id) on delete restrict,
 user_id uuid not null references auth.users(id) on delete restrict,
 status text not null default 'active' check(status in ('active','inactive')),
 access_level text not null check(access_level in ('read','write')),
 authorized_at timestamptz not null default now(),
 authorized_by uuid not null,
 primary key(organization_id,user_id)
);
alter table mugo_finance_private.authorities enable row level security;
revoke all on mugo_finance_private.authorities from public,anon,authenticated,service_role;

-- Append-only monthly revisions, monetary and allocation records live apart
-- from the operational roster. No browser or direct backend table grants.
create table mugo_finance_private.month_revisions (
 organization_id uuid not null references public.organizations(id) on delete restrict,
 month date not null check(extract(day from month)=1 and month between date '2000-01-01' and date '2100-12-01'),
 version bigint not null check(version between 1 and 9007199254740991),
 company_scope text[] not null,
 worker_scope uuid[] not null,
 snapshot jsonb not null check(jsonb_typeof(snapshot)='object' and octet_length(snapshot::text)<=2000000),
 created_at timestamptz not null default now(),
 actor_id uuid not null,
 primary key(organization_id,month,version)
);
alter table mugo_finance_private.month_revisions enable row level security;
revoke all on mugo_finance_private.month_revisions from public,anon,authenticated,service_role;

-- Fail closed: explicit finance grant, active organization and a current
-- eligible managerial role. Global administrators need an explicit grant too.
-- Read and write endpoints will be wired only after independent review.
create function mugo_finance_private.has_authority(p_org uuid,p_actor uuid,p_write boolean)
returns boolean language sql stable security definer set search_path='' as $$
 select exists(
  select 1 from mugo_finance_private.authorities f
  join public.organizations o on o.id=f.organization_id
  where f.organization_id=p_org and f.user_id=p_actor and f.status='active'
  and o.status='active' and (not p_write or f.access_level='write')
  and (
   exists(select 1 from public.platform_admins a where a.user_id=p_actor and a.role='platform_admin')
   or (
    exists(select 1 from public.organization_memberships m where m.organization_id=p_org
       and m.user_id=p_actor and m.status='active' and m.role in ('organization_admin','organization_manager'))
    and not exists(select 1 from public.client_memberships a where a.user_id=p_actor
       and a.role in ('agency_admin','platform_admin','account_manager'))
   )
  )
 )
$$;
revoke all on function mugo_finance_private.has_authority(uuid,uuid,boolean) from public,anon,authenticated,service_role;
-- No exposed functions or data API access in this foundation.
commit;
