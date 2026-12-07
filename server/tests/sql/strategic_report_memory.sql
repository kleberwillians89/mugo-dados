\set ON_ERROR_STOP on
\ir strategic_report_foundation.sql
\ir ../../../supabase/migrations/20270202000700_000201_strategic_report_memory.sql
do $$ begin
 assert (select relrowsecurity from pg_class where oid='public.strategic_report_decisions'::regclass);
 assert not has_table_privilege('anon','public.strategic_report_decisions','select');
 assert not has_table_privilege('authenticated','public.strategic_report_decisions','insert');
 assert has_table_privilege('service_role','public.strategic_report_decisions','select');
 assert has_table_privilege('service_role','public.strategic_report_decisions','insert');
 assert not has_table_privilege('service_role','public.strategic_report_decisions','update');
 assert not has_table_privilege('service_role','public.strategic_report_decisions','delete');
end $$;
set role service_role;
insert into public.strategic_report_decisions(client_id,analysis_id,action_key,decision,recommendation,metric_id,baseline,period_start,period_end,author_id,author_name)
values ('a','10000000-0000-4000-8000-000000000001',repeat('a',64),'adopted','Revisar jornada','orders','{}','2026-11-01','2026-11-30','20000000-0000-4000-8000-000000000001','Ana');
do $$ begin
 begin
 insert into public.strategic_report_decisions(client_id,analysis_id,action_key,decision,recommendation,metric_id,baseline,period_start,period_end,author_id,author_name)
 values ('b','10000000-0000-4000-8000-000000000001',repeat('b',64),'completed','Inválida','orders','{}','2026-11-01','2026-11-30','20000000-0000-4000-8000-000000000002','Bia');
 raise exception 'cross-tenant decision accepted';
 exception when foreign_key_violation then null; end;
 assert (select count(*)=1 from public.strategic_report_decisions);
end $$;
reset role;
select 'strategic_report_memory_ok';
