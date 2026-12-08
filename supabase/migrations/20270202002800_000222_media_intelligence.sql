create table if not exists public.media_ai_analyses (
    id uuid primary key default gen_random_uuid(),
    client_id text not null,
    days integer not null check (days between 1 and 90),
    report jsonb not null check (jsonb_typeof(report) = 'object'),
    created_at timestamptz not null default now()
);

-- The existing production history used UUIDs while clients.id is text.
-- Preserve all existing values and accept the same tenant IDs as the jobs.
alter table public.media_ai_analyses alter column client_id type text using client_id::text;
alter table public.media_ai_analyses add constraint media_ai_analyses_tenant_id_key unique (client_id, id);
alter table public.media_ai_analyses add constraint media_ai_analyses_client_fk
    foreign key (client_id) references public.clients(id) not valid;
alter table public.media_ai_analyses enable row level security;
revoke all on public.media_ai_analyses from public, anon, authenticated, service_role;
grant select, insert on public.media_ai_analyses to service_role;

create index if not exists idx_media_ai_analyses_client_date
    on public.media_ai_analyses (client_id, created_at desc, id desc);

create table public.media_analysis_queue (
    client_id text primary key references public.clients(id),
    days integer not null check (days between 1 and 90),
    status text not null check (status in ('queued', 'running', 'completed', 'failed')),
    due_at timestamptz not null default now(),
    attempts integer not null default 0,
    lease uuid,
    failure text
);

create index media_analysis_queue_due_idx
    on public.media_analysis_queue (due_at, client_id)
    where status in ('queued', 'running');

alter table public.media_analysis_queue enable row level security;
revoke all on public.media_analysis_queue from public, anon, authenticated, service_role;
grant select, insert, update on public.media_analysis_queue to service_role;

create function public.request_media_analysis(p_client text, p_days integer, p_refresh boolean)
returns void language sql security invoker set search_path = '' as $$
    insert into public.media_analysis_queue as q (client_id, days, status)
    select id, p_days, 'queued' from public.clients
     where id = p_client and status in ('active', 'invitation_pending')
    on conflict (client_id) do update
       set days = excluded.days, status = 'queued', due_at = now(), attempts = 0, failure = null
     where p_refresh and q.status in ('completed', 'failed') and q.due_at <= now() - interval '15 minutes';
$$;

create function public.schedule_media_analyses()
returns void language sql security invoker set search_path = '' as $$
    update public.media_analysis_queue
       set status = 'failed', lease = null, due_at = now(), failure = 'WORKER_INTERRUPTED'
     where status = 'running' and due_at <= now() and attempts >= 3;

    insert into public.media_analysis_queue as q (client_id, days, status)
    select c.id, 30, 'queued'
      from public.clients c
     where c.status in ('active', 'invitation_pending')
       and (exists (
           select 1 from public.meta_connections m
            where m.client_id = c.id and m.platform = 'meta_ads'
              and m.connection_type = 'paid' and m.status = 'active'
              and nullif(m.ad_account_id, '') is not null
       ) or exists (
           select 1 from public.integration_connections i
            where i.client_id = c.id and i.provider = 'google_ads' and i.status = 'connected'
              and nullif(i.metadata->>'google_ads_customer_id', '') is not null
       ))
    on conflict (client_id) do update
       set status = 'queued', due_at = now(), attempts = 0, failure = null
     where q.status in ('completed', 'failed') and q.due_at <= now() - interval '6 hours';
$$;

create function public.claim_media_analysis(p_client text default null)
returns setof public.media_analysis_queue
language sql security invoker set search_path = '' as $$
    with next_job as (
        select q.client_id from public.media_analysis_queue q
          join public.clients c on c.id = q.client_id
         where (p_client is null or q.client_id = p_client)
           and c.status in ('active', 'invitation_pending') and q.status in ('queued', 'running') and q.due_at <= now() and q.attempts < 3
         order by q.due_at, q.client_id limit 1 for update of q skip locked
    )
    update public.media_analysis_queue q
       set status = 'running', lease = gen_random_uuid(), due_at = now() + interval '5 minutes',
           attempts = attempts + 1
      from next_job where q.client_id = next_job.client_id
      returning q.*;
$$;

create function public.finish_media_analysis(p_client text, p_lease uuid, p_report jsonb, p_failure text)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare
    job public.media_analysis_queue;
begin
    select * into job from public.media_analysis_queue
     where client_id = p_client and lease = p_lease and status = 'running' for update;
    if not found then return false; end if;

    if p_report is not null then
        insert into public.media_ai_analyses (client_id, days, report)
        values (job.client_id, job.days, p_report);
    end if;

    update public.media_analysis_queue
       set status = case
               when p_failure is null then 'completed'
               when job.attempts < 3 then 'queued'
               else 'failed'
           end,
           failure = p_failure,
           due_at = now() + case when p_failure is not null and job.attempts < 3
                                  then interval '5 minutes' * power(2, job.attempts - 1)
                                  else interval '0 minutes' end,
           lease = null
     where client_id = job.client_id;
    return true;
end;
$$;

revoke all on function public.request_media_analysis(text, integer, boolean),
    public.schedule_media_analyses(), public.claim_media_analysis(text), public.finish_media_analysis(text, uuid, jsonb, text)
    from public, anon, authenticated;
grant execute on function public.request_media_analysis(text, integer, boolean),
    public.schedule_media_analyses(), public.claim_media_analysis(text), public.finish_media_analysis(text, uuid, jsonb, text)
    to service_role;
