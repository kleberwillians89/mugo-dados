create table public.media_optimization_evaluations (
    client_id text not null,
    recommendation_id uuid not null,
    days integer not null check (days in (1, 3, 7, 14)),
    due_at timestamptz not null,
    evaluated_at timestamptz,
    evaluation jsonb,
    primary key (client_id, recommendation_id, days),
    foreign key (recommendation_id, client_id) references public.media_recommendations(id, client_id)
);

create index media_optimization_due_idx on public.media_optimization_evaluations (due_at)
    where evaluated_at is null;

alter table public.media_optimization_evaluations enable row level security;
revoke all on public.media_optimization_evaluations from public, anon, authenticated, service_role;
grant select, insert, update on public.media_optimization_evaluations to service_role;

create function public.schedule_media_optimization_evaluations()
returns trigger language plpgsql security invoker set search_path = '' as $$
begin
    if new.status = 'executada' then
        insert into public.media_optimization_evaluations (client_id, recommendation_id, days, due_at)
        select new.client_id, new.recommendation_id, horizon.days,
               (date_trunc('day', new.created_at at time zone 'America/Sao_Paulo')
                     + interval '1 day' * (horizon.days + 1)) at time zone 'America/Sao_Paulo'
          from (values (1), (3), (7), (14)) as horizon(days)
        on conflict do nothing;
    end if;
    return new;
end;
$$;

create trigger schedule_media_optimization_evaluations
    after insert on public.media_decision_events
    for each row execute function public.schedule_media_optimization_evaluations();

revoke all on function public.schedule_media_optimization_evaluations() from public, anon, authenticated;
grant execute on function public.schedule_media_optimization_evaluations() to service_role;
