create table public.media_recommendations (
    id uuid primary key default gen_random_uuid(),
    client_id text not null references public.clients(id),
    analysis_id uuid,
    account_id text not null,
    platform text not null check (platform in ('meta', 'google_ads')),
    campaign_id text not null,
    proposal jsonb not null,
    status text not null default 'pendente' check (status in (
        'pendente', 'aprovada', 'dispensada', 'executando', 'executada', 'falhou', 'incerta', 'invalidada'
    )),
    created_at timestamptz not null default now(),
    valid_until timestamptz not null default now() + interval '24 hours',
    updated_at timestamptz not null default now(),
    unique (id, client_id),
    foreign key (client_id, analysis_id) references public.media_ai_analyses(client_id, id)
);

create index media_recommendations_analysis_idx on public.media_recommendations (client_id, analysis_id);
create unique index media_recommendations_execution_idx
    on public.media_recommendations (client_id, platform, account_id, campaign_id)
    where status in ('aprovada', 'executando', 'incerta');

create table public.media_decision_events (
    id bigint generated always as identity primary key,
    client_id text not null,
    recommendation_id uuid not null,
    actor text not null,
    previous_status text not null,
    status text not null,
    evidence jsonb not null default '{}',
    created_at timestamptz not null default now(),
    foreign key (recommendation_id, client_id) references public.media_recommendations(id, client_id)
);
create index media_decision_events_rec_idx on public.media_decision_events (client_id, recommendation_id, id);

alter table public.media_recommendations enable row level security;
alter table public.media_decision_events enable row level security;
revoke all on public.media_recommendations, public.media_decision_events from public, anon, authenticated, service_role;
grant select, insert, update on public.media_recommendations to service_role;
grant select, insert on public.media_decision_events to service_role;

create function public.attach_media_recommendations()
returns trigger language plpgsql security invoker set search_path = '' as $$
begin
    insert into public.media_recommendations (client_id, analysis_id, platform, account_id, campaign_id, proposal)
    select new.client_id, new.id, source.platform, source.account_id, r.item->>'campaign_id', r.item
      from jsonb_array_elements(coalesce(new.report->'recommendations', '[]'::jsonb)) as r(item)
      cross join lateral (
          select
              case when r.item->>'source' = 'google_ads' then 'google_ads' else 'meta' end as platform,
              case when r.item->>'source' = 'google_ads' then new.report #>> '{snapshot,sources,google_ads,account_id}'
                   else new.report #>> '{snapshot,account_id}' end as account_id
      ) source
     where r.item->>'campaign_id' ~ '^[0-9]{1,32}$'
       and nullif(source.account_id, '') is not null
       and (r.item->>'operation' = 'review'
            or (source.platform = 'meta' and r.item->>'operation' in ('pause', 'reduce_budget')));
    return new;
end;
$$;

create trigger attach_media_recommendations
    after insert on public.media_ai_analyses
    for each row execute function public.attach_media_recommendations();

create function public.transition_media_recommendation(
    p_client text, p_id uuid, p_actor text, p_from text, p_to text, p_evidence jsonb
)
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
    if not (case p_from
        when 'pendente' then p_to in ('aprovada', 'dispensada', 'invalidada')
        when 'aprovada' then p_to in ('executando', 'falhou', 'invalidada')
        when 'executando' then p_to in ('executada', 'incerta', 'falhou', 'invalidada')
        when 'incerta' then p_to in ('executada', 'falhou')
        else false
    end) then raise exception 'Invalid media recommendation transition'; end if;

    update public.media_recommendations
       set status = p_to, updated_at = now()
     where id = p_id and client_id = p_client and status = p_from
       and (p_to <> 'aprovada' or valid_until > now());
    if not found then return false; end if;

    insert into public.media_decision_events (client_id, recommendation_id, actor, previous_status, status, evidence)
    values (p_client, p_id, p_actor, p_from, p_to, coalesce(p_evidence, '{}'::jsonb));
    return true;
end;
$$;

revoke all on function public.attach_media_recommendations(),
    public.transition_media_recommendation(text, uuid, text, text, text, jsonb) from public, anon, authenticated;
grant execute on function public.attach_media_recommendations(),
    public.transition_media_recommendation(text, uuid, text, text, text, jsonb) to service_role;

create function public.recover_media_decisions()
returns void language plpgsql security invoker set search_path = '' as $$
declare
    item public.media_recommendations;
begin
    for item in select * from public.media_recommendations
         where status in ('executando', 'aprovada') and updated_at < now() - interval '10 minutes'
         order by updated_at limit 100 for update skip locked
    loop
        perform public.transition_media_recommendation(item.client_id, item.id, 'system', item.status,
            case when item.status = 'executando' then 'incerta' else 'falhou' end,
            '{"reason":"EXECUTION_INTERRUPTED"}'::jsonb);
    end loop;
end;
$$;

revoke all on function public.recover_media_decisions() from public, anon, authenticated;
grant execute on function public.recover_media_decisions() to service_role;
