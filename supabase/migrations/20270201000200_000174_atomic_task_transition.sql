-- Transição operacional e evento de histórico são uma única transação.
create or replace function public.transition_studio_task(
  p_client_id text, p_task_id uuid, p_expected_status text, p_target text,
  p_actor_id uuid, p_actor_name text, p_actor_side text, p_internal boolean
) returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare
  v_task public.studio_tasks;
  v_kind text;
  v_now timestamptz := now();
begin
  select * into v_task from public.studio_tasks
    where client_id = p_client_id and id = p_task_id for update;
  if not found then raise exception 'TASK_NOT_FOUND'; end if;
  if v_task.status <> p_expected_status then raise exception 'STAGE_INVALID'; end if;
  if not ((v_task.status = 'pending' and p_target in ('in_progress', 'cancelled'))
    or (v_task.status = 'in_progress' and p_target in ('pending', 'completed', 'cancelled'))
    or (v_task.status = 'changes' and p_target in ('in_progress', 'cancelled'))
    or (v_task.status = 'completed' and p_target = 'in_progress')
    or (v_task.status = 'cancelled' and p_target = 'pending')) then
    raise exception 'STAGE_INVALID';
  end if;
  v_kind := case when p_target = 'cancelled' then 'cancelado'
    when v_task.status in ('completed', 'cancelled') then 'reaberto' else 'movido_manual' end;
  update public.studio_tasks set status = p_target, updated_at = v_now,
    completed_at = case when p_target = 'completed' then v_now else null end,
    approved_at = case when p_target = 'completed' then null else approved_at end
    where client_id = p_client_id and id = p_task_id returning * into v_task;
  insert into public.studio_task_events(client_id, task_id, kind, internal, comment,
    actor_id, actor_name, actor_side, created_at)
    values (p_client_id, p_task_id, v_kind, p_internal, p_expected_status || ' → ' || p_target,
      p_actor_id, left(coalesce(p_actor_name, ''), 120), p_actor_side, v_now);
  return to_jsonb(v_task);
end $$;
revoke all on function public.transition_studio_task(text,uuid,text,text,uuid,text,text,boolean) from public, anon, authenticated;
grant execute on function public.transition_studio_task(text,uuid,text,text,uuid,text,text,boolean) to service_role;
notify pgrst, 'reload schema';
