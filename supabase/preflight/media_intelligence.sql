-- Run in an isolated database after applying the three media intelligence migrations.
begin;
insert into public.clients (id, status) values ('media-preflight-a', 'active'), ('media-preflight-b', 'active');
set local role service_role;

select public.request_media_analysis('media-preflight-a', 30, false);
select public.request_media_analysis('media-preflight-a', 7, true);
select public.request_media_analysis('media-preflight-b', 30, false);

do $$
declare
    a public.media_analysis_queue;
    b public.media_analysis_queue;
    id_a uuid;
begin
    select * into strict a from public.claim_media_analysis();
    select * into strict b from public.claim_media_analysis();
    if a.client_id = b.client_id or a.days <> 30 or exists (select 1 from public.claim_media_analysis()) then
        raise exception 'Duplicate or modified in-flight job';
    end if;

    if public.finish_media_analysis(b.client_id, a.lease, '{}', null) then
        raise exception 'A lease crossed tenant boundaries';
    end if;

    if not public.finish_media_analysis(a.client_id, a.lease,
        '{"campaigns":[],"snapshot":{"account_id":"act_123","sources":{"google_ads":{"account_id":"456"}}},
          "recommendations":[{"campaign_id":"123","operation":"pause"},{"campaign_id":"222","source":"google_ads","operation":"review"},
                             {"campaign_id":"333","source":"google_ads","operation":"pause"}]}', null) then
        raise exception 'Analysis failed to commit';
    end if;

    if public.finish_media_analysis(a.client_id, a.lease, '{}', null) then
        raise exception 'A stale lease committed a second report';
    end if;

    select id into strict id_a from public.media_recommendations where client_id = a.client_id and campaign_id = '123';
    if not exists (select 1 from public.media_recommendations
                   where client_id = a.client_id and campaign_id = '222' and account_id = '456' and platform = 'google_ads')
       or exists (select 1 from public.media_recommendations where campaign_id = '333') then
        raise exception 'Google recommendation had the wrong scope or operation';
    end if;
    if public.transition_media_recommendation(b.client_id, id_a, 'user', 'pendente', 'aprovada', '{}') then
        raise exception 'Decision crossed tenant boundaries';
    end if;
    if not public.transition_media_recommendation(a.client_id, id_a, 'user', 'pendente', 'aprovada', '{}')
       or not public.transition_media_recommendation(a.client_id, id_a, 'user', 'aprovada', 'executando', '{}')
       or not public.transition_media_recommendation(a.client_id, id_a, 'user', 'executando', 'executada', '{}') then
        raise exception 'Decision did not transition';
    end if;
    if (select count(*) from public.media_decision_events where recommendation_id = id_a) <> 3
       or (select count(*) from public.media_optimization_evaluations where recommendation_id = id_a) <> 4 then
        raise exception 'Missing history or evaluation records';
    end if;
    begin
        update public.media_decision_events set actor = 'tampered' where recommendation_id = id_a;
        raise exception 'Service role changed an audit event';
    exception when insufficient_privilege then null;
    end;
end $$;

set local role authenticated;
do $$
begin
    if exists (
        select 1 from unnest(array['media_ai_analyses','media_analysis_queue','media_recommendations',
                                   'media_decision_events','media_optimization_evaluations']) as t(name)
        where has_table_privilege(current_user, 'public.' || t.name, 'select,insert,update,delete')
           or not (select relrowsecurity from pg_class where oid = ('public.' || t.name)::regclass)
    ) then raise exception 'Direct access or missing RLS'; end if;
    if has_function_privilege(current_user, 'public.claim_media_analysis(text)', 'execute') then
        raise exception 'Authenticated can claim jobs directly';
    end if;
end $$;
rollback;
