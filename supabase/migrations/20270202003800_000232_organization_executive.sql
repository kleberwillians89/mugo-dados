-- Read-only executive facts. No data writes, operational access or inferred finance.
begin;
create function public.read_organization_executive(p_organization_id uuid,p_actor_id uuid,p_month date,p_include_media boolean default false)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare scope jsonb; result jsonb; start_at timestamptz; end_at timestamptz; media_allowed boolean := false;
begin
 if p_month is null or extract(day from p_month)<>1 or p_month not between date '2000-01-01' and date '2100-12-01' then
  raise exception 'organization_invalid_month' using errcode='22023';
 end if;
 scope:=public.read_organization_overview_scope(p_organization_id,p_actor_id);
 -- The API requests spend only for a finance-enabled organization. Recheck
 -- the explicit financial grant in the same database snapshot. No salary
 -- or financial snapshot is returned by this RPC.
 if p_include_media is true then
   begin
     perform public.read_organization_finance(p_organization_id,p_actor_id,p_month);
     media_allowed:=true;
   exception when insufficient_privilege then media_allowed:=false;
   end;
 end if;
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
 ), -- Observe only unambiguous currently selected BRL accounts, never
 -- the client-level read model which may include previous connections.
 google_candidates as (
   select a.client_id,g.id as connection_id,replace(g.metadata->>'google_ads_customer_id','-','') as account
   from active a join public.integration_connections g on g.client_id=a.client_id
   where media_allowed and g.provider='google_ads' and g.status in ('connected','active','ok','updated','stale','error')
 ), google_single as (
   select client_id,min(connection_id::text)::uuid as connection_id,min(account) as account
   from google_candidates group by client_id having count(*)=1 and min(account)~'^[0-9]+$'
 ), google_verified as (
   select g.* from google_single g join public.integration_connections c on c.id=g.connection_id and c.client_id=g.client_id
   where exists(select 1 from jsonb_array_elements(case when jsonb_typeof(c.metadata->'google_ads_accounts_cache')='array' then c.metadata->'google_ads_accounts_cache' else '[]'::jsonb end) x
     where replace(x->>'customer_id','-','')=g.account and x->>'currency_code'='BRL' and x->>'is_manager'='false')
   and not exists(select 1 from google_candidates d where d.client_id<>g.client_id and d.account=g.account)
 ), meta_candidates as (
   select a.client_id,m.id as connection_id,regexp_replace(m.ad_account_id,'^act_','') as account
   from active a join public.meta_connections m on m.client_id=a.client_id
   where media_allowed and m.platform='meta_ads' and m.connection_type='paid' and m.is_active and not m.requires_reauth
     and m.status in ('connected','active','ok','error','stale')
 ), meta_single as (
   select client_id,min(connection_id::text)::uuid as connection_id,min(account) as account
   from meta_candidates group by client_id having count(*)=1 and min(account)~'^[0-9]+$'
 ), meta_verified as (
   select m.* from meta_single m
   where exists(select 1 from public.integration_connections g
     cross join lateral jsonb_array_elements(case when jsonb_typeof(g.metadata->'accessible_ad_accounts')='array' then g.metadata->'accessible_ad_accounts' else '[]'::jsonb end) x
     where g.client_id=m.client_id and g.provider='meta' and g.status in ('connected','active','ok','updated','stale','error')
       and regexp_replace(g.metadata->>'selected_ad_account_id','^act_','')=m.account
       and regexp_replace(x->>'ad_account_id','^act_','')=m.account and x->>'currency'='BRL')
   and not exists(select 1 from meta_candidates d where d.client_id<>m.client_id and d.account=m.account)
 ), google_observed as (
   select g.client_id,case when bool_and(s.cost>=0) then round(sum(s.cost)*100) else null end as cents
   from google_verified g join public.google_ads_daily_stats s on s.client_id=g.client_id and s.connection_id=g.connection_id
     and replace(s.customer_id,'-','')=g.account
   where s.stat_date>=p_month and s.stat_date<p_month+interval '1 month'
   group by g.client_id
 ), meta_observed as (
   select m.client_id,case when bool_and(s.spend>=0) then round(sum(s.spend)*100) else null end as cents
   from meta_verified m join public.ad_account_daily_stats s on s.client_id=m.client_id and s.connection_id=m.connection_id
     and regexp_replace(s.ad_account_id,'^act_','')=m.account
   where s.stat_date>=p_month and s.stat_date<p_month+interval '1 month'
   group by m.client_id
 )
 select jsonb_build_object('organization_id',p_organization_id,'month',to_char(p_month,'YYYY-MM'),
 'clients',coalesce(jsonb_agg(jsonb_build_object('client_id',c.client_id,'name',c.name,'status',c.status,
 'metrics',case when c.status='active' then jsonb_build_object(
   'registered_deliveries',coalesce(d.n,0)+coalesce(cd.n,0),
   'unclassified_completed_tasks',coalesce(l.n,0),
   'registered_client_requests',coalesce(cr.n,0)+coalesce(sr.n,0),
   'media_spend_cents',null,'coverage','partial',
   'observed_media',jsonb_build_object('meta_cents',case when mo.cents between 0 and 1000000000000 then mo.cents else null end,
      'google_cents',case when go.cents between 0 and 1000000000000 then go.cents else null end)) else null end) order by c.name,c.client_id),'[]'::jsonb))
 into result from companies c left join deliveries d using(client_id)
 left join calendar_deliveries cd using(client_id) left join legacy_unclassified l using(client_id)
 left join calendar_requests cr using(client_id) left join standalone_requests sr using(client_id)
 left join meta_observed mo using(client_id) left join google_observed go using(client_id);
 return result;
end $$;
revoke all on function public.read_organization_executive(uuid,uuid,date,boolean) from public,anon,authenticated,service_role;
grant execute on function public.read_organization_executive(uuid,uuid,date,boolean) to service_role;
notify pgrst,'reload schema';
commit;
