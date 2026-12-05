\set ON_ERROR_STOP on
-- Dedicated throwaway database only; base tables required by real migrations.
create role anon;
create role authenticated;
create role service_role bypassrls;
create table public.clients(id text primary key);
create table public.studio_calendar_items(id uuid primary key, channel text, origin text, status text, art_url text);
create table public.studio_briefs(id uuid primary key);
create table public.studio_agent_runs(id uuid primary key, status text);
create table public.brand_agent_messages(client_id text,user_id uuid,meta jsonb,created_at timestamptz);
\ir ../../../supabase/migrations/20261205_000084_social_media_matrix.sql
\ir ../../../supabase/migrations/20261207_000086_content_matrix_pinterest.sql
\ir ../../../supabase/migrations/20261211_000090_matrix_content_creation.sql
\ir ../../../supabase/migrations/20261223_000102_pipeline_two_phases_mugo_ia.sql
\ir ../../../supabase/migrations/20270126_000139_content_matrix_continuity.sql

insert into public.clients values ('a'),('b');
insert into public.studio_content_matrices(id,client_id,week_start,summary,focus) values
('10000000-0000-4000-8000-000000000001','a','2026-12-07','Direção','Interno'),
('10000000-0000-4000-8000-000000000002','b','2026-12-07','Outra','Interno'),
('10000000-0000-4000-8000-000000000003','a','2026-12-07','Legado','Interno');
insert into public.studio_matrix_opportunities(id,matrix_id,client_id,platform,pillar,week,weekday,format,title)
values ('20000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001','a','instagram','Marca',1,1,'imagem','Tema'),
       ('20000000-0000-4000-8000-000000000002','10000000-0000-4000-8000-000000000002','b','instagram','Marca',1,1,'imagem','Outra pauta'),
       ('20000000-0000-4000-8000-000000000003','10000000-0000-4000-8000-000000000003','a','instagram','Marca',1,1,'imagem','Tema legado');
insert into public.studio_calendar_items(id,channel,origin,status,art_url) values
('30000000-0000-4000-8000-000000000001','instagram','matriz','rascunho',null);
\ir ../../../supabase/migrations/20270202000200_000196_matrix_final_review.sql
do $$ begin
  assert not has_function_privilege('anon','public.transition_matrix_review(text,uuid,text,integer,text,uuid,text,text)','execute');
  assert not has_function_privilege('authenticated','public.transition_matrix_review(text,uuid,text,integer,text,uuid,text,text)','execute');
  assert has_function_privilege('service_role','public.transition_matrix_review(text,uuid,text,integer,text,uuid,text,text)','execute');
end $$;
set role service_role;
do $$ declare
  m uuid := '10000000-0000-4000-8000-000000000001';
  o uuid := '20000000-0000-4000-8000-000000000001';
  actor uuid := '40000000-0000-4000-8000-000000000001';
  r jsonb; original jsonb;
begin
  r:=public.transition_matrix_review('a',m,'rascunho',0,'submit',actor,'Ana',null);
  assert r->>'approval_status'='em_revisao';
  assert (r->>'approval_version')::int=1;
  select snapshot into original from public.studio_matrix_approval_events where matrix_id=m and action='enviada';
  assert original->'opportunities'->0->>'title'='Tema';
  update public.studio_matrix_opportunities set status='exportada',calendar_item_id='30000000-0000-4000-8000-000000000001' where id=o;
  r:=public.transition_matrix_review('a',m,'em_revisao',1,'internal_approve',actor,'Ana',null);
  assert r->>'approval_status'='em_aprovacao_final';
  assert (r->>'approval_version')::int=1;
  assert (select count(*)=2 from public.studio_matrix_approval_events where matrix_id=m);
  begin
    perform public.transition_matrix_review('b',m,'em_aprovacao_final',1,'final_approve',actor,'Ana',null);
    raise exception 'cross tenant accepted';
  exception when others then
    if sqlerrm<>'MATRIX_NOT_FOUND' then raise; end if;
  end;
  begin
    perform public.transition_matrix_review('a',m,'em_aprovacao_final',0,'final_approve',actor,'Ana',null);
    raise exception 'stale version accepted';
  exception when others then
    if sqlerrm<>'MATRIX_REVIEW_CHANGED' then raise; end if;
  end;
  -- Direct mutation without parent status reset must still invalidate snapshot.
  update public.studio_matrix_opportunities set title='Alterada' where id=o;
  begin
    perform public.transition_matrix_review('a',m,'em_aprovacao_final',1,'final_approve',actor,'Ana',null);
    raise exception 'changed snapshot accepted';
  exception when others then
    if sqlerrm<>'MATRIX_REVIEW_CHANGED' then raise; end if;
  end;
  update public.studio_matrix_opportunities set title='Tema' where id=o;
  r:=public.transition_matrix_review('a',m,'em_aprovacao_final',1,'final_changes',actor,'Ana','Ajustar temas');
  assert r->>'approval_status'='ajuste_solicitado';
  r:=public.transition_matrix_review('a',m,'ajuste_solicitado',1,'submit',actor,'Ana',null);
  assert (r->>'approval_version')::int=2;
  r:=public.transition_matrix_review('a',m,'em_revisao',2,'internal_approve',actor,'Ana',null);
  r:=public.transition_matrix_review('a',m,'em_aprovacao_final',2,'final_approve',actor,'Ana',null);
  assert r->>'approval_status'='aprovada_final';
  assert (select count(*)=6 from public.studio_matrix_approval_events where matrix_id=m);
  assert (select snapshot=original from public.studio_matrix_approval_events where matrix_id=m and version=1 and action='enviada');
  -- Legacy approval only moves via explicit handoff; same version and snapshot.
  m:='10000000-0000-4000-8000-000000000003';
  r:=public.transition_matrix_review('a',m,'rascunho',0,'submit',actor,'Ana',null);
  update public.studio_content_matrices set approval_status='aprovada' where id=m;
  insert into public.studio_matrix_approval_events(client_id,matrix_id,version,action) values ('a',m,1,'aprovada');
  assert (select approval_status='aprovada' from public.studio_content_matrices where id=m);
  r:=public.transition_matrix_review('a',m,'aprovada',1,'forward_final',actor,'Ana',null);
  assert r->>'approval_status'='em_aprovacao_final';
  assert (r->>'approval_version')::int=1;
end $$;
reset role;
do $$ begin
  assert (select status='rascunho' and art_url is null from public.studio_calendar_items where id='30000000-0000-4000-8000-000000000001');
  assert (select approval_status='rascunho' from public.studio_content_matrices where client_id='b');
end $$;
select 'matrix_final_review_ok';
