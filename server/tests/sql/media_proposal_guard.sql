-- Run on an isolated PostgreSQL fixture only, after 000091 and 000195.
begin;
insert into public.studio_ad_drafts (id,client_id,payload,status,updated_at)
values ('11111111-1111-4111-8111-111111111111','fixture-a','{}','rascunho','2026-12-04T10:00:00Z'),
('22222222-2222-4222-8222-222222222222','fixture-a','{}','rascunho','2026-12-04T10:00:00Z'),
('33333333-3333-4333-8333-333333333333','fixture-a','{"platform":"google_ads"}','rascunho','2026-12-04T10:00:00Z');
set local role service_role;
update public.studio_ad_drafts set status='publicando' where id='11111111-1111-4111-8111-111111111111';
update public.studio_ad_drafts set status='publicada' where id='11111111-1111-4111-8111-111111111111';
update public.studio_ad_drafts set proposal_reviews='[{"version":"v1","revision":"2026-12-04T10:00:00+00:00"}]' where id in ('22222222-2222-4222-8222-222222222222','33333333-3333-4333-8333-333333333333');
do $$
begin
  begin
    update public.studio_ad_drafts set status='publicando' where id='22222222-2222-4222-8222-222222222222';
    raise exception 'old backend claim not blocked';
  exception when check_violation then null; end;
  begin
    update public.studio_ad_drafts set proposal_reviews=null where id='22222222-2222-4222-8222-222222222222';
    raise exception 'legacy downgrade not blocked';
  exception when check_violation then null; end;
  begin
    update public.studio_ad_drafts set status='publicando', proposal_execution='{"state":"running","token":"wrong","version":"wrong"}' where id='22222222-2222-4222-8222-222222222222';
    raise exception 'stale version not blocked';
  exception when check_violation then null; end;
end $$;
update public.studio_ad_drafts set status='publicando',proposal_execution='{"state":"running","token":"t1","version":"v1"}' where id='22222222-2222-4222-8222-222222222222';
do $$
begin
  begin
    update public.studio_ad_drafts set status='erro' where id='22222222-2222-4222-8222-222222222222';
    raise exception 'retry not blocked';
  exception when check_violation then null; end;
  begin
    delete from public.studio_ad_drafts where id='22222222-2222-4222-8222-222222222222';
    raise exception 'delete not blocked';
  exception when check_violation then null; end;
  begin
    update public.studio_ad_drafts set payload='{"changed":true}' where id='22222222-2222-4222-8222-222222222222';
    raise exception 'payload change not blocked';
  exception when check_violation then null; end;
  begin
    update public.studio_ad_drafts set status='publicada' where id='22222222-2222-4222-8222-222222222222';
    raise exception 'unconfirmed finish not blocked';
  exception when check_violation then null; end;
end $$;
update public.studio_ad_drafts set proposal_execution='{"state":"confirmed","token":"t1","version":"v1","ids":{"campaign_id":"fixture-campaign"}}',meta_ids='{"campaign_id":"fixture-campaign"}' where id='22222222-2222-4222-8222-222222222222';
do $$
begin
  begin
    update public.studio_ad_drafts set status='publicada',meta_ids='{"campaign_id":"other"}' where id='22222222-2222-4222-8222-222222222222';
    raise exception 'mismatched receipt not blocked';
  exception when check_violation then null; end;
end $$;
update public.studio_ad_drafts set status='publicada',proposal_execution=proposal_execution || '{"reconciled_by":"operator"}' where id='22222222-2222-4222-8222-222222222222';
update public.studio_ad_drafts set status='publicando',proposal_execution='{"state":"running","token":"g1","version":"v1"}' where id='33333333-3333-4333-8333-333333333333';
do $$
begin
  begin
    update public.studio_ad_drafts set status='erro' where id='33333333-3333-4333-8333-333333333333';
    raise exception 'old Google retry not blocked';
  exception when check_violation then null; end;
end $$;
update public.studio_ad_drafts set status='erro',proposal_execution='{"state":"preflight_failed","token":"g1","version":"v1"}',updated_at='2026-12-04T10:01:00Z' where id='33333333-3333-4333-8333-333333333333';
do $$
begin
  begin
    update public.studio_ad_drafts set status='publicando',proposal_execution='{"state":"running","token":"g2","version":"v1"}' where id='33333333-3333-4333-8333-333333333333';
    raise exception 'old approval revision not blocked';
  exception when check_violation then null; end;
  if not exists(select 1 from public.studio_ad_drafts where id='22222222-2222-4222-8222-222222222222' and status='publicada' and proposal_execution->>'reconciled_by'='operator') then raise exception 'receipt not recovered'; end if;
end $$;
reset role;
do $$
begin
 if has_table_privilege('anon','public.studio_ad_drafts','SELECT') or has_table_privilege('authenticated','public.studio_ad_drafts','UPDATE') then raise exception 'unexpected grant'; end if;
 if not (select relrowsecurity from pg_class where oid='public.studio_ad_drafts'::regclass) then raise exception 'RLS disabled'; end if;
end $$;
rollback;
