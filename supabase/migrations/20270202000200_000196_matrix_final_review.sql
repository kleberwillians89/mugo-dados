-- Additive, not applied remotely. Matrix planning approvals are independent of post approvals.
-- Existing internal approvals remain legacy 'aprovada'; only explicit handoff puts them in final review.
alter table public.studio_content_matrices drop constraint studio_content_matrices_approval_status_check,
  add constraint studio_content_matrices_approval_status_check check (approval_status in
    ('rascunho','em_revisao','aprovada','ajuste_solicitado','em_aprovacao_final','aprovada_final'));
alter table public.studio_matrix_approval_events drop constraint studio_matrix_approval_events_action_check,
  add constraint studio_matrix_approval_events_action_check check (action in
    ('enviada','comentario','aprovada','ajuste_solicitado','enviada_final','aprovada_final','ajuste_final_solicitado'));

-- One transaction for stage, exact version and history. Invoker + service role only.
create function public.transition_matrix_review(
  p_client_id text, p_matrix_id uuid, p_expected_status text, p_expected_version integer,
  p_action text, p_actor_id uuid, p_actor_name text, p_comment text
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare
  m public.studio_content_matrices%rowtype;
  o public.studio_matrix_opportunities%rowtype;
  snap jsonb; original jsonb; current_plan jsonb; current_op jsonb; previous_op jsonb;
  ops jsonb := '[]'::jsonb;
  keys text[] := array['platform','pillar','week','weekday','format','title','hook','angle','caption_draft','rationale','script','visual_idea','id','status'];
  destination text; event_action text; next_version integer;
begin
  select * into m from public.studio_content_matrices
    where client_id=p_client_id and id=p_matrix_id for update;
  if not found then raise exception 'MATRIX_NOT_FOUND'; end if;
  if m.status <> 'ativa' or m.approval_status <> p_expected_status or m.approval_version <> p_expected_version then
    raise exception 'MATRIX_REVIEW_CHANGED';
  end if;
  next_version := m.approval_version;
  case p_action
    when 'submit' then
      if m.approval_status not in ('rascunho','ajuste_solicitado') then raise exception 'MATRIX_NOT_IN_REVIEW'; end if;
      destination := 'em_revisao'; event_action := 'enviada'; next_version := next_version+1;
    when 'internal_approve' then
      if m.approval_status <> 'em_revisao' then raise exception 'MATRIX_NOT_IN_REVIEW'; end if;
      destination := 'em_aprovacao_final'; event_action := 'aprovada';
    when 'internal_changes' then
      if m.approval_status <> 'em_revisao' then raise exception 'MATRIX_NOT_IN_REVIEW'; end if;
      destination := 'ajuste_solicitado'; event_action := 'ajuste_solicitado';
    when 'forward_final' then
      if m.approval_status <> 'aprovada' then raise exception 'MATRIX_NOT_IN_REVIEW'; end if;
      destination := 'em_aprovacao_final'; event_action := 'enviada_final';
    when 'final_approve' then
      if m.approval_status <> 'em_aprovacao_final' then raise exception 'MATRIX_NOT_IN_REVIEW'; end if;
      destination := 'aprovada_final'; event_action := 'aprovada_final';
    when 'final_changes' then
      if m.approval_status <> 'em_aprovacao_final' then raise exception 'MATRIX_NOT_IN_REVIEW'; end if;
      destination := 'ajuste_solicitado'; event_action := 'ajuste_final_solicitado';
    else raise exception 'ACTION_INVALID';
  end case;
  if p_action in ('internal_changes','final_changes') and nullif(trim(coalesce(p_comment,'')),'') is null then
    raise exception 'COMMENT_REQUIRED';
  end if;
  if p_action <> 'submit' then
    select snapshot into original from public.studio_matrix_approval_events
      where client_id=p_client_id and matrix_id=p_matrix_id and version=next_version and action='enviada'
      order by created_at desc,id desc limit 1;
    if original is null or jsonb_typeof(original->'opportunities') is distinct from 'array' then
      raise exception 'MATRIX_REVIEW_CHANGED';
    end if;
    if p_action in ('forward_final','final_approve','final_changes') and not exists (
      select 1 from public.studio_matrix_approval_events where client_id=p_client_id and matrix_id=p_matrix_id
        and version=next_version and action='aprovada'
    ) then raise exception 'MATRIX_REVIEW_CHANGED'; end if;
  end if;
  select jsonb_object_agg(k, to_jsonb(m)->k) into current_plan from unnest(
    array['id','week_start','weeks','platforms','pillars','focus','brief_id','summary']) as k;
  if original is not null and original->'matrix' is distinct from current_plan then
    raise exception 'MATRIX_REVIEW_CHANGED';
  end if;
  for o in select * from public.studio_matrix_opportunities
      where client_id=p_client_id and matrix_id=p_matrix_id order by week,platform,position,id for share loop
    select jsonb_object_agg(k,to_jsonb(o)->k) into current_op from unnest(keys) as k;
    if original is not null then
      select value into previous_op from jsonb_array_elements(original->'opportunities') where value->>'id'=o.id::text;
      if previous_op is null or (previous_op is distinct from current_op and not coalesce((
        o.calendar_item_id is not null and o.status='exportada' and previous_op->>'status' in ('sugerida','selecionada')
        and (previous_op-'status')=(current_op-'status')
      ),false)) then raise exception 'MATRIX_REVIEW_CHANGED'; end if;
    end if;
    ops := ops || jsonb_build_array(current_op);
  end loop;
  if not exists(select 1 from jsonb_array_elements(ops) where value->>'status'<>'descartada') then
    raise exception 'MATRIX_NOTHING_SELECTED';
  end if;
  if original is not null and jsonb_array_length(original->'opportunities') <> jsonb_array_length(ops) then
    raise exception 'MATRIX_REVIEW_CHANGED';
  end if;
  snap := jsonb_build_object('matrix',current_plan,'opportunities',ops);
  update public.studio_content_matrices set approval_status=destination,approval_version=next_version,updated_at=now()
    where client_id=p_client_id and id=p_matrix_id returning * into m;
  insert into public.studio_matrix_approval_events(client_id,matrix_id,version,action,snapshot,comment,actor_id,actor_name)
    values(p_client_id,p_matrix_id,next_version,event_action,case when p_action='submit' then snap else null end,
      nullif(left(trim(coalesce(p_comment,'')),2000),''),p_actor_id,nullif(left(coalesce(p_actor_name,''),120),''));
  return to_jsonb(m);
end $$;
revoke all on function public.transition_matrix_review(text,uuid,text,integer,text,uuid,text,text) from public,anon,authenticated;
grant execute on function public.transition_matrix_review(text,uuid,text,integer,text,uuid,text,text) to service_role;
notify pgrst,'reload schema';
