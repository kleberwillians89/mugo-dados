-- Ativação da inteligência externa (rodar DEPOIS da migration 000186, no SQL Editor do Supabase).
-- Idempotente: pode rodar de novo sem problema.
--
-- Regra de gasto: nenhum fornecedor é chamado sem franquia conhecida, 20% dela fica guardada e não há
-- excedente pago. Tavily, SerpAPI e Firecrawl informam a própria franquia pela API (o sistema lê sozinho
-- na primeira busca e todo dia às 06:07). A Brave não informa, por isso o teto vai fixo abaixo.

begin;

-- 1) Brave: o plano atual dá US$ 5/mês de crédito (~1.000 buscas); passou disso, cobra no cartão.
--    Teto = 1.000 → usamos no máximo 800 por mês e nunca entramos no pago.
update public.intel_providers
   set enabled = true, monthly_limit_units = 1000, min_interval_ms = 600  -- limite de ~2 buscas/s da Brave
 where provider = 'brave';

-- 2) Tavily, SerpAPI e Firecrawl: ligados; franquia lida do próprio fornecedor (monthly_limit_units vazio).
update public.intel_providers set enabled = true
 where provider in ('tavily', 'serpapi', 'firecrawl');

-- 3) Apify: só a Mugô, até irmos para o plano pago. Falha se não achar exatamente uma empresa "Mugô".
do $$
declare
  v_ids text[];
begin
  select array_agg(id) into v_ids from public.clients
   where name ilike 'mug%';
  if coalesce(array_length(v_ids, 1), 0) <> 1 then
    -- Se cair aqui, rode  select id, name from clients order by name;  e troque o filtro acima por  id = '<id da Mugô>'
    -- (é o mesmo valor de MUGO_AGENCY_CLIENT_ID no Render).
    raise exception 'Esperava 1 empresa com nome começando por "Mug", achei %', coalesce(array_length(v_ids, 1), 0);
  end if;
  update public.intel_providers set enabled = true, allowed_client_ids = v_ids where provider = 'apify';
end $$;

commit;

-- Conferência (deve mostrar os 5 ligados, Brave com 1000 e Apify só com o id da Mugô):
select provider, enabled, monthly_limit_units, reported_limit, reported_remaining, allowed_client_ids
  from public.intel_providers order by provider;

-- Quando for para o plano pago do Apify, liberar para todas as empresas:
--   update public.intel_providers set allowed_client_ids = null where provider = 'apify';
-- Desligar um fornecedor na hora:
--   update public.intel_providers set enabled = false where provider = '<nome>';
