-- Stage C1: tenant-local departments, retaining the agency's shared assignments.
-- Additive: preserve the original table and all its rows. Copy legacy assignments
-- to existing memberships; never infer a department for an unlinked/future tenant.
begin;
create table public.tenant_member_departments (
  client_id text not null,
  user_id uuid not null,
  department text not null check (char_length(department) between 1 and 60),
  updated_by uuid,
  updated_at timestamptz not null default now(),
  primary key (client_id,user_id,department),
  foreign key (user_id,client_id) references public.client_memberships(user_id,client_id) on delete cascade
);
alter table public.tenant_member_departments enable row level security;
revoke all on public.tenant_member_departments from public,anon,authenticated;
grant select,insert,delete on public.tenant_member_departments to service_role;
insert into public.tenant_member_departments(client_id,user_id,department,updated_by,updated_at)
select m.client_id,d.user_id,d.department,d.updated_by,d.updated_at
from public.member_departments d join public.client_memberships m on m.user_id=d.user_id;

-- Internal classification is conservative, including dormant internal accounts.
-- Only a current global Mugô administrator may modify the shared internal areas.
-- Local authorization by team.edit remains in the canonical API; the DB also
-- verifies membership, actor status and target classification before writing.
create function public.save_scoped_member_departments(
  p_client_id text,p_user_id uuid,p_departments text[],p_actor_id uuid
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  global_actor boolean;
  internal_target boolean;
  wanted text[];
begin
  if p_client_id is null or p_user_id is null or p_actor_id is null or p_departments is null then
    raise exception 'invalid_departments' using errcode='22023';
  end if;
  if cardinality(p_departments)>11 or exists (
    select 1 from unnest(p_departments) d
    where d is null or d not in ('Atendimento','CRM','Criação','Dados','Design','Desenvolvimento','Estratégia','Mídia','Operações','Redação','Social Media')
  ) then raise exception 'invalid_departments' using errcode='22023'; end if;
  select coalesce(array_agg(distinct d order by d),array[]::text[]) into wanted from unnest(p_departments) d;
  select exists(select 1 from public.platform_admins where user_id=p_actor_id and role='platform_admin')
    or exists(select 1 from public.client_memberships where user_id=p_actor_id and role='agency_admin' and coalesce(status,'active')='active')
    into global_actor;
  if not global_actor and not exists(select 1 from public.client_memberships
    where user_id=p_actor_id and client_id=p_client_id and coalesce(status,'active')='active') then
    raise exception 'department_actor_denied' using errcode='42501';
  end if;
  perform 1 from public.client_memberships where user_id=p_user_id and client_id=p_client_id;
  if not found then raise exception 'department_target_missing' using errcode='42501'; end if;
  select exists(select 1 from public.platform_admins where user_id=p_user_id and role='platform_admin')
    or exists(select 1 from public.client_memberships where user_id=p_user_id and role in ('agency_admin','platform_admin','account_manager'))
    into internal_target;
  if internal_target and not global_actor then raise exception 'department_target_denied' using errcode='42501'; end if;

  if internal_target then
    perform pg_advisory_xact_lock(hashtextextended('global-department:'||p_user_id::text,205));
    delete from public.member_departments where user_id=p_user_id;
    insert into public.member_departments(user_id,department,updated_by)
      select p_user_id,d,p_actor_id from unnest(wanted) d;
  else
    perform pg_advisory_xact_lock(hashtextextended('tenant-department:'||p_client_id||':'||p_user_id::text,205));
    delete from public.tenant_member_departments where client_id=p_client_id and user_id=p_user_id;
    insert into public.tenant_member_departments(client_id,user_id,department,updated_by)
      select p_client_id,p_user_id,d,p_actor_id from unnest(wanted) d;
  end if;
  return jsonb_build_object('departments',to_jsonb(wanted),'scope',case when internal_target then 'agency' else 'tenant' end);
end;
$$;
revoke all on function public.save_scoped_member_departments(text,uuid,text[],uuid) from public,anon,authenticated;
grant execute on function public.save_scoped_member_departments(text,uuid,text[],uuid) to service_role;
notify pgrst, 'reload schema';
commit;
