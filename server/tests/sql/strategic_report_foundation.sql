\set ON_ERROR_STOP on
create role anon;
create role authenticated;
create role service_role bypassrls;
create table public.clients(id text primary key);
create table public.ai_analyses(id uuid primary key, client_id text not null references public.clients(id));
insert into public.clients values ('a'),('b');
insert into public.ai_analyses values ('10000000-0000-4000-8000-000000000001','a'),('10000000-0000-4000-8000-000000000002','b');
\ir ../../../supabase/migrations/20270202000600_000200_strategic_report_foundation.sql
do $$ begin
 assert not has_table_privilege('authenticated','public.strategic_report_notes','select');
 assert not has_table_privilege('anon','public.strategic_report_evidence','select');
 assert not has_table_privilege('service_role','public.strategic_report_evidence','update');
 assert has_table_privilege('service_role','public.strategic_report_notes','update');
end $$;
set role service_role;
do $$ begin
 insert into public.strategic_report_evidence(client_id,analysis_id,evidence) values ('a','10000000-0000-4000-8000-000000000001','{"comments":{"status":"no_data"}}');
 begin
   insert into public.strategic_report_evidence(client_id,analysis_id,evidence) values ('a','10000000-0000-4000-8000-000000000002','{}');
   raise exception 'cross-tenant evidence accepted';
 exception when foreign_key_violation then null; end;
 insert into public.strategic_report_notes(client_id,analysis_id,topic,author_id,author_name,body) values
 ('a','10000000-0000-4000-8000-000000000001','market','20000000-0000-4000-8000-000000000001','Ana','Contexto'),
 ('a','10000000-0000-4000-8000-000000000001','market','20000000-0000-4000-8000-000000000002','Bia','Outra visão');
 update public.strategic_report_notes set body='Contexto revisado' where author_id='20000000-0000-4000-8000-000000000001';
 assert (select count(*)=2 from public.strategic_report_notes);
 assert (select body='Outra visão' from public.strategic_report_notes where author_id='20000000-0000-4000-8000-000000000002');
 assert (select evidence->'comments'->>'status'='no_data' from public.strategic_report_evidence);
 begin
   insert into public.strategic_report_notes(client_id,analysis_id,topic,author_id,author_name,body) values
   ('b','10000000-0000-4000-8000-000000000001','market','20000000-0000-4000-8000-000000000003','Outro','Inválido');
   raise exception 'cross-tenant note accepted';
 exception when foreign_key_violation then null; end;
end $$;
reset role;
select 'strategic_report_foundation_ok';
