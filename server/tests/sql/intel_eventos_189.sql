\set ON_ERROR_STOP on
\ir ../../../supabase/migrations/20270201001700_000189_intel_eventos.sql
\ir ../../../supabase/migrations/20270201001700_000189_intel_eventos.sql
insert into public.intel_insights (client_id, module) values ('ruah', 'eventos');
do $$ begin
  assert (select count(*) from public.intel_insights where module = 'midia_on') = 1;
  assert (select count(*) from public.intel_insights where module = 'eventos') = 1;
  begin
    insert into public.intel_insights (client_id, module) values ('ruah', 'outro');
    raise exception 'módulo inválido entrou';
  exception when check_violation then null;
  end;
end $$;
