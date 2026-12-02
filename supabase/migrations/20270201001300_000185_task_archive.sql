-- LOCAL: não aplicada. 000185; depende de 000178. Sem dependência de 182–184.
alter table public.clients add column task_archive_days integer not null default 7
  check (task_archive_days in (0, 7, 15, 30)); -- 0 = nunca
alter table public.studio_tasks add column archived_at timestamptz,
  add column archive_reopened_at timestamptz;
create index studio_tasks_completed_archive_idx on public.studio_tasks(client_id, completed_at, id)
  where status = 'completed';

-- A mesma definição alimenta quadro e arquivo. Nunca altera status nem entregáveis.
create view public.studio_task_board with (security_invoker = true) as
select t.*, (t.status = 'completed' and not exists (
  select 1 from public.studio_task_deliverable_versions v
  where v.client_id = t.client_id and v.task_id = t.id and v.status = 'pending'
) and (t.archived_at is not null or (c.task_archive_days > 0
  and coalesce(t.completed_at <= now() - make_interval(days => c.task_archive_days), false)))) as is_archived
from public.studio_tasks t join public.clients c on c.id = t.client_id;
revoke all on public.studio_task_board from public, anon, authenticated;
grant select on public.studio_task_board to service_role;

create function public.guard_studio_task_archive() returns trigger
language plpgsql set search_path = public, pg_temp as $$
begin
  if old.status = 'completed' and new.status = 'in_progress' then new.archive_reopened_at := now(); end if;
  if new.status = 'completed' then new.archive_reopened_at := null; end if;
  if new.status <> 'completed' then new.archived_at := null; end if;
  if new.archived_at is not null and new.archived_at is distinct from old.archived_at and exists (
    select 1 from public.studio_task_deliverable_versions v
    where v.client_id = new.client_id and v.task_id = new.id and v.status = 'pending'
  ) then raise exception 'REVIEW_PENDING'; end if;
  return new;
end $$;
create trigger studio_task_archive_guard before update on public.studio_tasks
  for each row execute function public.guard_studio_task_archive();
revoke all on function public.guard_studio_task_archive() from public, anon, authenticated;

create function public.archive_studio_task(p_client_id text, p_task_id uuid, p_actor_id uuid)
returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare v_task public.studio_tasks;
begin
  select * into v_task from public.studio_tasks where client_id = p_client_id and id = p_task_id for update;
  if not found then raise exception 'TASK_NOT_FOUND'; end if;
  if v_task.status <> 'completed' then raise exception 'STAGE_INVALID'; end if;
  if v_task.archived_at is null then
    update public.studio_tasks set archived_at = now() where client_id = p_client_id and id = p_task_id returning * into v_task;
    insert into public.studio_task_events(client_id, task_id, kind, internal, comment, actor_id, actor_side)
      values (p_client_id, p_task_id, 'comentario', true, 'Tarefa arquivada manualmente.', p_actor_id, 'mugo');
  end if;
  return to_jsonb(v_task);
end $$;
revoke all on function public.archive_studio_task(text,uuid,uuid) from public, anon, authenticated;
grant execute on function public.archive_studio_task(text,uuid,uuid) to service_role;
notify pgrst, 'reload schema';
