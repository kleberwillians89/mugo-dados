-- LOCAL: NAO APLICADA
begin;
alter table public.intel_insights drop constraint if exists intel_insights_module_check;
alter table public.intel_insights add constraint intel_insights_module_check
  check (module in ('midia_on', 'social_media', 'prospeccao', 'ecommerce', 'eventos', 'radar_cultural', 'benchmarking'));
notify pgrst, 'reload schema';
commit;
