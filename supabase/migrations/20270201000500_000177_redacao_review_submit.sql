-- Submissão de uma versão salva. Nenhuma publicação ou disparo é autorizado.
create or replace function public.submit_redacao_deliverable_review(
  p_client_id text, p_task_id uuid, p_requirement_id uuid, p_link_id uuid, p_document_id uuid,
  p_version_id uuid, p_expected_updated_at timestamptz, p_actor_id uuid, p_actor_name text
) returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare
  v_task public.studio_tasks;
  v_document public.studio_documents;
  v_existing public.studio_task_deliverable_versions;
  v_version public.studio_task_deliverable_versions;
  v_result jsonb;
begin
  select * into v_task from public.studio_tasks where client_id = p_client_id and id = p_task_id for update;
  if not found then raise exception 'TASK_NOT_FOUND'; end if;
  select * into v_existing from public.studio_task_deliverable_versions where id = p_version_id;
  if found then
    if v_existing.client_id <> p_client_id or v_existing.task_id <> p_task_id
      or v_existing.requirement_id <> p_requirement_id or v_existing.link_id <> p_link_id
      or (v_existing.snapshot->>'document_id') is distinct from p_document_id::text then
      raise exception 'REVIEW_CONFLICT';
    end if;
    return to_jsonb(v_existing);
  end if;
  if v_task.status not in ('pending', 'in_progress', 'changes', 'internal_review') then raise exception 'STAGE_INVALID'; end if;
  if not exists (select 1 from public.studio_task_deliverable_content c
    join public.task_work_links l on l.id = c.link_id and l.client_id = c.client_id and l.task_id = c.task_id
    where c.client_id = p_client_id and c.task_id = p_task_id and c.requirement_id = p_requirement_id
      and c.link_id = p_link_id and l.module = 'redacao' and l.link_status = 'linked') then
    raise exception 'DELIVERABLE_CONTENT_REQUIRED';
  end if;
  select d.* into v_document from public.studio_documents d join public.task_work_links l
    on l.record_id = d.id::text and l.client_id = d.client_id
    where l.id = p_link_id and l.client_id = p_client_id and l.task_id = p_task_id and d.id = p_document_id and d.status = 'rascunho' for update of d;
  if not found then raise exception 'DOCUMENT_NOT_FOUND'; end if;
  if v_document.updated_at is distinct from p_expected_updated_at then raise exception 'DOCUMENT_CHANGED'; end if;
  if exists (select 1 from public.studio_task_deliverable_versions
    where client_id = p_client_id and task_id = p_task_id and requirement_id = p_requirement_id
      and link_id = p_link_id and status = 'pending') then raise exception 'REVIEW_PENDING'; end if;
  insert into public.studio_task_deliverable_versions(id,client_id,task_id,requirement_id,link_id,version,snapshot,submitted_by)
    values (p_version_id,p_client_id,p_task_id,p_requirement_id,p_link_id,
      (select coalesce(max(version),0)+1 from public.studio_task_deliverable_versions where requirement_id = p_requirement_id),
      jsonb_build_object('title',v_document.title,'content_html',v_document.content_html,'content_text',v_document.content_text,
        'document_id',v_document.id,'updated_at',v_document.updated_at),p_actor_id) returning * into v_version;
  if v_task.status <> 'internal_review' then
    v_result := public.apply_studio_task_decision(p_client_id,p_task_id,v_task.status,'submit',null,p_actor_id,
      left(coalesce(p_actor_name,''),120),'mugo',true);
  end if;
  return to_jsonb(v_version);
end $$;
revoke all on function public.submit_redacao_deliverable_review(text,uuid,uuid,uuid,uuid,uuid,timestamptz,uuid,text) from public, anon, authenticated;
grant execute on function public.submit_redacao_deliverable_review(text,uuid,uuid,uuid,uuid,uuid,timestamptz,uuid,text) to service_role;
notify pgrst, 'reload schema';
