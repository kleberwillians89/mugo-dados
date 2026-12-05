-- A calendar plan is a reviewable document, never a batch of post decisions.
create table public.studio_calendar_plan_reviews (
  id uuid primary key default gen_random_uuid(),
  client_id text not null references public.clients(id) on delete cascade,
  period_start date not null,
  period_end date not null,
  version integer not null check(version>0),
  status text not null check(status in ('internal_review','internal_approved','final_review','approved','changes')),
  snapshot jsonb not null,
  history jsonb not null default '[]',
  updated_at timestamptz not null default now(),
  unique(client_id,period_start,period_end),
  check(period_end>period_start and period_end-period_start<=31)
);
alter table public.studio_calendar_plan_reviews enable row level security;
revoke all on public.studio_calendar_plan_reviews from public,anon,authenticated;
grant select,insert,update on public.studio_calendar_plan_reviews to service_role;

create function public.calendar_plan_snapshot(p_client_id text,p_start date,p_end date)
returns jsonb language sql stable security invoker set search_path=public,pg_temp as $$
  select coalesce(jsonb_agg(jsonb_build_object(
    'id',i.id,'title',i.title,'channel',i.channel,'format',i.format,'pillar',i.pillar,
    'day',to_char(i.scheduled_at at time zone 'America/Sao_Paulo','YYYY-MM-DD'),
    'time',to_char(i.scheduled_at at time zone 'America/Sao_Paulo','HH24:MI'))
    order by i.scheduled_at,i.id),'[]'::jsonb)
  from public.studio_calendar_items i
  where i.client_id=p_client_id and i.deleted_at is null
    and i.scheduled_at >= p_start::timestamp at time zone 'America/Sao_Paulo'
    and i.scheduled_at < p_end::timestamp at time zone 'America/Sao_Paulo'
$$;

create function public.transition_calendar_plan(p_client_id text,p_start date,p_end date,
 p_action text,p_version integer,p_actor uuid,p_actor_name text,p_comment text)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare r public.studio_calendar_plan_reviews%rowtype; live jsonb; next_status text; event jsonb;
begin
  if not ((extract(isodow from p_start)=1 and p_end=p_start+7)
    or (extract(day from p_start)=1 and p_end=(p_start+interval '1 month')::date))
    then raise exception 'PLAN_PERIOD_INVALID'; end if;
  perform pg_advisory_xact_lock(hashtextextended(p_client_id||':'||p_start::text||':'||p_end::text,0));
  select * into r from public.studio_calendar_plan_reviews
    where client_id=p_client_id and period_start=p_start and period_end=p_end for update;
  if coalesce(r.version,0)<>p_version then raise exception 'PLAN_CHANGED'; end if;
  live:=public.calendar_plan_snapshot(p_client_id,p_start,p_end);
  if p_action='submit' then
    if jsonb_array_length(live)=0 then raise exception 'PLAN_EMPTY'; end if;
    if jsonb_array_length(live)>500 then raise exception 'PLAN_TOO_LARGE'; end if;
    if r.id is not null and r.snapshot=live and r.status<>'changes' then return to_jsonb(r); end if;
    next_status:='internal_review';
  else
    if r.id is null or r.snapshot is distinct from live then raise exception 'PLAN_CHANGED'; end if;
    case p_action
      when 'internal_approve' then
        if r.status<>'internal_review' then raise exception 'PLAN_STAGE_INVALID'; end if;
        next_status:='internal_approved';
      when 'forward' then
        if r.status<>'internal_approved' then raise exception 'PLAN_STAGE_INVALID'; end if;
        next_status:='final_review';
      when 'final_approve' then
        if r.status<>'final_review' then raise exception 'PLAN_STAGE_INVALID'; end if;
        next_status:='approved';
      when 'internal_changes' then
        if r.status<>'internal_review' then raise exception 'PLAN_STAGE_INVALID'; end if;
        next_status:='changes';
      when 'final_changes' then
        if r.status<>'final_review' then raise exception 'PLAN_STAGE_INVALID'; end if;
        next_status:='changes';
      else raise exception 'PLAN_STAGE_INVALID';
    end case;
    if next_status='changes' and nullif(trim(coalesce(p_comment,'')),'') is null then raise exception 'COMMENT_REQUIRED'; end if;
  end if;
  event:=jsonb_build_object('id',gen_random_uuid(),'action',p_action,'version',
    coalesce(r.version,0)+case when p_action='submit' then 1 else 0 end,
    'actor_id',p_actor,'actor_name',left(coalesce(p_actor_name,''),120),
    'comment',nullif(left(trim(coalesce(p_comment,'')),1000),''),
    'created_at',now()) || case when p_action='submit' then jsonb_build_object('snapshot',live) else '{}'::jsonb end;
  if r.id is null then
    insert into public.studio_calendar_plan_reviews(client_id,period_start,period_end,version,status,snapshot,history)
    values(p_client_id,p_start,p_end,1,next_status,live,jsonb_build_array(event)) returning * into r;
  else
    update public.studio_calendar_plan_reviews set status=next_status,
      version=version+case when p_action='submit' then 1 else 0 end,
      snapshot=case when p_action='submit' then live else snapshot end,
      history=history||jsonb_build_array(event),updated_at=now()
      where id=r.id and client_id=p_client_id returning * into r;
  end if;
  return to_jsonb(r);
end $$;
revoke all on function public.calendar_plan_snapshot(text,date,date) from public,anon,authenticated;
revoke all on function public.transition_calendar_plan(text,date,date,text,integer,uuid,text,text) from public,anon,authenticated;
grant execute on function public.calendar_plan_snapshot(text,date,date) to service_role;
grant execute on function public.transition_calendar_plan(text,date,date,text,integer,uuid,text,text) to service_role;
notify pgrst,'reload schema';
