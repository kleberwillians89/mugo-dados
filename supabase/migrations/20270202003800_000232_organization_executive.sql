-- Read-only executive facts. No data writes, operational access or inferred finance.
begin;
create function public.read_organization_executive(p_organization_id uuid,p_actor_id uuid,p_month date)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare scope jsonb; result jsonb; start_at timestamptz; end_at timestamptz;
begin
 if p_month is null or extract(day from p_month)<>1 or p_month not between date '2000-01-01' and date '2100-12-01' then
  raise exception 'organization_invalid_month' using errcode='22023';
 end if;
 scope:=public.read_organization_overview_scope(p_organization_id,p_actor_id);
 start_at:=p_month::timestamp at time zone 'America/Sao_Paulo';
 end_at:=(p_month+interval '1 month') at time zone 'America/Sao_Paulo';
 with companies as materialized (
   select c.client_id,c.name,c.status from jsonb_to_recordset(scope->'clients') c(client_id text,name text,status text)
 ), active as materialized (select client_id from companies where status='active'),
 -- Explicit completed deliverables, not arbitrary administrative cards.
 -- Calendar-backed tasks use their canonical calendar item instead; don't
 -- add their deliverable requirements a second time.
 deliveries as (
   select t.client_id,count(*) as n from active a join public.studio_tasks t on t.client_id=a.client_id
   join public.studio_task_deliverable_requirements r on r.client_id=t.client_id and r.task_id=t.id
   where t.calendar_item_id is null and coalesce(t.origin_key,'') not like 'calendar:%'
     and r.completed_at>=start_at and r.completed_at<end_at
   group by t.client_id
 ), calendar_deliveries as (
   select t.client_id,count(distinct t.calendar_item_id) as n from active a
   join public.studio_tasks t on t.client_id=a.client_id
   join public.studio_calendar_items i on i.id=t.calendar_item_id and i.client_id=t.client_id
   where t.status='completed' and t.completed_at>=start_at and t.completed_at<end_at
     and i.status in ('aprovado','publicado') and i.deleted_at is null
   group by t.client_id
 ), legacy_unclassified as (
   select t.client_id,count(*) as n from active a join public.studio_tasks t on t.client_id=a.client_id
   where t.status='completed' and t.completed_at>=start_at and t.completed_at<end_at
     and t.calendar_item_id is null and coalesce(t.origin_key,'') not like 'calendar:%'
     and not exists(select 1 from public.studio_task_deliverable_requirements r where r.client_id=t.client_id and r.task_id=t.id)
   group by t.client_id
 ), calendar_requests as (
   -- Both customer panel and public review link call notify_team once per
   -- decision. This feed already contains both; never add link/history or
   -- mirrored Kanban events. Legacy notifications can be missing or repeated.
   select e.client_id,count(*) as n from active a join public.studio_team_events e on e.client_id=a.client_id
   join public.studio_calendar_items i on i.id=e.item_id and i.client_id=e.client_id
   where e.action='ajuste_solicitado' and e.created_at>=start_at and e.created_at<end_at
   group by e.client_id
 ), standalone_requests as (
   select e.client_id,count(*) as n from active a join public.studio_task_events e on e.client_id=a.client_id
   join public.studio_tasks t on t.id=e.task_id and t.client_id=e.client_id
   where e.kind='ajuste_cliente' and e.actor_side='cliente' and not e.internal
     and t.calendar_item_id is null and coalesce(t.origin_key,'') not like 'calendar:%'
     and e.created_at>=start_at and e.created_at<end_at
   group by e.client_id
 )
 select jsonb_build_object('organization_id',p_organization_id,'month',to_char(p_month,'YYYY-MM'),
 'clients',coalesce(jsonb_agg(jsonb_build_object('client_id',c.client_id,'name',c.name,'status',c.status,
 'metrics',case when c.status='active' then jsonb_build_object(
   'registered_deliveries',coalesce(d.n,0)+coalesce(cd.n,0),
   'unclassified_completed_tasks',coalesce(l.n,0),
   'registered_client_requests',coalesce(cr.n,0)+coalesce(sr.n,0),
   'media_spend_cents',null,'coverage','partial') else null end) order by c.name,c.client_id),'[]'::jsonb))
 into result from companies c left join deliveries d using(client_id)
 left join calendar_deliveries cd using(client_id) left join legacy_unclassified l using(client_id)
 left join calendar_requests cr using(client_id) left join standalone_requests sr using(client_id);
 return result;
end $$;
revoke all on function public.read_organization_executive(uuid,uuid,date) from public,anon,authenticated,service_role;
grant execute on function public.read_organization_executive(uuid,uuid,date) to service_role;
notify pgrst,'reload schema';
commit;
