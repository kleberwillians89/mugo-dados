-- Draft financial foundation. No financial data, grants to people, or changes
-- to the operational model are seeded by this migration.
begin;
create schema mugo_finance_private;
revoke all on schema mugo_finance_private from public,anon,authenticated,service_role;
grant usage on schema mugo_finance_private to service_role;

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
 company_labels jsonb not null,
 worker_labels jsonb not null,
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
  and o.status='active' and p_write is not null and (not p_write or f.access_level='write')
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

-- Explicit additional staff for the legacy Mugô organization. Being a client
-- contact, global administrator or legacy tenant member does not enroll anyone.
-- Enrollment and finance grants are separately approved administrative operations.
create table mugo_finance_private.additional_workforce (
 organization_id uuid not null references public.organizations(id) on delete restrict,
 user_id uuid not null references auth.users(id) on delete restrict,
 active boolean not null default true,
 primary key(organization_id,user_id)
);
alter table mugo_finance_private.additional_workforce enable row level security;
revoke all on mugo_finance_private.additional_workforce from public,anon,authenticated,service_role;

create function mugo_finance_private.current_scope(p_org uuid)
returns jsonb language sql stable security invoker set search_path='' as $$
 select jsonb_build_object(
 'companies',coalesce((select jsonb_agg(jsonb_build_object('client_id',c.id,'name',c.name) order by c.id)
   from public.organization_clients oc join public.clients c on c.id=oc.client_id
   where oc.organization_id=p_org and oc.status='active' and c.status='active'),'[]'::jsonb),
 'workers',coalesce((select jsonb_agg(jsonb_build_object('user_id',u.id,'name',left(coalesce(nullif(u.raw_user_meta_data->>'full_name',''),nullif(u.raw_user_meta_data->>'name',''),u.id::text),120)) order by u.id)
   from auth.users u join (
     select m.user_id from public.organization_memberships m where m.organization_id=p_org and m.status='active'
     union select w.user_id from mugo_finance_private.additional_workforce w where w.organization_id=p_org and w.active
   ) eligible on eligible.user_id=u.id),'[]'::jsonb))
$$;
revoke all on function mugo_finance_private.current_scope(uuid) from public,anon,authenticated,service_role;

create function mugo_finance_private.read_month(p_org uuid,p_actor uuid,p_month date)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare r mugo_finance_private.month_revisions%rowtype; scope jsonb; companies text[]; workers uuid[];
begin
 if not mugo_finance_private.has_authority(p_org,p_actor,false) then
  raise exception 'finance_denied' using errcode='42501';
 end if;
 if p_month is null or extract(day from p_month)<>1 or p_month not between date '2000-01-01' and date '2100-12-01' then
  raise exception 'finance_invalid_month' using errcode='22023';
 end if;
 scope:=mugo_finance_private.current_scope(p_org);
 companies:=array(select x->>'client_id' from jsonb_array_elements(scope->'companies') x order by x->>'client_id');
 workers:=array(select (x->>'user_id')::uuid from jsonb_array_elements(scope->'workers') x order by (x->>'user_id')::uuid);
 select * into r from mugo_finance_private.month_revisions where organization_id=p_org and month=p_month order by version desc limit 1;
 return jsonb_build_object('organization_id',p_org,'month',p_month,'version',coalesce(r.version,0),
  'writable',mugo_finance_private.has_authority(p_org,p_actor,true)
    and (r.version is null or (companies=r.company_scope and workers=r.worker_scope)),
  'companies',coalesce(r.company_labels,scope->'companies'),'workers',coalesce(r.worker_labels,scope->'workers'),
  'snapshot',coalesce(r.snapshot,jsonb_build_object('month',p_month,'roster_reviewed',false,'workers','[]'::jsonb,'companies','[]'::jsonb)));
end $$;
revoke all on function mugo_finance_private.read_month(uuid,uuid,date) from public,anon,authenticated,service_role;
grant execute on function mugo_finance_private.read_month(uuid,uuid,date) to service_role;

create function mugo_finance_private.save_month(p_org uuid,p_actor uuid,p_month date,p_expected bigint,p_snapshot jsonb)
returns jsonb language plpgsql security definer set search_path='' as $$
declare prior mugo_finance_private.month_revisions%rowtype; scope jsonb; companies text[]; workers uuid[];
begin
 if p_expected is null or p_expected<0 or p_expected>=9007199254740991
    or p_month is null or extract(day from p_month)<>1 or p_month not between date '2000-01-01' and date '2100-12-01'
    or p_snapshot is null or jsonb_typeof(p_snapshot)<>'object' or octet_length(p_snapshot::text)>2000000
    or p_snapshot->>'month' is distinct from p_month::text
    or jsonb_typeof(p_snapshot->'companies') is distinct from 'array'
    or jsonb_typeof(p_snapshot->'workers') is distinct from 'array' then
  raise exception 'finance_invalid_snapshot' using errcode='22023';
 end if;
 -- Freeze the authority and canonical scope before validating and appending.
 -- NOWAIT avoids deadlocks with organization lifecycle/legacy writers.
 lock table public.platform_admins,public.client_memberships,public.organization_memberships,
  public.organization_clients,public.clients,mugo_finance_private.authorities,mugo_finance_private.additional_workforce in share mode nowait;
 perform 1 from public.organizations where id=p_org and status='active' for update nowait;
 if not found or not mugo_finance_private.has_authority(p_org,p_actor,true) then
  raise exception 'finance_denied' using errcode='42501';
 end if;
 scope:=mugo_finance_private.current_scope(p_org);
 companies:=array(select x->>'client_id' from jsonb_array_elements(scope->'companies') x order by x->>'client_id');
 workers:=array(select (x->>'user_id')::uuid from jsonb_array_elements(scope->'workers') x order by (x->>'user_id')::uuid);
 select * into prior from mugo_finance_private.month_revisions where organization_id=p_org and month=p_month order by version desc limit 1;
 if coalesce(prior.version,0)<>p_expected or (prior.version is not null and (prior.company_scope<>companies or prior.worker_scope<>workers)) then
  raise exception 'finance_stale_scope' using errcode='40001';
 end if;
 -- Full numeric and field validation is performed by the typed server model.
 -- SQL independently enforces every identity and tenant boundary, even for a
 -- trusted service-role caller. No unrecognized identities are persisted.
 if exists(select 1 from jsonb_array_elements(p_snapshot->'companies') x where not coalesce((x->>'client_id')=any(companies),false))
 or exists(select 1 from jsonb_array_elements(p_snapshot->'workers') x where not coalesce((x->>'user_id')::uuid=any(workers),false))
 or exists(select 1 from jsonb_array_elements(p_snapshot->'workers') x cross join lateral jsonb_array_elements(x->'allocations') a
   where not coalesce((a->>'client_id')=any(companies),false)) then
  raise exception 'finance_scope_denied' using errcode='42501';
 end if;
 insert into mugo_finance_private.month_revisions(organization_id,month,version,company_scope,worker_scope,company_labels,worker_labels,snapshot,actor_id)
 values(p_org,p_month,p_expected+1,companies,workers,scope->'companies',scope->'workers',p_snapshot,p_actor);
 return jsonb_build_object('organization_id',p_org,'month',p_month,'version',p_expected+1);
end $$;
revoke all on function mugo_finance_private.save_month(uuid,uuid,date,bigint,jsonb) from public,anon,authenticated,service_role;
grant execute on function mugo_finance_private.save_month(uuid,uuid,date,bigint,jsonb) to service_role;

create function public.read_organization_finance(p_organization_id uuid,p_actor_id uuid,p_month date)
returns jsonb language sql stable security invoker set search_path='' as $$
 select mugo_finance_private.read_month(p_organization_id,p_actor_id,p_month)
$$;
create function public.save_organization_finance(p_organization_id uuid,p_actor_id uuid,p_month date,p_expected_version bigint,p_snapshot jsonb)
returns jsonb language sql security invoker set search_path='' as $$
 select mugo_finance_private.save_month(p_organization_id,p_actor_id,p_month,p_expected_version,p_snapshot)
$$;
revoke all on function public.read_organization_finance(uuid,uuid,date),public.save_organization_finance(uuid,uuid,date,bigint,jsonb) from public,anon,authenticated,service_role;
grant execute on function public.read_organization_finance(uuid,uuid,date),public.save_organization_finance(uuid,uuid,date,bigint,jsonb) to service_role;
notify pgrst, 'reload schema';
commit;
