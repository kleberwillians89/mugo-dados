-- Os vínculos de produção existentes não são classificados automaticamente.
-- Uma tarefa legada sem requisitos explícitos mantém o comportamento anterior.
create table public.studio_task_deliverable_requirements (
  id uuid primary key default gen_random_uuid(),
  client_id text not null,
  task_id uuid not null,
  title text not null check (length(trim(title)) between 1 and 200),
  approval_required boolean not null default false,
  completed_at timestamptz,
  completed_by uuid,
  completed_version_id uuid,
  created_by uuid,
  created_at timestamptz not null default now(),
  unique (client_id, task_id, id),
  foreign key (client_id, task_id) references public.studio_tasks(client_id, id) on delete restrict
);
create index studio_task_deliverable_requirements_task_idx on public.studio_task_deliverable_requirements(client_id, task_id);

create unique index task_work_links_tenant_task_id_uidx on public.task_work_links(client_id, task_id, id);
create table public.studio_task_deliverable_content (
  client_id text not null,
  task_id uuid not null,
  requirement_id uuid not null,
  link_id uuid not null,
  content_role text not null check (content_role in ('final', 'intermediate')),
  primary key (requirement_id, link_id),
  foreign key (client_id, task_id, requirement_id)
    references public.studio_task_deliverable_requirements(client_id, task_id, id) on delete restrict,
  foreign key (client_id, task_id, link_id)
    references public.task_work_links(client_id, task_id, id) on delete restrict
);

create table public.studio_task_deliverable_versions (
  id uuid primary key default gen_random_uuid(),
  client_id text not null,
  task_id uuid not null,
  requirement_id uuid not null,
  link_id uuid not null,
  version integer not null check (version > 0),
  snapshot jsonb not null,
  status text not null default 'pending' check (status in ('pending', 'approved', 'changes_requested')),
  submitted_by uuid not null,
  submitted_at timestamptz not null default now(),
  decided_by uuid,
  decided_at timestamptz,
  decision_comment text,
  unique (requirement_id, version),
  unique (requirement_id, id),
  foreign key (client_id, task_id, requirement_id)
    references public.studio_task_deliverable_requirements(client_id, task_id, id) on delete restrict,
  foreign key (requirement_id, link_id) references public.studio_task_deliverable_content(requirement_id, link_id) on delete restrict
);
alter table public.studio_task_deliverable_requirements add constraint studio_requirement_completed_version_fk
  foreign key (id, completed_version_id) references public.studio_task_deliverable_versions(requirement_id, id) on delete restrict;

alter table public.studio_task_deliverable_requirements enable row level security;
alter table public.studio_task_deliverable_content enable row level security;
alter table public.studio_task_deliverable_versions enable row level security;
revoke all on public.studio_task_deliverable_requirements, public.studio_task_deliverable_content,
  public.studio_task_deliverable_versions from public, anon, authenticated;
grant all on public.studio_task_deliverable_requirements, public.studio_task_deliverable_content,
  public.studio_task_deliverable_versions to service_role;

-- Toda alteração no conjunto explícito serializa com a conclusão da tarefa.
create function public.lock_studio_deliverable_task() returns trigger
language plpgsql security definer set search_path = public, pg_temp as $$
declare v_client text; v_task uuid; v_status text;
begin
  if tg_op = 'DELETE' then v_client := old.client_id; v_task := old.task_id;
  else v_client := new.client_id; v_task := new.task_id; end if;
  if tg_op = 'UPDATE' and (new.client_id, new.task_id) is distinct from (old.client_id, old.task_id) then
    raise exception 'DELIVERABLE_TASK_IMMUTABLE';
  end if;
  if tg_table_name = 'studio_task_deliverable_content' and tg_op = 'UPDATE' then
    if new.content_role is distinct from old.content_role and exists (
      select 1 from public.studio_task_deliverable_versions v
      where v.requirement_id = old.requirement_id and v.link_id = old.link_id
    ) then raise exception 'DELIVERABLE_REVIEWED_CONTENT_IMMUTABLE'; end if;
  end if;
  if tg_table_name = 'studio_task_deliverable_versions' then
    if tg_op = 'DELETE' then raise exception 'DELIVERABLE_HISTORY_IMMUTABLE'; end if;
    if tg_op = 'INSERT' and (new.status <> 'pending' or new.decided_by is not null or new.decided_at is not null) then
      raise exception 'DELIVERABLE_INITIAL_STATUS_INVALID';
    end if;
    if tg_op = 'UPDATE' and ((new.id, new.requirement_id, new.link_id, new.version, new.snapshot, new.submitted_by, new.submitted_at)
        is distinct from (old.id, old.requirement_id, old.link_id, old.version, old.snapshot, old.submitted_by, old.submitted_at)
        or old.status <> 'pending' or new.status not in ('approved', 'changes_requested')) then
      raise exception 'DELIVERABLE_VERSION_IMMUTABLE';
    end if;
    if tg_op = 'UPDATE' and (new.decided_by is null or new.decided_at is null or
      (new.status = 'changes_requested' and nullif(trim(coalesce(new.decision_comment, '')), '') is null)) then
      raise exception 'DELIVERABLE_DECISION_INVALID';
    end if;
    if tg_op = 'INSERT' and not exists (select 1 from public.studio_task_deliverable_content c
      where c.client_id = new.client_id and c.task_id = new.task_id and c.requirement_id = new.requirement_id
        and c.link_id = new.link_id) then
      raise exception 'DELIVERABLE_CONTENT_REQUIRED';
    end if;
  end if;
  select status into v_status from public.studio_tasks where client_id = v_client and id = v_task for update;
  if not found then raise exception 'TASK_NOT_FOUND'; end if;
  if v_status = 'completed' then raise exception 'TASK_ALREADY_COMPLETED'; end if;
  if tg_op = 'DELETE' then return old; end if;
  return new;
end $$;
create trigger studio_requirement_task_lock before insert or update or delete on public.studio_task_deliverable_requirements
  for each row execute function public.lock_studio_deliverable_task();
create trigger studio_content_task_lock before insert or update or delete on public.studio_task_deliverable_content
  for each row execute function public.lock_studio_deliverable_task();
create trigger studio_version_task_lock before insert or update or delete on public.studio_task_deliverable_versions
  for each row execute function public.lock_studio_deliverable_task();

create function public.guard_studio_task_requirements() returns trigger
language plpgsql security definer set search_path = public, pg_temp as $$
begin
  if new.status = 'completed' and old.status is distinct from 'completed' and exists (
    select 1 from public.studio_task_deliverable_requirements r
    where r.client_id = new.client_id and r.task_id = new.id and (
      r.completed_at is null or (r.approval_required and coalesce((
        select v.status = 'approved' and v.id = r.completed_version_id from public.studio_task_deliverable_versions v
        where v.client_id = r.client_id and v.task_id = r.task_id and v.requirement_id = r.id
          and exists (select 1 from public.studio_task_deliverable_content c where c.requirement_id = r.id and c.link_id = v.link_id and c.content_role = 'final')
        order by v.version desc limit 1
      ), false) = false)
    )
  ) then raise exception 'TASK_DELIVERABLES_INCOMPLETE'; end if;
  return new;
end $$;
create trigger studio_task_requirements_before_completion before update of status on public.studio_tasks
  for each row execute function public.guard_studio_task_requirements();
revoke all on function public.lock_studio_deliverable_task() from public, anon, authenticated;
revoke all on function public.guard_studio_task_requirements() from public, anon, authenticated;

create function public.studio_task_requirement_progress(p_client_id text, p_task_ids uuid[])
returns table(task_id uuid, total bigint, completed bigint)
language sql stable security definer set search_path = public, pg_temp as $$
  select r.task_id, count(*), count(*) filter (where r.completed_at is not null and (
    not r.approval_required or coalesce((select v.status = 'approved' and v.id = r.completed_version_id
      from public.studio_task_deliverable_versions v
      where v.client_id = r.client_id and v.task_id = r.task_id and v.requirement_id = r.id
        and exists (select 1 from public.studio_task_deliverable_content c where c.requirement_id = r.id and c.link_id = v.link_id and c.content_role = 'final')
      order by v.version desc limit 1), false)))
  from public.studio_task_deliverable_requirements r
  where r.client_id = p_client_id and r.task_id = any(p_task_ids)
  group by r.task_id;
$$;
revoke all on function public.studio_task_requirement_progress(text,uuid[]) from public, anon, authenticated;
grant execute on function public.studio_task_requirement_progress(text,uuid[]) to service_role;

notify pgrst, 'reload schema';
