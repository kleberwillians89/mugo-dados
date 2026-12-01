-- Requisito e associação explícita são confirmados juntos; o UUID fornecido
-- pelo cliente identifica o mesmo pedido em tentativas repetidas.
create function public.assign_task_deliverable_content(
  p_client_id text, p_task_id uuid, p_requirement_id uuid, p_link_id uuid,
  p_title text, p_approval_required boolean, p_content_role text, p_actor_id uuid
) returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare v_requirement public.studio_task_deliverable_requirements;
declare v_existing_role text;
begin
  perform 1 from public.studio_tasks where client_id = p_client_id and id = p_task_id for update;
  if not found then raise exception 'TASK_NOT_FOUND'; end if;
  if p_content_role not in ('final', 'intermediate') or length(trim(coalesce(p_title, ''))) not between 1 and 200 then
    raise exception 'DELIVERABLE_INVALID';
  end if;
  if not exists (select 1 from public.task_work_links where client_id = p_client_id and task_id = p_task_id
    and id = p_link_id and link_status = 'linked') then raise exception 'WORK_LINK_NOT_FOUND'; end if;
  insert into public.studio_task_deliverable_requirements(id,client_id,task_id,title,approval_required,created_by)
    values (p_requirement_id,p_client_id,p_task_id,trim(p_title),p_approval_required,p_actor_id)
    on conflict (id) do nothing;
  select * into v_requirement from public.studio_task_deliverable_requirements
    where id = p_requirement_id and client_id = p_client_id and task_id = p_task_id;
  if not found then raise exception 'DELIVERABLE_NOT_FOUND'; end if;
  if v_requirement.title <> trim(p_title) or v_requirement.approval_required is distinct from p_approval_required then
    raise exception 'DELIVERABLE_CONFLICT';
  end if;
  insert into public.studio_task_deliverable_content(client_id,task_id,requirement_id,link_id,content_role)
    values (p_client_id,p_task_id,p_requirement_id,p_link_id,p_content_role)
    on conflict (requirement_id,link_id) do nothing;
  select content_role into v_existing_role from public.studio_task_deliverable_content
    where requirement_id = p_requirement_id and link_id = p_link_id and client_id = p_client_id and task_id = p_task_id;
  if v_existing_role is distinct from p_content_role then raise exception 'DELIVERABLE_CONFLICT'; end if;
  return to_jsonb(v_requirement);
end $$;
revoke all on function public.assign_task_deliverable_content(text,uuid,uuid,uuid,text,boolean,text,uuid) from public, anon, authenticated;
grant execute on function public.assign_task_deliverable_content(text,uuid,uuid,uuid,text,boolean,text,uuid) to service_role;

create function public.set_task_requirement_completion(
  p_client_id text, p_task_id uuid, p_requirement_id uuid, p_completed boolean, p_actor_id uuid
) returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare v_requirement public.studio_task_deliverable_requirements;
declare v_version public.studio_task_deliverable_versions;
begin
  perform 1 from public.studio_tasks where client_id = p_client_id and id = p_task_id for update;
  if not found then raise exception 'TASK_NOT_FOUND'; end if;
  select * into v_requirement from public.studio_task_deliverable_requirements
    where client_id = p_client_id and task_id = p_task_id and id = p_requirement_id for update;
  if not found then raise exception 'DELIVERABLE_NOT_FOUND'; end if;
  if p_completed and not exists(select 1 from public.studio_task_deliverable_content
    where client_id = p_client_id and task_id = p_task_id and requirement_id = p_requirement_id and content_role = 'final') then
    raise exception 'DELIVERABLE_FINAL_CONTENT_REQUIRED';
  end if;
  if p_completed and v_requirement.approval_required then
    select * into v_version from public.studio_task_deliverable_versions
      where client_id = p_client_id and task_id = p_task_id and requirement_id = p_requirement_id
        and exists (select 1 from public.studio_task_deliverable_content c
          where c.requirement_id = p_requirement_id and c.link_id = studio_task_deliverable_versions.link_id and c.content_role = 'final')
      order by version desc limit 1;
    if not found or v_version.status <> 'approved' then raise exception 'DELIVERABLE_APPROVAL_REQUIRED'; end if;
  end if;
  update public.studio_task_deliverable_requirements set
    completed_at = case when p_completed then coalesce(completed_at, now()) else null end,
    completed_by = case when p_completed then p_actor_id else null end,
    completed_version_id = case when p_completed and approval_required then v_version.id else null end
    where client_id = p_client_id and task_id = p_task_id and id = p_requirement_id returning * into v_requirement;
  return to_jsonb(v_requirement);
end $$;
revoke all on function public.set_task_requirement_completion(text,uuid,uuid,boolean,uuid) from public, anon, authenticated;
grant execute on function public.set_task_requirement_completion(text,uuid,uuid,boolean,uuid) to service_role;
notify pgrst, 'reload schema';
