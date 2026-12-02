-- LOCAL: NAO APLICADA. 000188; depende de 000186 (intel). Usa 000181 (prospecting_companies) só se existir. Aditiva e idempotente.
-- Inteligência externa nos módulos (PR 4/5): recomendações por módulo (Mídia On, Social Media, Prospecção,
-- E-commerce) guardadas por empresa e reaproveitadas pelos demais módulos sem nova pesquisa.

begin;

create table if not exists public.intel_insights (
  id uuid primary key default gen_random_uuid(),
  client_id text not null references public.clients(id) on delete cascade,
  module text not null check (module in ('midia_on', 'social_media', 'prospeccao', 'ecommerce')),
  summary text check (summary is null or length(summary) <= 1200),
  recommendations jsonb not null default '[]'::jsonb,
  sources jsonb not null default '[]'::jsonb,
  search_status text,
  created_by uuid,
  created_at timestamptz not null default now()
);
create index if not exists intel_insights_client_idx on public.intel_insights (client_id, module, created_at desc);

alter table public.intel_insights enable row level security;
revoke all on public.intel_insights from public, anon, authenticated;
grant select, insert, update, delete on public.intel_insights to service_role;
grant select on public.intel_insights to authenticated;
drop policy if exists intel_insights_member_read on public.intel_insights;
create policy intel_insights_member_read on public.intel_insights for select to authenticated
  using (public.is_client_member(client_id) or public.is_platform_admin());

-- Prospecção qualificada: fonte, nota de aderência e justificativa (sem dado pessoal).
-- Só se a tabela da Prospecção (000181) já existir; sem ela, esta parte é pulada e roda de novo quando
-- a 000181 for aplicada (basta rodar esta migration outra vez: é idempotente).
do $$
begin
  if to_regclass('public.prospecting_companies') is not null then
    alter table public.prospecting_companies
      add column if not exists source_url text check (source_url is null or (source_url ~ '^https://' and length(source_url) <= 2048)),
      add column if not exists fit_score integer check (fit_score is null or fit_score between 0 and 100),
      add column if not exists justification text check (justification is null or length(justification) <= 700),
      add column if not exists origin text check (origin is null or length(origin) <= 40);
  end if;
end $$;

notify pgrst, 'reload schema';

commit;
