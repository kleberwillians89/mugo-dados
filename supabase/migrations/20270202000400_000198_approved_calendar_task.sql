-- Preserve individual final decisions in the ordinary Kanban, even when
-- a post never needed an adjustment. The existing unique link is canonical.
create function public.ensure_approved_calendar_task(p_client_id text,p_item_id uuid,
  p_actor_name text default null,p_by_client boolean default false)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare
  i public.studio_calendar_items%rowtype;
  t public.studio_tasks%rowtype;
begin
  select * into i from public.studio_calendar_items
    where client_id=p_client_id and id=p_item_id and deleted_at is null for update;
  if not found or i.status<>'aprovado' or i.reviewed_at is null then
    return jsonb_build_object('created',false);
  end if;
  -- Do not revive a cancelled/archived task or duplicate an adjustment.
  if exists(select 1 from public.studio_tasks where client_id=p_client_id and calendar_item_id=i.id) then
    return jsonb_build_object('created',false);
  end if;
  insert into public.studio_tasks(client_id,title,status,category,visible_to_client,
    needs_client_approval,calendar_item_id,due_date,approval_round,origin_key,
    completed_at,approved_at,created_at,updated_at)
  values(p_client_id,left(coalesce(nullif(trim(i.title),''),'Post sem título') ||
      coalesce(' ('||to_char(i.scheduled_at at time zone 'America/Sao_Paulo','DD/MM')||')',''),200),
    'completed','Calendário',false,true,i.id,
    (i.scheduled_at at time zone 'America/Sao_Paulo')::date,1,'calendar:'||i.id::text,
    i.reviewed_at,i.reviewed_at,i.reviewed_at,now())
  on conflict do nothing returning * into t;
  if t.id is null then return jsonb_build_object('created',false); end if;
  insert into public.studio_task_events(client_id,task_id,kind,internal,comment,actor_name,actor_side,created_at)
  values(p_client_id,t.id,case when p_by_client then 'aprovado_cliente' else 'aprovado_interno' end,
    not p_by_client,'Aprovação registrada no Calendário.',
    left(coalesce(nullif(p_actor_name,''),'Calendário'),120),
    case when p_by_client then 'cliente' else 'mugo' end,i.reviewed_at);
  return jsonb_build_object('created',true,'task_id',t.id);
end $$;
revoke all on function public.ensure_approved_calendar_task(text,uuid,text,boolean) from public,anon,authenticated;
grant execute on function public.ensure_approved_calendar_task(text,uuid,text,boolean) to service_role;

create or replace function public.process_calendar_task_sync(p_outbox_id uuid)
returns jsonb language plpgsql security definer set search_path = public as $$
declare
  v_job public.studio_task_sync_outbox;
  v_task public.studio_tasks;
  v_item_id uuid;
  v_target text;
  v_kind text;
  v_result text := 'unchanged';
  v_now timestamptz := now();
begin
  select * into v_job from public.studio_task_sync_outbox where id = p_outbox_id for update;
  if not found or v_job.kind <> 'calendar_sync' then raise exception 'TASK_SYNC_NOT_FOUND'; end if;
  if v_job.status = 'sent' then return to_jsonb(v_job); end if;
  v_item_id := (v_job.payload->>'item_id')::uuid;
  v_target := v_job.payload->>'target';
  if v_target not in ('changes', 'internal_review', 'client_review', 'completed', 'in_progress', 'cancelled') then
    raise exception 'TASK_SYNC_TARGET_INVALID';
  end if;

  select * into v_task from public.studio_tasks
   where client_id = v_job.client_id and calendar_item_id = v_item_id for update;
  if not found and v_target = 'completed' then
    -- Only a genuinely approved, non-deleted post may create a new card.
    -- Keep creation + event + outbox acknowledgement in this transaction.
    if (public.ensure_approved_calendar_task(v_job.client_id,v_item_id,
          v_job.payload->>'actor_name',coalesce((v_job.payload->>'by_client')::boolean,false))->>'created')::boolean then
      v_result := 'created';
    end if;
    select * into v_task from public.studio_tasks
      where client_id=v_job.client_id and calendar_item_id=v_item_id for update;
  end if;
  if v_task.id is null and v_target = 'changes' then
    begin
      insert into public.studio_tasks(client_id, title, status, category, notes, visible_to_client,
        needs_client_approval, calendar_item_id, due_date, approval_round, origin_key)
      values (v_job.client_id, left(v_job.payload->>'title', 200), 'changes', 'Calendário',
        nullif(left(v_job.payload->>'comment', 4000), ''), false, true, v_item_id,
        nullif(v_job.payload->>'due_date', '')::date, 1, 'calendar:' || v_item_id::text)
      returning * into v_task;
      v_result := 'created';
      insert into public.studio_task_events(client_id, task_id, kind, internal, comment, actor_name, actor_side, created_at)
      values (v_job.client_id, v_task.id,
        case when (v_job.payload->>'by_client')::boolean then 'ajuste_cliente' else 'ajuste_interno' end,
        not (v_job.payload->>'by_client')::boolean, nullif(left(v_job.payload->>'comment', 2000), ''),
        left(v_job.payload->>'actor_name', 120),
        case when (v_job.payload->>'by_client')::boolean then 'cliente' else 'mugo' end, v_now);
    exception when unique_violation then
      select * into v_task from public.studio_tasks
       where client_id = v_job.client_id and calendar_item_id = v_item_id for update;
    end;
  end if;

  if v_task.id is not null and v_task.status <> 'cancelled' and v_task.status <> v_target then
    update public.studio_tasks set status = v_target, updated_at = v_now,
      completed_at = case when v_target = 'completed' then v_now else null end,
      approved_at = case when v_target = 'completed' then v_now else approved_at end,
      approval_round = case when v_target = 'changes' then approval_round + 1 else approval_round end
    where id = v_task.id returning * into v_task;
    if v_result <> 'created' then v_result := 'updated'; end if;
    v_kind := case v_target
      when 'changes' then case when (v_job.payload->>'by_client')::boolean then 'ajuste_cliente' else 'ajuste_interno' end
      when 'internal_review' then 'enviado_interno'
      when 'client_review' then 'enviado_cliente'
      when 'completed' then case when (v_job.payload->>'by_client')::boolean then 'aprovado_cliente' else 'aprovado_interno' end
      when 'cancelled' then 'cancelado'
      else null end;
    if v_kind is not null then
      insert into public.studio_task_events(client_id, task_id, kind, internal, comment, actor_name, actor_side, created_at)
      values (v_job.client_id, v_task.id, v_kind, not (v_job.payload->>'by_client')::boolean,
        nullif(left(v_job.payload->>'comment', 2000), ''), left(v_job.payload->>'actor_name', 120),
        case when (v_job.payload->>'by_client')::boolean then 'cliente' else 'mugo' end, v_now);
    end if;
  end if;

  update public.studio_task_sync_outbox set task_id = v_task.id, status = 'sent', attempts = attempts + 1,
    last_error = null, sent_at = v_now, updated_at = v_now where id = v_job.id returning * into v_job;
  return to_jsonb(v_job) || jsonb_build_object('result', v_result);
end $$;

revoke all on function public.process_calendar_task_sync(uuid) from public,anon,authenticated;
grant execute on function public.process_calendar_task_sync(uuid) to service_role;

-- Repair recent, explicitly approved posts without a linked card. Preserve
-- actual approval timestamps so older items respect automatic archiving.
-- No guessed tasks, no published-only items, no deleted items, no rewriting
-- existing tasks or posts. This bounded repair is safe to run again.
do $$
declare i record;
begin
  for i in select p.client_id,p.id,p.reviewed_by
      from public.studio_calendar_items p
      where p.status='aprovado' and p.deleted_at is null
        and p.reviewed_at >= now()-interval '30 days'
        and not exists(select 1 from public.studio_tasks t
          where t.client_id=p.client_id and t.calendar_item_id=p.id)
      order by p.client_id,p.id
  loop
    perform public.ensure_approved_calendar_task(i.client_id,i.id,'Calendário',
      coalesce(i.reviewed_by like 'cliente:%',false));
  end loop;
end $$;
notify pgrst,'reload schema';
