-- 000229; aditiva e idempotente. Pesquisa de mercado do dia da Mugô IA, por empresa.
-- Antes ficava só na memória do servidor e se perdia a cada reinício (nova pesquisa = novo custo).
-- Só o backend lê e grava. Sem esta migration o código segue como antes (memória).
begin;

create table if not exists public.market_dossiers (
  client_id text primary key references public.clients(id) on delete cascade,
  data jsonb not null check (jsonb_typeof(data) = 'object' and length(data::text) <= 60000),
  fetched_at timestamptz not null default now()
);
alter table public.market_dossiers enable row level security;
revoke all on public.market_dossiers from public, anon, authenticated;
grant select, insert, update, delete on public.market_dossiers to service_role;

notify pgrst, 'reload schema';

commit;
