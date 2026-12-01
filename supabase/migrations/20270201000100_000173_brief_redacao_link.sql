-- Criação e vínculo transacionais do documento de um encaminhamento do briefing.
-- A tarefa é criada pela rotina existente com origin_key idempotente antes desta operação.
create or replace function public.forward_brief_redacao_document(
  p_client_id text, p_brief_id uuid, p_task_id uuid, p_actor_id uuid,
  p_title text, p_content_html text, p_content_text text
) returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare
  v_brief public.studio_briefs;
  v_link public.task_work_links;
  v_document public.studio_documents;
  v_key text := 'brief-redacao:' || p_brief_id::text;
begin
  -- O lock serializa solicitações e retries que apontam para a mesma tarefa.
  perform 1 from public.studio_tasks where client_id = p_client_id and id = p_task_id for update;
  if not found then raise exception 'TASK_NOT_FOUND'; end if;
  select * into v_brief from public.studio_briefs
    where client_id = p_client_id and id = p_brief_id for update;
  if not found then raise exception 'BRIEF_NOT_FOUND'; end if;
  if v_brief.status = 'aguardando_equipe' then raise exception 'BRIEF_NOT_APPROVED'; end if;
  if not exists(select 1 from jsonb_array_elements(v_brief.tasks) entry where entry->>'task_id' = p_task_id::text) then
    raise exception 'BRIEF_TASK_MISMATCH';
  end if;
  select * into v_link from public.task_work_links
    where client_id = p_client_id and task_id = p_task_id and module = 'redacao' and operation_key = v_key;
  if found then
    if v_link.link_status <> 'linked' or v_link.brief_id is distinct from p_brief_id then raise exception 'WORK_IN_PROGRESS'; end if;
    select * into v_document from public.studio_documents where client_id = p_client_id and id = v_link.record_id::uuid;
    if not found then raise exception 'WORK_LINK_FAILED'; end if;
  else
    insert into public.studio_documents(client_id, title, kind, content_html, content_text, created_by, updated_by)
      values (p_client_id, left(p_title, 200), 'livre', p_content_html, p_content_text, p_actor_id, p_actor_id)
      returning * into v_document;
    insert into public.task_work_links(client_id, task_id, brief_id, deliverable, module, record_id,
      operation_key, link_status, created_by)
      values (p_client_id, p_task_id, p_brief_id, 'Briefing para Redação', 'redacao', v_document.id::text,
        v_key, 'linked', p_actor_id);
  end if;
  update public.studio_briefs set destinations = coalesce(destinations, '{}'::jsonb) || jsonb_build_object(
    'redacao', jsonb_build_object('status', 'feito', 'detail', 'Documento vinculado à tarefa na Redação.',
      'ref', jsonb_build_object('document_id', v_document.id, 'task_id', p_task_id), 'at', now())),
    status = 'distribuido', updated_at = now()
  where client_id = p_client_id and id = p_brief_id returning * into v_brief;
  return jsonb_build_object('brief', to_jsonb(v_brief), 'document_id', v_document.id, 'task_id', p_task_id);
end $$;

revoke all on function public.forward_brief_redacao_document(text,uuid,uuid,uuid,text,text,text) from public, anon, authenticated;
grant execute on function public.forward_brief_redacao_document(text,uuid,uuid,uuid,text,text,text) to service_role;
notify pgrst, 'reload schema';
