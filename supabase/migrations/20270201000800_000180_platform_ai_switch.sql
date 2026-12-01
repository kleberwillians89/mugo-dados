-- LOCAL: NAO APLICADA. Versao Supabase 20270201000800; independente.
-- Interruptor geral da IA do MUGOVERSO. Com "enabled": false nenhuma chamada a
-- provedores de IA (OpenAI/Claude) sai, para nenhuma empresa; a plataforma segue
-- no modo manual. Leitura e escrita somente pelo backend (service_role).

create table if not exists public.platform_settings (
  key text primary key check (length(key) between 1 and 80),
  value jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now(),
  updated_by uuid
);

alter table public.platform_settings enable row level security;
revoke all on table public.platform_settings from public, anon, authenticated;
grant select, insert, update on table public.platform_settings to service_role;

insert into public.platform_settings (key, value)
values ('ai', '{"enabled": true}'::jsonb)
on conflict (key) do nothing;

notify pgrst, 'reload schema';
