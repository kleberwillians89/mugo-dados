-- A versão revista é imutável; decisão, progresso e movimentação são atômicos.
create function public.redacao_review_is_current(p_snapshot jsonb, p_client_id text)
returns boolean language sql stable security definer set search_path = public, pg_temp as $$
  select case when p_snapshot ? 'document_id' then exists (
    select 1 from public.studio_documents d where d.client_id = p_client_id
      and d.id::text = p_snapshot->>'document_id' and d.status = 'rascunho'
      and d.title = p_snapshot->>'title' and d.content_html = p_snapshot->>'content_html'
      and d.content_text = p_snapshot->>'content_text'
  ) else true end;
$$;

create or replace function public.set_task_requirement_completion(
  p_client_id text, p_task_id uuid, p_requirement_id uuid, p_completed boolean, p_actor_id uuid
) returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare v_requirement public.studio_task_deliverable_requirements;
declare v_version public.studio_task_deliverable_versions;
begin
  perform 1 from public.studio_tasks where client_id=p_client_id and id=p_task_id for update;
  if not found then raise exception 'TASK_NOT_FOUND'; end if;
  select * into v_requirement from public.studio_task_deliverable_requirements
    where client_id=p_client_id and task_id=p_task_id and id=p_requirement_id for update;
  if not found then raise exception 'DELIVERABLE_NOT_FOUND'; end if;
  if p_completed and not exists(select 1 from public.studio_task_deliverable_content where client_id=p_client_id
    and task_id=p_task_id and requirement_id=p_requirement_id and content_role='final') then
    raise exception 'DELIVERABLE_FINAL_CONTENT_REQUIRED';
  end if;
  if p_completed and v_requirement.approval_required then
    select v.* into v_version from public.studio_task_deliverable_versions v
      join public.studio_task_deliverable_content c on c.requirement_id=v.requirement_id and c.link_id=v.link_id and c.content_role='final'
      where v.client_id=p_client_id and v.task_id=p_task_id and v.requirement_id=p_requirement_id order by v.version desc limit 1;
    if not found or v_version.status <> 'approved' or not public.redacao_review_is_current(v_version.snapshot,p_client_id) then
      raise exception 'DELIVERABLE_APPROVAL_REQUIRED';
    end if;
  end if;
  update public.studio_task_deliverable_requirements set
    completed_at=case when p_completed then coalesce(completed_at,now()) else null end,
    completed_by=case when p_completed then p_actor_id else null end,
    completed_version_id=case when p_completed and approval_required then v_version.id else null end
    where client_id=p_client_id and task_id=p_task_id and id=p_requirement_id returning * into v_requirement;
  return to_jsonb(v_requirement);
end $$;

create or replace function public.guard_studio_task_requirements() returns trigger
language plpgsql security definer set search_path = public, pg_temp as $$
begin
  if old.status = 'internal_review' and new.status in ('client_review','completed') and exists (
    select 1 from public.studio_task_deliverable_versions v
    where v.client_id = old.client_id and v.task_id = old.id and v.status = 'pending'
  ) then raise exception 'REVIEW_PENDING'; end if;
  if new.status = 'completed' and old.status is distinct from 'completed' and exists (
    select 1 from public.studio_task_deliverable_requirements r
    where r.client_id = new.client_id and r.task_id = new.id and (
      r.completed_at is null or (r.approval_required and coalesce((
        select v.status = 'approved' and v.id = r.completed_version_id and public.redacao_review_is_current(v.snapshot, r.client_id)
        from public.studio_task_deliverable_versions v
        where v.client_id = r.client_id and v.task_id = r.task_id and v.requirement_id = r.id
          and exists(select 1 from public.studio_task_deliverable_content c where c.requirement_id=r.id and c.link_id=v.link_id and c.content_role='final')
        order by v.version desc limit 1), false) = false)
    )
  ) then raise exception 'TASK_DELIVERABLES_INCOMPLETE'; end if;
  return new;
end $$;

-- Se um documento final aprovado muda, a aprovação continua no histórico,
-- mas deixa de satisfazer o requisito e a tarefa retorna à produção quando necessário.
create function public.invalidate_redacao_review_on_edit() returns trigger
language plpgsql security definer set search_path = public, pg_temp as $$
declare v_task record;
begin
  if (new.title,new.content_html,new.content_text,new.status) is not distinct from
     (old.title,old.content_html,old.content_text,old.status) then return new; end if;
  for v_task in
    select distinct t.id,t.client_id from public.studio_tasks t
    join public.studio_task_deliverable_requirements r on r.client_id=t.client_id and r.task_id=t.id
    join public.studio_task_deliverable_versions v on v.id=r.completed_version_id and v.requirement_id=r.id
    where t.client_id=old.client_id and v.snapshot->>'document_id'=old.id::text order by t.id
  loop
    perform 1 from public.studio_tasks where client_id=v_task.client_id and id=v_task.id for update;
    update public.studio_tasks set status='in_progress',completed_at=null,approved_at=null,updated_at=now()
      where client_id=v_task.client_id and id=v_task.id and status in ('completed','client_review');
    if found then
      insert into public.studio_task_events(client_id,task_id,kind,internal,comment,actor_id,actor_name,actor_side,created_at)
        values(v_task.client_id,v_task.id,'reaberto',true,'Documento aprovado alterado; nova revisão necessária.',new.updated_by,'Redação','mugo',now());
    end if;
    update public.studio_task_deliverable_requirements r set completed_at=null,completed_by=null,completed_version_id=null
      from public.studio_task_deliverable_versions v
      where r.client_id=v_task.client_id and r.task_id=v_task.id and v.id=r.completed_version_id
        and v.snapshot->>'document_id'=old.id::text;
  end loop;
  return new;
end $$;
create trigger studio_document_invalidate_review before update of title,content_html,content_text,status on public.studio_documents
  for each row execute function public.invalidate_redacao_review_on_edit();

create function public.decide_redacao_deliverable_review(
  p_client_id text, p_task_id uuid, p_version_id uuid, p_decision text,
  p_comment text, p_actor_id uuid, p_actor_name text
) returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare
  v_task public.studio_tasks;
  v_version public.studio_task_deliverable_versions;
  v_role text;
  v_remaining boolean;
  v_result jsonb;
  v_now timestamptz := now();
begin
  if p_decision not in ('approved','changes_requested') or p_actor_id is null then raise exception 'REVIEW_DECISION_INVALID'; end if;
  if p_decision = 'changes_requested' and nullif(trim(coalesce(p_comment,'')),'') is null then raise exception 'COMMENT_REQUIRED'; end if;
  select * into v_task from public.studio_tasks where client_id=p_client_id and id=p_task_id for update;
  if not found then raise exception 'TASK_NOT_FOUND'; end if;
  select * into v_version from public.studio_task_deliverable_versions
    where client_id=p_client_id and task_id=p_task_id and id=p_version_id for update;
  if not found then raise exception 'REVIEW_NOT_FOUND'; end if;
  if v_version.status <> 'pending' then
    if v_version.status = p_decision and v_version.decided_by = p_actor_id
      and v_version.decision_comment is not distinct from nullif(left(trim(coalesce(p_comment,'')),1000),'') then
      return to_jsonb(v_version);
    end if;
    raise exception 'REVIEW_ALREADY_DECIDED';
  end if;
  if p_decision = 'approved' and not public.redacao_review_is_current(v_version.snapshot,p_client_id) then raise exception 'DOCUMENT_CHANGED'; end if;
  select content_role into v_role from public.studio_task_deliverable_content
    where client_id=p_client_id and task_id=p_task_id and requirement_id=v_version.requirement_id and link_id=v_version.link_id;
  if not found then raise exception 'DELIVERABLE_CONTENT_REQUIRED'; end if;
  update public.studio_task_deliverable_versions set status=p_decision, decided_by=p_actor_id,
    decided_at=v_now, decision_comment=nullif(left(trim(coalesce(p_comment,'')),1000),'')
    where id=p_version_id returning * into v_version;
  if p_decision = 'approved' and v_role = 'final' then
    update public.studio_task_deliverable_requirements set completed_at=v_now,completed_by=p_actor_id,completed_version_id=p_version_id
      where client_id=p_client_id and task_id=p_task_id and id=v_version.requirement_id;
  elsif p_decision = 'changes_requested' and v_role = 'final' then
    update public.studio_task_deliverable_requirements set completed_at=null,completed_by=null,completed_version_id=null
      where client_id=p_client_id and task_id=p_task_id and id=v_version.requirement_id;
  end if;
  if p_decision = 'changes_requested' and v_task.status = 'internal_review' then
    v_result := public.apply_studio_task_decision(p_client_id,p_task_id,'internal_review','internal_changes',p_comment,p_actor_id,p_actor_name,'mugo',true);
  elsif p_decision = 'approved' and v_task.status = 'internal_review' and not exists (
    select 1 from public.studio_task_deliverable_versions v where v.client_id=p_client_id and v.task_id=p_task_id and v.status='pending'
  ) then
    select exists(select 1 from public.studio_task_deliverable_requirements r where r.client_id=p_client_id and r.task_id=p_task_id
      and (r.completed_at is null or (r.approval_required and coalesce((select v.status='approved' and v.id=r.completed_version_id
        and public.redacao_review_is_current(v.snapshot,p_client_id) from public.studio_task_deliverable_versions v
        join public.studio_task_deliverable_content c on c.requirement_id=v.requirement_id and c.link_id=v.link_id and c.content_role='final'
        where v.client_id=p_client_id and v.task_id=p_task_id and v.requirement_id=r.id order by v.version desc limit 1),false)=false))) into v_remaining;
    if not v_remaining then
      v_result := public.apply_studio_task_decision(p_client_id,p_task_id,'internal_review','internal_approve',p_comment,p_actor_id,p_actor_name,'mugo',true);
    else
      update public.studio_tasks set status='in_progress',updated_at=v_now,completed_at=null where client_id=p_client_id and id=p_task_id;
      insert into public.studio_task_events(client_id,task_id,kind,internal,comment,actor_id,actor_name,actor_side,created_at)
        values(p_client_id,p_task_id,'aprovado_interno',true,nullif(left(trim(coalesce(p_comment,'')),1000),''),p_actor_id,left(p_actor_name,120),'mugo',v_now);
    end if;
  end if;
  return to_jsonb(v_version);
end $$;
revoke all on function public.redacao_review_is_current(jsonb,text) from public, anon, authenticated;
revoke all on function public.set_task_requirement_completion(text,uuid,uuid,boolean,uuid) from public, anon, authenticated;
revoke all on function public.invalidate_redacao_review_on_edit() from public, anon, authenticated;
revoke all on function public.decide_redacao_deliverable_review(text,uuid,uuid,text,text,uuid,text) from public, anon, authenticated;
grant execute on function public.redacao_review_is_current(jsonb,text) to service_role;
grant execute on function public.set_task_requirement_completion(text,uuid,uuid,boolean,uuid) to service_role;
grant execute on function public.decide_redacao_deliverable_review(text,uuid,uuid,text,text,uuid,text) to service_role;
notify pgrst, 'reload schema';
