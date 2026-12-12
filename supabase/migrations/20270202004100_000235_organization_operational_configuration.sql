-- Retire monetary persistence only if no historical revisions exist.
-- Retain eligibility and existing role/tenant relationships. No new grants to users.
begin;
lock table mugo_finance_private.month_revisions in access exclusive mode;
do $$ begin
 if exists(select 1 from mugo_finance_private.month_revisions) then
  raise exception 'financial_revisions_require_review';
 end if;
end $$;
alter table mugo_finance_private.month_revisions add constraint financial_persistence_retired check(false);
revoke execute on function public.read_organization_finance(uuid,uuid,date),public.save_organization_finance(uuid,uuid,date,bigint,text,jsonb),mugo_finance_private.read_month(uuid,uuid,date),mugo_finance_private.save_month(uuid,uuid,date,bigint,text,jsonb) from public,anon,authenticated,service_role;
update mugo_finance_private.authorities set status='inactive' where status='active';

create schema mugo_operations_private;
revoke all on schema mugo_operations_private from public,anon,authenticated,service_role;
grant usage on schema mugo_operations_private to service_role;
create table mugo_operations_private.additional_workforce (
 organization_id uuid not null references public.organizations(id) on delete restrict,
 user_id uuid not null references auth.users(id) on delete restrict,
 active boolean not null default true,
 primary key(organization_id,user_id)
);
alter table mugo_operations_private.additional_workforce enable row level security;
revoke all on mugo_operations_private.additional_workforce from public,anon,authenticated,service_role;
insert into mugo_operations_private.additional_workforce select organization_id,user_id,active from mugo_finance_private.additional_workforce;

-- Only a fixed structural projection: no names, monetary fields or free-text notes.
create table mugo_operations_private.month_revisions (
 organization_id uuid not null references public.organizations(id) on delete restrict,
 month date not null check(extract(day from month)=1 and month between date '2000-01-01' and date '2100-12-01'),
 version bigint not null check(version between 1 and 9007199254740991),
 snapshot jsonb not null check(jsonb_typeof(snapshot)='object' and octet_length(snapshot::text)<=500000),
 scope_token text not null,
 actor_id uuid not null,
 created_at timestamptz not null default now(),
 primary key(organization_id,month,version)
);
alter table mugo_operations_private.month_revisions enable row level security;
revoke all on mugo_operations_private.month_revisions from public,anon,authenticated,service_role;

create function mugo_operations_private.scope(p_org uuid) returns jsonb
language sql stable security invoker set search_path='' as $$
 select jsonb_build_object(
 'companies',coalesce((select jsonb_agg(jsonb_build_object('client_id',c.id,'name',c.name) order by c.id)
 from public.organization_clients oc join public.clients c on c.id=oc.client_id
 join public.organizations o on o.id=oc.organization_id
 where oc.organization_id=p_org and oc.status='active' and (c.status='active' or (o.explicit_management and c.status='invitation_pending'))),'[]'::jsonb),
 'workers',coalesce((select jsonb_agg(jsonb_build_object('user_id',u.id,'name',left(coalesce(nullif(trim(u.raw_user_meta_data->>'full_name'),''),nullif(trim(u.raw_user_meta_data->>'name'),''),nullif(split_part(u.email,'@',1),''),u.id::text),120)) order by u.id)
 from auth.users u join (
 select user_id from public.organization_memberships where organization_id=p_org and status='active' and role in ('organization_admin','organization_manager','organization_member')
 union select user_id from mugo_operations_private.additional_workforce where organization_id=p_org and active
 ) e on e.user_id=u.id),'[]'::jsonb))
$$;
revoke all on function mugo_operations_private.scope(uuid) from public,anon,authenticated,service_role;

create function mugo_operations_private.read_config(p_org uuid,p_actor uuid,p_month date) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare s jsonb; r mugo_operations_private.month_revisions%rowtype; token text;
begin
 -- Reuse canonical Cadastro authorization, not old financial grants.
 perform public.read_organization_roster(p_org,p_actor);
 if p_month is null or extract(day from p_month)<>1 or p_month not between date '2000-01-01' and date '2100-12-01' then
  raise exception 'organization_invalid_month' using errcode='22023';
 end if;
 s:=mugo_operations_private.scope(p_org);
 token:=md5(s::text);
 select * into r from mugo_operations_private.month_revisions where organization_id=p_org and month=p_month order by version desc limit 1;
 return s||jsonb_build_object('organization_id',p_org,'month',p_month,'version',coalesce(r.version,0),'scope_token',token,
 'scope_changed',coalesce(r.scope_token<>token,false),
 'snapshot',coalesce(r.snapshot,jsonb_build_object('model',null,'workers','[]'::jsonb,'companies','[]'::jsonb,'reviewed',false)));
end $$;
revoke all on function mugo_operations_private.read_config(uuid,uuid,date) from public,anon,authenticated,service_role;
grant execute on function mugo_operations_private.read_config(uuid,uuid,date) to service_role;

create function mugo_operations_private.save_config(p_org uuid,p_actor uuid,p_month date,p_version bigint,p_token text,p_snapshot jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare current jsonb; w jsonb; c jsonb; a jsonb; allocated bigint; worker_ids text[]:='{}'; company_ids text[]:='{}'; alloc_ids text[];
begin
 perform 1 from public.organizations where id=p_org and status='active' for update;
 current:=mugo_operations_private.read_config(p_org,p_actor,p_month);
 if p_version is null or p_token is null or p_version<>(current->>'version')::bigint or p_token<>current->>'scope_token' then
  raise exception 'organization_stale' using errcode='40001';
 end if;
 if jsonb_typeof(p_snapshot) is distinct from 'object' or octet_length(p_snapshot::text)>500000
   or not(p_snapshot ?& array['model','reviewed','workers','companies'])
   or p_snapshot-array['model','reviewed','workers','companies']<>'{}'::jsonb
   or jsonb_typeof(p_snapshot->'reviewed') is distinct from 'boolean'
   or jsonb_typeof(p_snapshot->'workers') is distinct from 'array'
   or jsonb_typeof(p_snapshot->'companies') is distinct from 'array'
   or (p_snapshot->'model'<>'null'::jsonb and coalesce(p_snapshot->>'model','') not in ('agency','network')) then
  raise exception 'organization_invalid_configuration' using errcode='22023';
 end if;
 for w in select value from jsonb_array_elements(p_snapshot->'workers') loop
  if jsonb_typeof(w) is distinct from 'object' or not(w ?& array['user_id','department','weekly_minutes','allocations'])
    or w-array['user_id','department','weekly_minutes','allocations']<>'{}'::jsonb
    or jsonb_typeof(w->'user_id') is distinct from 'string'
    or coalesce(w->>'department','') not in ('Social Media','Redação','Atendimento','Planejamento','Produção','Mídia','Relacionamento')
    or (w->'weekly_minutes'<>'null'::jsonb and (jsonb_typeof(w->'weekly_minutes')<>'number' or coalesce(w->>'weekly_minutes','') !~ '^[0-9]{1,5}$' or (w->>'weekly_minutes')::integer>10080))
    or jsonb_typeof(w->'allocations') is distinct from 'array'
    or w->>'user_id'=any(worker_ids)
    or not exists(select 1 from jsonb_array_elements(current->'workers') x where x->>'user_id'=w->>'user_id') then
   raise exception 'organization_invalid_worker' using errcode='22023';
  end if;
  worker_ids:=array_append(worker_ids,w->>'user_id');
  allocated:=0; alloc_ids:='{}';
  for a in select value from jsonb_array_elements(w->'allocations') loop
   if jsonb_typeof(a) is distinct from 'object' or not(a ?& array['client_id','basis_points'])
     or a-array['client_id','basis_points']<>'{}'::jsonb
     or jsonb_typeof(a->'client_id') is distinct from 'string'
     or jsonb_typeof(a->'basis_points') is distinct from 'number'
     or coalesce(a->>'basis_points','') !~ '^[0-9]{1,5}$'
     or (a->>'basis_points')::integer not between 1 and 10000
     or a->>'client_id'=any(alloc_ids)
     or not exists(select 1 from jsonb_array_elements(current->'companies') x where x->>'client_id'=a->>'client_id') then
    raise exception 'organization_invalid_allocation' using errcode='22023';
   end if;
   alloc_ids:=array_append(alloc_ids,a->>'client_id'); allocated:=allocated+(a->>'basis_points')::integer;
  end loop;
  if allocated>10000 then raise exception 'organization_invalid_allocation' using errcode='22023'; end if;
 end loop;
 for c in select value from jsonb_array_elements(p_snapshot->'companies') loop
  if jsonb_typeof(c) is distinct from 'object' or not(c ?& array['client_id','kind','planned_work_count'])
    or c-array['client_id','kind','planned_work_count']<>'{}'::jsonb
    or jsonb_typeof(c->'client_id') is distinct from 'string'
    or coalesce(c->>'kind','') not in ('external','internal')
    or (p_snapshot->>'model'='network' and c->>'kind'<>'internal')
    or (c->'planned_work_count'<>'null'::jsonb and (jsonb_typeof(c->'planned_work_count')<>'number' or coalesce(c->>'planned_work_count','') !~ '^[0-9]{1,7}$' or (c->>'planned_work_count')::integer>1000000))
    or c->>'client_id'=any(company_ids)
    or not exists(select 1 from jsonb_array_elements(current->'companies') x where x->>'client_id'=c->>'client_id') then
   raise exception 'organization_invalid_company' using errcode='22023';
  end if;
  company_ids:=array_append(company_ids,c->>'client_id');
 end loop;
 insert into mugo_operations_private.month_revisions(organization_id,month,version,snapshot,scope_token,actor_id)
 values(p_org,p_month,p_version+1,p_snapshot,p_token,p_actor);
 return jsonb_build_object('organization_id',p_org,'month',p_month,'version',p_version+1);
end $$;
revoke all on function mugo_operations_private.save_config(uuid,uuid,date,bigint,text,jsonb) from public,anon,authenticated,service_role;
grant execute on function mugo_operations_private.save_config(uuid,uuid,date,bigint,text,jsonb) to service_role;
create function public.read_organization_operation_config(p_organization_id uuid,p_actor_id uuid,p_month date) returns jsonb
language sql stable security invoker set search_path='' as $$
 select mugo_operations_private.read_config(p_organization_id,p_actor_id,p_month)
$$;
create function public.save_organization_operation_config(p_organization_id uuid,p_actor_id uuid,p_month date,p_expected_version bigint,p_scope_token text,p_snapshot jsonb) returns jsonb
language sql security invoker set search_path='' as $$
 select mugo_operations_private.save_config(p_organization_id,p_actor_id,p_month,p_expected_version,p_scope_token,p_snapshot)
$$;
revoke all on function public.read_organization_operation_config(uuid,uuid,date),public.save_organization_operation_config(uuid,uuid,date,bigint,text,jsonb) from public,anon,authenticated,service_role;
grant execute on function public.read_organization_operation_config(uuid,uuid,date),public.save_organization_operation_config(uuid,uuid,date,bigint,text,jsonb) to service_role;
-- Managerial read: only portfolio aggregates; never expose individual assignments.
create function mugo_operations_private.summary(p_org uuid,p_actor uuid,p_month date) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare s jsonb; snap jsonb; r mugo_operations_private.month_revisions%rowtype;
begin
 perform public.read_organization_overview_scope(p_org,p_actor);
 s:=mugo_operations_private.scope(p_org);
 select * into r from mugo_operations_private.month_revisions where organization_id=p_org and month=p_month order by version desc limit 1;
 if r.version is null or r.scope_token<>md5(s::text) or r.snapshot->>'reviewed'<>'true' then
  return jsonb_build_object('reviewed',false,'model',null,'companies','[]'::jsonb);
 end if;
 snap:=r.snapshot;
 return jsonb_build_object('reviewed',true,'model',snap->'model','companies',coalesce((
 select jsonb_agg(jsonb_build_object('client_id',c->>'client_id',
  'planned_work_count',(select x->'planned_work_count' from jsonb_array_elements(snap->'companies') x where x->>'client_id'=c->>'client_id'),
  'dedication_bps',(select coalesce(sum((a->>'basis_points')::bigint),0) from jsonb_array_elements(snap->'workers') w cross join lateral jsonb_array_elements(w->'allocations') a where a->>'client_id'=c->>'client_id'),
  'weekly_capacity_by_department',coalesce((
    select jsonb_object_agg(q.department,q.minutes)
    from (select w->>'department' department,case when bool_and(w->'weekly_minutes'<>'null'::jsonb)
      then round(sum((w->>'weekly_minutes')::numeric*(a->>'basis_points')::numeric/10000),2) else null end minutes
      from jsonb_array_elements(snap->'workers') w cross join lateral jsonb_array_elements(w->'allocations') a
      where a->>'client_id'=c->>'client_id' group by w->>'department') q
  ),'{}'::jsonb)) order by c->>'client_id')
 from jsonb_array_elements(s->'companies') c
 ),'[]'::jsonb));
end $$;
revoke all on function mugo_operations_private.summary(uuid,uuid,date) from public,anon,authenticated,service_role;
grant execute on function mugo_operations_private.summary(uuid,uuid,date) to service_role;

-- Keep existing facts and signature; finance observation in this executive
-- surface is disabled even if a legacy caller sends true.
alter function public.read_organization_executive(uuid,uuid,date,boolean) rename to read_organization_executive_facts;
create function public.read_organization_executive(p_organization_id uuid,p_actor_id uuid,p_month date,p_include_media boolean default false)
returns jsonb language sql stable security invoker set search_path='' as $$
 select public.read_organization_executive_facts(p_organization_id,p_actor_id,p_month,false)
 ||jsonb_build_object('operations',mugo_operations_private.summary(p_organization_id,p_actor_id,p_month))
$$;
revoke all on function public.read_organization_executive(uuid,uuid,date,boolean) from public,anon,authenticated,service_role;
grant execute on function public.read_organization_executive(uuid,uuid,date,boolean) to service_role;
commit;
notify pgrst,'reload schema';
