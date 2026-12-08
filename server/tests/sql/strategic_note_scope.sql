\set ON_ERROR_STOP on
\ir strategic_report_foundation.sql
\ir ../../../supabase/migrations/20270202002600_000220_strategic_note_scope.sql
do $$ begin
assert not has_table_privilege('authenticated','public.strategic_report_scoped_notes','select');
assert not has_table_privilege('anon','public.strategic_report_scoped_notes','select');
assert has_table_privilege('service_role','public.strategic_report_scoped_notes','insert');
assert not has_table_privilege('service_role','public.strategic_report_scoped_notes','delete');
assert (select relrowsecurity from pg_class where oid='public.strategic_report_scoped_notes'::regclass);
assert (select count(*) from public.strategic_report_notes)=2;
assert (select count(*) from public.strategic_report_scoped_notes)=0;
end $$;
set role service_role;
do $$ begin
insert into public.strategic_report_scoped_notes(client_id,analysis_id,scope_marker,topic,author_id,author_name,body)
values('a','10000000-0000-4000-8000-000000000001','commercial-report-v1:ga4','market','20000000-0000-4000-8000-000000000001','Ana','Escopo autorizado');
-- Same author/topic legacy write cannot replace or modify scoped contribution.
update public.strategic_report_notes set body='Legado editado' where author_id='20000000-0000-4000-8000-000000000001';
assert (select body='Escopo autorizado' from public.strategic_report_scoped_notes);
insert into public.strategic_report_scoped_notes(client_id,analysis_id,scope_marker,topic,author_id,author_name,body)
values('a','10000000-0000-4000-8000-000000000001','commercial-report-v1:ga4','market','20000000-0000-4000-8000-000000000001','Ana','Revisado')
on conflict(analysis_id,scope_marker,topic,author_id) do update set body=excluded.body;
assert (select body='Revisado' from public.strategic_report_scoped_notes);
assert (select body='Legado editado' from public.strategic_report_notes where author_id='20000000-0000-4000-8000-000000000001');
begin
insert into public.strategic_report_scoped_notes(client_id,analysis_id,scope_marker,topic,author_id,author_name,body)
values('b','10000000-0000-4000-8000-000000000001','commercial-report-v1:ga4','market','20000000-0000-4000-8000-000000000003','Ana','Inválido');
raise exception 'cross tenant accepted';
exception when foreign_key_violation then null; end;
end $$;
reset role;
select 'strategic_note_scope_ok';
