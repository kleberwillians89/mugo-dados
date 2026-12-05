\set ON_ERROR_STOP on
\ir matrix_final_review_api_fixture.sql
alter table public.studio_calendar_items add column published_at timestamptz, add column publish_status text,
  add column title text, add column pillar text, add column format text,
  add column scheduled_at timestamptz, add column month date, add column caption_draft text,
  add column updated_at timestamptz default now();
grant update on public.studio_calendar_items to service_role;
update public.studio_calendar_items set matrix_opportunity_id='20000000-0000-4000-8000-000000000004',
  title='Tema original',pillar='Marca',format='imagem',scheduled_at='2026-12-08T16:00:00-03:00',
  month='2026-12-01',caption_draft='Legenda humana',art_url='https://example.test/art.jpg'
  where id='30000000-0000-4000-8000-000000000004';
\ir ../../../supabase/migrations/20270202000300_000197_editorial_calendar_sync.sql
do $$ begin
  assert not has_function_privilege('authenticated','public.sync_matrix_calendar_plan(text,uuid,uuid)','execute');
  assert not has_function_privilege('anon','public.sync_matrix_calendar_plan(text,uuid,uuid)','execute');
  assert has_function_privilege('service_role','public.sync_matrix_calendar_plan(text,uuid,uuid)','execute');
end $$;
set role service_role;
do $$ declare
  m uuid:='10000000-0000-4000-8000-000000000004';
  o uuid:='20000000-0000-4000-8000-000000000004';
  i uuid:='30000000-0000-4000-8000-000000000004';
  actor uuid:='40000000-0000-4000-8000-000000000001';
  r jsonb;
begin
  update public.studio_matrix_opportunities set title='Novo tema',weekday=3 where id=o;
  assert (select calendar_pending_fields @> array['title','weekday'] from public.studio_matrix_opportunities where id=o);
  assert (select title='Tema original' from public.studio_calendar_items where id=i);
  begin
    perform public.sync_matrix_calendar_plan('b',m,o);
    raise exception 'cross tenant accepted';
  exception when others then
    if sqlerrm<>'MATRIX_NOT_FOUND' then raise; end if;
  end;
  r:=public.sync_matrix_calendar_plan('a',m,o);
  assert (r->>'updated')::boolean;
  assert (select title='Novo tema' and caption_draft='Legenda humana'
    and art_url='https://example.test/art.jpg' and scheduled_at='2026-12-10T16:00:00-03:00'::timestamptz
    from public.studio_calendar_items where id=i);
  assert (select cardinality(calendar_pending_fields)=0 from public.studio_matrix_opportunities where id=o);
  r:=public.sync_matrix_calendar_plan('a',m,o);
  assert not (r->>'updated')::boolean;
  update public.studio_calendar_items set status='aprovado' where id=i;
  update public.studio_matrix_opportunities set title='Outra versão' where id=o;
  begin
    perform public.sync_matrix_calendar_plan('a',m,o);
    raise exception 'approved overwrite accepted';
  exception when others then
    if sqlerrm<>'CALENDAR_SYNC_REVIEWED' then raise; end if;
  end;
  assert (select title='Novo tema' and status='aprovado' from public.studio_calendar_items where id=i);
  assert (select calendar_pending_fields=array['title'] from public.studio_matrix_opportunities where id=o);
  -- Reopen a legacy internal approval with a new internal version, never skip the queue.
  update public.studio_content_matrices set approval_status='aprovada',approval_version=2 where id=m;
  r:=public.resubmit_legacy_matrix_review('a',m,'aprovada',2,'submit',actor,'Ana',null);
  assert r->>'approval_status'='em_revisao';
  assert (r->>'approval_version')::int=3;
end $$;
reset role;
select 'editorial_calendar_sync_ok';
