-- LOCAL: NAO APLICADA. Versao Supabase 20270131000500; depende de 000170.
-- Uma tarefa pode possuir varios entregaveis. Cada vinculo registra sua propria
-- conclusao, sem concluir automaticamente a tarefa nem apagar versoes anteriores.

alter table public.task_work_links
  add column if not exists completed_at timestamptz,
  add column if not exists completed_by uuid,
  add column if not exists completion_note text
    check (completion_note is null or length(completion_note) <= 500);

create or replace function public.set_task_work_completion(
  p_client_id text, p_task_id uuid, p_link_id uuid, p_completed boolean,
  p_user_id uuid, p_note text default null
) returns jsonb language plpgsql security definer set search_path = public as $$
declare v_link public.task_work_links;
begin
  update public.task_work_links set
    completed_at = case when p_completed then coalesce(completed_at, now()) else null end,
    completed_by = case when p_completed then p_user_id else null end,
    completion_note = nullif(left(trim(coalesce(p_note, '')), 500), '')
  where id = p_link_id and client_id = p_client_id and task_id = p_task_id and link_status = 'linked'
  returning * into v_link;
  if not found then raise exception 'WORK_LINK_NOT_FOUND'; end if;
  return to_jsonb(v_link);
end $$;

revoke all on function public.set_task_work_completion(text,uuid,uuid,boolean,uuid,text) from public, anon, authenticated;
grant execute on function public.set_task_work_completion(text,uuid,uuid,boolean,uuid,text) to service_role;

notify pgrst, 'reload schema';
