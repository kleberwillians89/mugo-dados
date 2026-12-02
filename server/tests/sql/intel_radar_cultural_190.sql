\set ON_ERROR_STOP on
\ir ../../../supabase/migrations/20270201001800_000190_intel_radar_cultural.sql
\ir ../../../supabase/migrations/20270201001800_000190_intel_radar_cultural.sql
insert into public.intel_insights (client_id, module) values ('ruah', 'radar_cultural');
do $$ begin
  assert (select count(*) from public.intel_insights where module = 'eventos') = 1;
  assert (select count(*) from public.intel_insights where module = 'radar_cultural') = 1;
  begin
    insert into public.intel_insights (client_id, module) values ('ruah', 'outro');
    raise exception 'módulo inválido entrou';
  exception when check_violation then null;
  end;
end $$;
