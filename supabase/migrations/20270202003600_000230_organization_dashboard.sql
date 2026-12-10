-- Read-only portfolio indicators. No operational authorization or data writes.
begin;
create function public.read_organization_dashboard(p_organization_id uuid,p_actor_id uuid,p_month date)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare
 scope jsonb;
 result jsonb;
 today date := (now() at time zone 'America/Sao_Paulo')::date;
 period_start timestamptz;
 period_end timestamptz;
 history_start timestamptz;
begin
 if p_month is null or extract(day from p_month)<>1 or p_month<'2000-01-01'::date or p_month>'2100-12-01'::date then
  raise exception 'organization_invalid_month' using errcode='22023';
 end if;
 -- Existing STABLE authorization guard and aggregates use one snapshot.
 scope:=public.read_organization_overview_scope(p_organization_id,p_actor_id);
 period_start:=p_month::timestamp at time zone 'America/Sao_Paulo';
 period_end:=(p_month+interval '1 month') at time zone 'America/Sao_Paulo';
 history_start:=(p_month-interval '5 months') at time zone 'America/Sao_Paulo';
 with companies as materialized (
   select c.client_id,c.name,c.status from jsonb_to_recordset(scope->'clients') as c(client_id text,name text,status text)
 ), active_companies as materialized (
   select client_id from companies where status='active'
 ), task_counts as (
   select t.client_id,
    count(*) filter(where t.status in ('pending','in_progress','internal_review','client_review','changes')) as open,
    count(*) filter(where t.status in ('pending','in_progress','changes')) as progress,
    count(*) filter(where t.status in ('internal_review','client_review')) as approval,
    count(*) filter(where t.status in ('pending','in_progress','internal_review','client_review','changes') and t.due_date<today) as late,
    count(*) filter(where t.status='completed' and t.completed_at>=period_start and t.completed_at<period_end) as delivered
   from active_companies c join public.studio_tasks t on t.client_id=c.client_id
   where t.status in ('pending','in_progress','internal_review','client_review','changes')
      or (t.status='completed' and t.completed_at>=period_start and t.completed_at<period_end)
   group by t.client_id
 ), events as (
   select e.client_id,date_trunc('month',e.created_at at time zone 'America/Sao_Paulo')::date as month,
    case when e.kind in ('aprovado_interno','aprovado_cliente') then 'approved'
         when e.kind='ajuste_interno' then 'internal_changes' else 'client_changes' end as kind
   from active_companies c join public.studio_task_events e on e.client_id=c.client_id
   join public.studio_tasks t on t.id=e.task_id and t.client_id=e.client_id
   where e.created_at>=history_start and e.created_at<period_end
     and e.kind in ('aprovado_interno','aprovado_cliente','ajuste_interno','ajuste_cliente')
   union all
   select e.client_id,date_trunc('month',e.created_at at time zone 'America/Sao_Paulo')::date,
     case when e.action='aprovado' then 'approved' else 'client_changes' end
   from active_companies c join public.studio_approval_events e on e.client_id=c.client_id
   join public.studio_calendar_items i on i.id=e.item_id and i.client_id=e.client_id
   join public.studio_approval_requests r on r.id=e.request_id and r.client_id=e.client_id
   where e.created_at>=history_start and e.created_at<period_end
     and e.action in ('aprovado','ajuste_solicitado')
 ), by_company_events as (
   select client_id,count(*) filter(where kind='approved') as approved,
     count(*) filter(where kind<>'approved') as changes
   from events where month=p_month group by client_id
 ), months as (
   select g::date as month from generate_series(p_month-interval '5 months',p_month::timestamp,interval '1 month') g
 ), history as (
   select m.month,count(*) filter(where e.kind='approved') as approved,
     count(*) filter(where e.kind='internal_changes') as internal_changes,
     count(*) filter(where e.kind='client_changes') as client_changes
   from months m left join events e on e.month=m.month group by m.month
 ), by_company as (
   select c.*,case when c.status='active' then jsonb_build_object(
      'open',coalesce(t.open,0),'progress',coalesce(t.progress,0),'approval',coalesce(t.approval,0),
      'late',coalesce(t.late,0),'delivered',coalesce(t.delivered,0),
      'approved',coalesce(e.approved,0),'changes',coalesce(e.changes,0)) else null end as metrics
   from companies c left join task_counts t on t.client_id=c.client_id
   left join by_company_events e on e.client_id=c.client_id
 )
 select jsonb_build_object('organization_id',p_organization_id,'month',to_char(p_month,'YYYY-MM'),'as_of',today,
   'clients',coalesce((select jsonb_agg(jsonb_build_object('client_id',client_id,'name',name,'status',status,'metrics',metrics) order by name,client_id) from by_company),'[]'::jsonb),
   'history',(select jsonb_agg(jsonb_build_object('month',to_char(month,'YYYY-MM'),'approved',approved,'internal_changes',internal_changes,'client_changes',client_changes) order by month) from history))
 into result;
 return result;
end;
$$;
revoke all on function public.read_organization_dashboard(uuid,uuid,date) from public,anon,authenticated,service_role;
grant execute on function public.read_organization_dashboard(uuid,uuid,date) to service_role;
notify pgrst, 'reload schema';
commit;
