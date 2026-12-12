-- Read-only Kanban planning evidence. No inferred labor hours, no individual rankings,
-- no new tracking or modification of task/approval flow.
begin;
create function public.read_organization_kanban_demand(p_organization_id uuid,p_actor_id uuid,p_month date)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare scope jsonb; result jsonb; start_at timestamptz; history_start timestamptz;
begin
 if p_month is null or extract(day from p_month)<>1 or p_month not between date '2000-01-01' and date '2100-12-01' then
  raise exception 'organization_invalid_month' using errcode='22023';
 end if;
 scope:=public.read_organization_overview_scope(p_organization_id,p_actor_id);
 start_at:=p_month::timestamp at time zone 'America/Sao_Paulo';
 history_start:=(p_month-interval '6 months') at time zone 'America/Sao_Paulo';
 with active as materialized (
  select c->>'client_id' client_id from jsonb_array_elements(scope->'clients') c where c->>'status'='active'
 ), selected_tasks as materialized (
  select t.id,t.client_id,t.status,t.due_date,t.completed_at,t.category,t.calendar_item_id,t.origin_key,
   case when cardinality(t.assignee_user_ids)=1 then t.assignee_user_ids[1]
        when cardinality(t.assignee_user_ids)=0 then t.assignee_user_id else null end sole_assignee,
   (t.calendar_item_id is not null or coalesce(t.origin_key,'') like 'calendar:%') calendar_linked
  from active a join public.studio_tasks t on t.client_id=a.client_id
  where t.status<>'cancelled' and ((t.due_date>=p_month and t.due_date<p_month+interval '1 month')
     or (t.status='completed' and t.completed_at>=history_start and t.completed_at<start_at))
 ), docs as (
  select t.id,t.client_id,case when count(distinct d.id)=1 then min(d.kind) end kind
  from selected_tasks t join public.task_work_links l on l.client_id=t.client_id and l.task_id=t.id and l.module='redacao'
  join public.studio_documents d on d.client_id=l.client_id and d.id::text=l.record_id
  group by t.id,t.client_id
 ), classified as materialized (
  select t.*,
  case lower(trim(t.category))
   when 'social media' then 'Social Media'
   when 'redação' then 'Redação'
   when 'redator' then case when d.kind is not null then 'Redação' end
   when 'atendimento' then 'Atendimento'
   when 'planejamento' then 'Planejamento'
   when 'produção' then 'Produção'
   when 'evento' then 'Produção'
   when 'eventos' then 'Produção'
   when 'mídia' then 'Mídia'
   when 'relacionamento' then 'Relacionamento'
   when 'calendário' then case when i.id is not null then 'Social Media' end
  end department,
  case
   when lower(trim(t.category)) in ('redação','redator') and not t.calendar_linked then
    case d.kind when 'roteiro' then 'Roteiro de vídeo' when 'livre' then 'Texto livre'
      when 'post' then 'Texto de post' when 'legenda' then 'Legenda' when 'artigo' then 'Artigo / blog'
      when 'email' then 'E-mail' when 'release' then 'Release' when 'campanha' then 'Texto de campanha' end
   when lower(trim(t.category)) in ('social media','calendário') then
    case i.format when 'reels' then 'Reels' when 'carrossel' then 'Carrossel' when 'imagem' then 'Post estático'
      when 'stories' then 'Story' when 'video' then 'Vídeo' end
  end work_type
  from selected_tasks t left join docs d on d.id=t.id and d.client_id=t.client_id
  left join public.studio_calendar_items i on i.id=t.calendar_item_id and i.client_id=t.client_id and i.deleted_at is null
 ), historical as materialized (
  select * from classified where status='completed' and completed_at>=history_start and completed_at<start_at
 ), event_windows as (
  -- Only a single unambiguous start and exit, no returns, no pause or reopening.
  select t.id,t.client_id,
   count(*) filter(where e.kind='movido_manual' and e.comment='pending → in_progress') starts,
   count(*) filter(where e.kind='enviado_interno' or (e.kind='movido_manual' and e.comment='in_progress → completed')) exits,
   count(*) filter(where e.kind in ('ajuste_interno','ajuste_cliente','reaberto','cancelado')
      or (e.kind='movido_manual' and coalesce(e.comment,'') not in ('pending → in_progress','in_progress → completed'))) ambiguous,
   min(e.created_at) filter(where e.kind='movido_manual' and e.comment='pending → in_progress') first_at,
   min(e.created_at) filter(where e.kind='enviado_interno' or (e.kind='movido_manual' and e.comment='in_progress → completed')) last_at,
   min(e.actor_id::text) filter(where e.kind='movido_manual' and e.comment='pending → in_progress') starter,
   min(e.actor_id::text) filter(where e.kind='enviado_interno' or (e.kind='movido_manual' and e.comment='in_progress → completed')) finisher
  from historical t join public.studio_task_events e on e.client_id=t.client_id and e.task_id=t.id
  group by t.id,t.client_id
 ), candidates as materialized (
  select t.id,t.client_id,t.department,t.work_type,e.first_at,e.last_at,e.starter,
   extract(epoch from e.last_at-e.first_at)/60 minutes
  from historical t join event_windows e on e.id=t.id and e.client_id=t.client_id
  where not t.calendar_linked and e.starts=1 and e.exits=1 and e.ambiguous=0
   and e.starter=e.finisher and e.starter=t.sole_assignee::text
   and e.last_at-e.first_at>=interval '1 minute' and e.last_at<=t.completed_at and e.last_at-e.first_at<=interval '8 hours'
   and (e.first_at at time zone 'America/Sao_Paulo')::date=(e.last_at at time zone 'America/Sao_Paulo')::date
   and extract(isodow from e.first_at at time zone 'America/Sao_Paulo')<=5
 ), overlap_check as (
  select c.*,max(last_at) over(partition by starter order by first_at,id rows between unbounded preceding and 1 preceding) prior_end,
     lead(first_at) over(partition by starter order by first_at,id) next_start
  from candidates c
 ), valid as (
  select * from overlap_check where (prior_end is null or prior_end<=first_at) and (next_start is null or next_start>=last_at)
 ), reference as (
  select h.department,h.work_type,count(*) historical_count,count(v.id) samples,
   case when count(v.id)>=10 and count(v.id)*5>=count(*)*4
    then round((percentile_cont(0.5) within group(order by v.minutes))::numeric)::integer end typical_minutes
  from historical h left join valid v on v.id=h.id and v.client_id=h.client_id
  where h.department is not null and h.work_type is not null and not h.calendar_linked
  group by h.department,h.work_type
 ), planned as (
  select client_id,department,work_type,calendar_linked,count(*) quantity
  from classified where due_date>=p_month and due_date<p_month+interval '1 month'
  group by client_id,department,work_type,calendar_linked
 )
 select coalesce(jsonb_agg(jsonb_build_object('client_id',p.client_id,'department',p.department,'work_type',p.work_type,
  'calendar_linked',p.calendar_linked,'quantity',p.quantity,'samples',coalesce(r.samples,0),
  'historical_count',coalesce(r.historical_count,0),'typical_minutes',r.typical_minutes)
  order by p.client_id,p.department,p.work_type,p.calendar_linked),'[]'::jsonb)
 into result from planned p left join reference r on not p.calendar_linked and r.department=p.department and r.work_type=p.work_type;
 return jsonb_build_object('rows',result,'coverage','partial','history_months',6);
end $$;
revoke all on function public.read_organization_kanban_demand(uuid,uuid,date) from public,anon,authenticated,service_role;
grant execute on function public.read_organization_kanban_demand(uuid,uuid,date) to service_role;

create or replace function public.read_organization_executive(p_organization_id uuid,p_actor_id uuid,p_month date,p_include_media boolean default false)
returns jsonb language sql stable security invoker set search_path='' as $$
 select public.read_organization_executive_facts(p_organization_id,p_actor_id,p_month,false)
 ||jsonb_build_object('operations',mugo_operations_private.summary(p_organization_id,p_actor_id,p_month),
 'kanban_demand',public.read_organization_kanban_demand(p_organization_id,p_actor_id,p_month))
$$;
commit;
notify pgrst,'reload schema';
