alter table public.studio_calendar_items
  add column if not exists tiktok_schedule jsonb;

notify pgrst, 'reload schema';
