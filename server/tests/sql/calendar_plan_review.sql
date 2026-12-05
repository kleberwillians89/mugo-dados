\set ON_ERROR_STOP on
-- Minimal isolated fixture; the real production migration runs unchanged.
create role anon;
create role authenticated;
create role service_role bypassrls;
create table public.clients(id text primary key);
create table public.studio_calendar_items(id uuid primary key,client_id text,title text,channel text,format text,pillar text,scheduled_at timestamptz,deleted_at timestamptz,status text,caption_draft text,art_url text);
grant select,update on public.studio_calendar_items to service_role;
insert into public.clients values ('a'),('b');
insert into public.studio_calendar_items values
('10000000-0000-4000-8000-000000000001','a','Tema','instagram','imagem','Marca','2026-12-07T19:00:00-03:00',null,'rascunho','Legenda','https://example.test/art'),
('10000000-0000-4000-8000-000000000002','a','Virada','instagram','stories','Marca','2026-12-31T23:00:00-03:00',null,'aprovado',null,null),
('10000000-0000-4000-8000-000000000003','b','Outra empresa','instagram','imagem','Marca','2026-12-07T19:00:00-03:00',null,'rascunho',null,null),
('10000000-0000-4000-8000-000000000004','a','Janeiro','instagram','imagem','Marca','2027-01-01T00:00:00-03:00',null,'rejeitado',null,null),
('10000000-0000-4000-8000-000000000005','a','Excluído','instagram','imagem','Marca','2026-12-07T19:00:00-03:00',now(),'rascunho',null,null);
\ir ../../../supabase/migrations/20270202000500_000199_calendar_plan_review.sql
do $$ begin
 assert not has_table_privilege('authenticated','public.studio_calendar_plan_reviews','select');
 assert not has_function_privilege('anon','public.transition_calendar_plan(text,date,date,text,integer,uuid,text,text)','execute');
 assert has_function_privilege('service_role','public.transition_calendar_plan(text,date,date,text,integer,uuid,text,text)','execute');
end $$;
set role service_role;
do $$ declare
  r jsonb; first_snapshot jsonb; actor uuid:='20000000-0000-4000-8000-000000000001';
  item uuid:='10000000-0000-4000-8000-000000000001';
begin
  r:=public.transition_calendar_plan('a','2026-12-01','2027-01-01','submit',0,actor,'Ana',null);
  assert r->>'status'='internal_review' and jsonb_array_length(r->'snapshot')=2;
  first_snapshot:=r->'snapshot';
  assert first_snapshot->0->>'time'='19:00';
  assert first_snapshot->1->>'day'='2026-12-31';
  assert not (first_snapshot->0 ? 'caption_draft');
  begin
    perform public.transition_calendar_plan('a','2026-12-01','2027-01-01','forward',1,actor,'Ana',null);
    raise exception 'skipped internal';
  exception when others then if sqlerrm<>'PLAN_STAGE_INVALID' then raise; end if; end;
  r:=public.transition_calendar_plan('a','2026-12-01','2027-01-01','internal_approve',1,actor,'Ana',null);
  assert r->>'status'='internal_approved';
  r:=public.transition_calendar_plan('a','2026-12-01','2027-01-01','forward',1,actor,'Ana',null);
  assert r->>'status'='final_review' and r->'snapshot'=first_snapshot;
  update public.studio_calendar_items set caption_draft='Legenda editada' where id=item;
  r:=public.transition_calendar_plan('a','2026-12-01','2027-01-01','final_approve',1,actor,'Cliente',null);
  assert r->>'status'='approved';
  update public.studio_calendar_items set scheduled_at='2026-12-08T19:00:00-03:00' where id=item;
  r:=public.transition_calendar_plan('a','2026-12-01','2027-01-01','submit',1,actor,'Ana',null);
  assert r->>'status'='internal_review' and r->>'version'='2';
  assert r->'history'->0->'snapshot'=first_snapshot;
  begin
    perform public.transition_calendar_plan('a','2026-12-01','2027-01-01','internal_approve',1,actor,'Ana',null);
    raise exception 'stale version accepted';
  exception when others then if sqlerrm<>'PLAN_CHANGED' then raise; end if; end;
  update public.studio_calendar_items set title='Editado após envio' where id=item;
  begin
    perform public.transition_calendar_plan('a','2026-12-01','2027-01-01','internal_approve',2,actor,'Ana',null);
    raise exception 'stale snapshot accepted';
  exception when others then if sqlerrm<>'PLAN_CHANGED' then raise; end if; end;
  r:=public.transition_calendar_plan('a','2026-12-28','2027-01-04','submit',0,actor,'Ana',null);
  assert jsonb_array_length(r->'snapshot')=2;
  assert r->'snapshot'->1->>'day'='2027-01-01';
  r:=public.transition_calendar_plan('a','2026-12-28','2027-01-04','internal_changes',1,actor,'Ana','Mudar data');
  assert r->>'status'='changes';
  assert (select status='rascunho' and caption_draft='Legenda editada' and art_url='https://example.test/art' from public.studio_calendar_items where id=item);
  assert (select status='aprovado' from public.studio_calendar_items where id='10000000-0000-4000-8000-000000000002');
  assert (select count(*)=0 from public.studio_calendar_plan_reviews where client_id='b');
end $$;
reset role;
select 'calendar_plan_review_ok';
