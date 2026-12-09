\set ON_ERROR_STOP on
-- Dedicated throwaway PostgreSQL database; existing Supabase roles required.
-- Minimal fixture matches relevant production column types (metadata checked).
create table public.clients(id text primary key);
create table public.studio_calendar_items(
 id uuid primary key, client_id text not null references public.clients(id), status text not null,
 updated_at timestamptz not null, reviewed_at timestamptz, reviewed_by text, deleted_at timestamptz,
 scheduled_at timestamptz not null, channel text,format text,pillar text,title text,hook text,caption_draft text,art_url text,
 internal_note text,review_note text,reels_options jsonb,collaborators text[],product_tags jsonb);
create table public.studio_approval_requests(
 id uuid primary key,client_id text not null references public.clients(id),item_ids uuid[],status text,expires_at timestamptz);
create table public.studio_approval_events(
 id uuid primary key,request_id uuid references public.studio_approval_requests(id),
 client_id text references public.clients(id),item_id uuid references public.studio_calendar_items(id),
 action text,reviewer_name text,comment text);
grant all on public.clients,public.studio_calendar_items,public.studio_approval_requests,public.studio_approval_events to service_role;
\ir ../../../supabase/migrations/20270202003200_000226_final_piece_evidence.sql
do $$ begin
 assert (select relrowsecurity from pg_class where oid='public.studio_final_piece_evidence'::regclass);
 assert not has_table_privilege('anon','public.studio_final_piece_evidence','select');
 assert not has_table_privilege('authenticated','public.studio_final_piece_evidence','select,insert,update,delete');
 assert not has_function_privilege('anon','public.record_final_piece_evidence(text,uuid,timestamptz,timestamptz,timestamptz,text,uuid,uuid,text)','execute');
 assert not has_function_privilege('authenticated','public.record_final_piece_evidence(text,uuid,timestamptz,timestamptz,timestamptz,text,uuid,uuid,text)','execute');
 assert has_function_privilege('service_role','public.record_final_piece_evidence(text,uuid,timestamptz,timestamptz,timestamptz,text,uuid,uuid,text)','execute');
end $$;
set role service_role;
do $$
declare
 i uuid := '11111111-1111-4111-8111-111111111111';
 actor uuid := '22222222-2222-4222-8222-222222222222';
 ev uuid := '33333333-3333-4333-8333-333333333333';
 req uuid := '44444444-4444-4444-8444-444444444444';
 foreign_req uuid := '55555555-5555-4555-8555-555555555555';
 v timestamptz := '2027-02-01 10:00:00+00';
 d timestamptz := '2027-02-01 10:01:00+00';
 c timestamptz := '2027-02-01 10:01:01+00';
begin
 insert into public.clients values('a'),('b');
 insert into public.studio_calendar_items(id,client_id,status,updated_at,scheduled_at,channel,format,title,caption_draft,art_url,internal_note)
 values(i,'a','em_revisao',v,'2027-02-04 10:00:00+00','instagram','imagem','Pauta','Original','https://example.invalid/a.jpg','private');
 insert into public.studio_approval_requests values(req,'a',array[i],'aberto','2027-03-01'),(foreign_req,'b',array[i],'aberto','2027-03-01');
 update public.studio_calendar_items set status='aprovado',reviewed_at=d,reviewed_by=actor::text,updated_at=c where id=i;
 assert (select count(*)=0 from public.studio_final_piece_evidence); -- no inference from generic status
 assert not public.record_final_piece_evidence('b',i,v,c,d,'approved',actor,null,null);
 assert not public.record_final_piece_evidence('a',i,v,v,d,'approved',actor,null,null); -- stale commit
 assert not public.record_final_piece_evidence('a',i,v,c,d,'approved',null,null,null);
 assert not public.record_final_piece_evidence('a',i,v,c,d,'changes',actor,null,'comment');
 assert public.record_final_piece_evidence('a',i,v,c,d,'approved',actor,null,null);
 assert public.record_final_piece_evidence('a',i,v,c,d,'approved',actor,null,null);
 assert (select count(*)=1 and bool_and(snapshot->>'caption_draft'='Original' and not (snapshot?'internal_note'))
         from public.studio_final_piece_evidence);
 update public.studio_calendar_items set status='publicado',updated_at=c+interval '1 second' where id=i;
 assert (select count(*)=1 from public.studio_final_piece_evidence where invalidated_at is null);
 update public.studio_calendar_items set caption_draft='Edited',updated_at=c+interval '2 seconds' where id=i;
 update public.studio_calendar_items set caption_draft='Original',updated_at=c+interval '3 seconds' where id=i;
 assert (select count(*)=0 from public.studio_final_piece_evidence where invalidated_at is null);
 -- A new final link decision has its own event. Foreign event/request cannot qualify.
 v:=c+interval '3 seconds'; d:=c+interval '1 minute'; c:=d+interval '1 second';
 update public.studio_calendar_items set status='rejeitado',reviewed_by='cliente:Declared',reviewed_at=d,updated_at=c where id=i;
 insert into public.studio_approval_events values(ev,foreign_req,'b',i,'ajuste_solicitado','Declared','Adjust');
 assert not public.record_final_piece_evidence('a',i,v,c,d,'changes',null,ev,'Adjust');
 update public.studio_approval_events set client_id='a',request_id=foreign_req where id=ev;
 assert not public.record_final_piece_evidence('a',i,v,c,d,'changes',null,ev,'Adjust');
 update public.studio_approval_events set request_id=req,reviewer_name='Other' where id=ev;
 assert not public.record_final_piece_evidence('a',i,v,c,d,'changes',null,ev,'Adjust');
 update public.studio_approval_events set reviewer_name='Declared' where id=ev;
 assert public.record_final_piece_evidence('a',i,v,c,d,'changes',null,ev,'ignored');
 assert (select count(*)=1 and bool_and(authority='delegated_link' and actor_id is null and comment='Adjust')
         from public.studio_final_piece_evidence where invalidated_at is null);
 update public.studio_calendar_items set review_note='Other note' where id=i;
 assert (select count(*)=0 from public.studio_final_piece_evidence where invalidated_at is null);
 -- A previously invalidated decision cannot be resurrected by calling RPC again.
 assert not public.record_final_piece_evidence('a',i,v,c,d,'changes',null,ev,'ignored');
 update public.studio_calendar_items set deleted_at=now() where id=i;
 assert not public.record_final_piece_evidence('a',i,v,c,d,'changes',null,ev,'ignored');
end $$;
reset role;
select 'final_piece_evidence_ok';
