-- Fixture isolada (PostgreSQL puro): contratos mínimos de Supabase + migration real 000186.
\set ON_ERROR_STOP on
create role anon;
create role authenticated;
create role service_role bypassrls;
create schema auth;
create function auth.uid() returns uuid language sql stable as $$
  select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
grant usage on schema auth to authenticated;
create table public.clients (id text primary key, name text);
create table public.client_memberships (user_id uuid, client_id text);
create table public.platform_admins (user_id uuid primary key);
create function public.is_client_member(p_client_id text) returns boolean language sql stable security definer as $$
  select exists (select 1 from public.client_memberships m where m.client_id = p_client_id and m.user_id = auth.uid()) $$;
create function public.is_platform_admin() returns boolean language sql stable security definer as $$
  select exists (select 1 from public.platform_admins where user_id = auth.uid()) $$;
grant execute on function public.is_client_member(text), public.is_platform_admin() to authenticated;
insert into public.clients values ('ruah','Ruah'), ('roove','Roove');
grant select, insert, delete on public.clients to service_role;
insert into public.client_memberships values ('00000000-0000-4000-8000-0000000000aa', 'ruah');

\ir ../../../supabase/migrations/20270201001400_000186_external_intel.sql
-- Idempotente: aplicar duas vezes não quebra.
\ir ../../../supabase/migrations/20270201001400_000186_external_intel.sql

set role service_role;
do $$
declare r jsonb; ids uuid[] := '{}'; i int;
begin
  -- Fornecedor desligado e franquia desconhecida bloqueiam.
  assert (public.intel_reserve('tavily', null, 1, 'f', 'news') ->> 'reason') = 'provider_disabled';
  update public.intel_providers set enabled = true where provider = 'tavily';
  assert (public.intel_reserve('tavily', null, 1, 'f', 'news') ->> 'reason') = 'limit_unknown';
  assert (public.intel_reserve('tavily', null, 0, 'f', 'news') ->> 'reason') = 'invalid_units';

  -- Franquia 10 → 8 utilizáveis (20% de reserva). Coleta pública (sem empresa) só conta no global.
  update public.intel_providers set monthly_limit_units = 10 where provider = 'tavily';
  for i in 1..8 loop
    r := public.intel_reserve('tavily', null, 1, 'f', 'news');
    assert (r ->> 'ok')::boolean, r::text;
    ids := ids || (r ->> 'id')::uuid;
  end loop;
  assert (public.intel_reserve('tavily', null, 1, 'f', 'news') ->> 'reason') = 'insufficient_credits';
  -- Erro não cobrado devolve a reserva; consumo confirmado não volta.
  assert public.intel_settle(ids[1], 0, false, 'upstream');
  assert not public.intel_settle(ids[1], 1, true);            -- já liquidada
  assert (select last_error_code = 'upstream' from public.intel_providers where provider = 'tavily');
  assert public.intel_settle(ids[2], 1, true);
  assert (public.intel_reserve('tavily', null, 1, 'f', 'news') ->> 'ok')::boolean;
  assert (public.intel_reserve('tavily', null, 1, 'f', 'news') ->> 'reason') = 'insufficient_credits';

  -- Reserva esquecida expira em 15 minutos.
  update public.intel_usage_ledger set created_at = now() - interval '20 minutes' where id = ids[3];
  assert (public.intel_reserve('tavily', null, 1, 'f', 'news') ->> 'ok')::boolean;
  assert (select status = 'released' and error_code = 'expired' from public.intel_usage_ledger where id = ids[3]);
end $$;

do $$
declare r jsonb; i int;
begin
  -- Divisão justa: franquia 100 → 80 utilizáveis → 40 por empresa ativa (2 empresas).
  update public.intel_providers set enabled = true, monthly_limit_units = 100 where provider = 'serpapi';
  r := public.intel_reserve('serpapi', 'ruah', 40, 'clipping', 'news');
  assert (r ->> 'ok')::boolean, r::text;
  assert (public.intel_reserve('serpapi', 'ruah', 1, 'clipping', 'news') ->> 'reason') = 'tenant_limit';
  assert (public.intel_reserve('serpapi', 'roove', 1, 'clipping', 'news') ->> 'ok')::boolean;
  assert (public.intel_reserve('serpapi', 'fantasma', 1, 'clipping', 'news') ->> 'reason') = 'unknown_tenant';

  -- Teto individual menor que a parte justa vale; nunca maior que o orçamento global.
  insert into public.intel_tenant_settings (client_id, monthly_unit_cap) values ('roove', 2);
  assert (public.intel_reserve('serpapi', 'roove', 1, 'clipping', 'news') ->> 'ok')::boolean;
  assert (public.intel_reserve('serpapi', 'roove', 1, 'clipping', 'news') ->> 'reason') = 'tenant_limit';
  -- Franquia 1000 → 800 utilizáveis → 400 por empresa; teto individual enorme é limitado a 400.
  update public.intel_providers set monthly_limit_units = 1000 where provider = 'serpapi';
  update public.intel_tenant_settings set monthly_unit_cap = 1000000 where client_id = 'roove';
  r := public.intel_reserve('serpapi', 'roove', 399, 'clipping', 'news');
  assert (r ->> 'reason') = 'tenant_limit' and (r ->> 'cap')::int = 400, r::text;
  assert (public.intel_reserve('serpapi', 'roove', 398, 'clipping', 'news') ->> 'ok')::boolean;

  -- Empresa desligada não consome; as demais passam a dividir entre menos empresas.
  update public.intel_tenant_settings set enabled = false where client_id = 'roove';
  assert (public.intel_reserve('serpapi', 'roove', 1, 'clipping', 'news') ->> 'reason') = 'tenant_disabled';
  assert public.intel_active_tenants() = 1;
  -- Ruah já usou 40 de 400; com uma empresa só ativa, a parte justa dela vira 800.
  assert (public.intel_reserve('serpapi', 'ruah', 361, 'clipping', 'news') ->> 'reason') = 'insufficient_credits';
  assert (public.intel_reserve('serpapi', 'ruah', 360, 'clipping', 'news') ->> 'ok')::boolean;
  update public.intel_tenant_settings set enabled = true where client_id = 'roove';

  -- Saldo do fornecedor manda quando é menor: mantém 20% dele intocado.
  update public.intel_providers set enabled = true, monthly_limit_units = 1000 where provider = 'firecrawl';
  perform public.intel_report_quota('firecrawl', 210, 1000, null);
  for i in 1..10 loop
    assert (public.intel_reserve('firecrawl', null, 1, 'leitura', 'page') ->> 'ok')::boolean;
  end loop;
  assert (public.intel_reserve('firecrawl', null, 1, 'leitura', 'page') ->> 'source') = 'provider_balance';

  -- Sem franquia configurada, vale a informada pelo fornecedor (500 → 400 utilizáveis).
  update public.intel_providers set enabled = true where provider = 'apify';
  assert (public.intel_reserve('apify', 'ruah', 1, 'f', 'social') ->> 'reason') = 'limit_unknown';
  perform public.intel_report_quota('apify', 500, 500, null);
  -- Lista de empresas permitidas: Apify só na Mugô.
  insert into public.clients values ('mugo', 'Mugô');
  update public.intel_providers set allowed_client_ids = array['mugo'] where provider = 'apify';
  assert (public.intel_reserve('apify', 'ruah', 1, 'f', 'social') ->> 'reason') = 'tenant_not_allowed';
  assert (public.intel_reserve('apify', null, 1, 'f', 'social') ->> 'reason') = 'tenant_not_allowed';
  r := public.intel_reserve('apify', 'mugo', 1, 'f', 'social');
  assert (r ->> 'ok')::boolean and (r ->> 'usable')::int = 400, r::text;
  update public.intel_providers set allowed_client_ids = null, reported_remaining = null, reported_limit = null where provider = 'apify';
  delete from public.intel_usage_ledger where provider = 'apify';
  delete from public.clients where id = 'mugo';

  -- Controle de frequência.
  update public.intel_providers set enabled = true, monthly_limit_units = 100, min_interval_ms = 60000 where provider = 'brave';
  r := public.intel_reserve('brave', null, 1, 'f', 'market');
  assert (r ->> 'ok')::boolean, r::text;
  assert (public.intel_reserve('brave', null, 1, 'f', 'market') ->> 'reason') = 'frequency_limit';
end $$;

do $$
declare r jsonb;
begin
  -- Experiência gratuita: clipping 2x por semana, sem linha de configuração (empresa nova).
  assert (public.intel_claim_feature('ruah', 'clipping_runs_per_week') ->> 'ok')::boolean;
  r := public.intel_claim_feature('ruah', 'clipping_runs_per_week');
  assert (r ->> 'remaining')::int = 0, r::text;
  assert (public.intel_claim_feature('ruah', 'clipping_runs_per_week') ->> 'reason') = 'tenant_limit';
  assert (public.intel_claim_feature('ruah', 'nao_existe_per_week') ->> 'reason') = 'limit_unknown';
  assert (public.intel_claim_feature('ruah', 'drop table') ->> 'reason') = 'invalid_limit_key';
  -- Limite próprio da empresa sobrepõe o do plano.
  insert into public.intel_tenant_settings (client_id, limits) values ('ruah', '{"manual_searches_per_month": 1}')
    on conflict (client_id) do update set limits = excluded.limits;
  assert (public.intel_claim_feature('ruah', 'manual_searches_per_month') ->> 'ok')::boolean;
  assert (public.intel_claim_feature('ruah', 'manual_searches_per_month') ->> 'reason') = 'tenant_limit';
  assert (public.intel_claim_feature('roove', 'manual_searches_per_month') ->> 'ok')::boolean;

  -- Agendamentos: cada vencido é pego por uma execução só.
  insert into public.intel_schedules (client_id, feature, cadence, next_run_at) values
    ('ruah', 'clipping', 'twice_weekly', now() - interval '1 minute'),
    ('roove', 'clipping', 'twice_weekly', now() + interval '1 day');
  assert (select count(*) from public.intel_claim_due_schedules(10)) = 1;
  assert (select count(*) from public.intel_claim_due_schedules(10)) = 0;

  insert into public.intel_results (client_id, feature, need, url_hash, title, url, collected_at, provider) values
    ('ruah', 'clipping', 'news', 'h1', 'Notícia Ruah', 'https://a.com/1', now(), 'serpapi'),
    ('roove', 'clipping', 'news', 'h1', 'Notícia Roove', 'https://a.com/1', now(), 'serpapi');
  begin
    insert into public.intel_results (client_id, feature, need, url_hash, title, url, collected_at, provider)
    values ('ruah', 'clipping', 'news', 'h2', 'Inseguro', 'http://a.com', now(), 'x');
    raise exception 'URL sem https entrou';
  exception when check_violation then null;
  end;
end $$;
reset role;

-- Isolamento multiempresa (RLS): membro da Ruah só enxerga a Ruah; anônimo não vê nada.
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-4000-8000-0000000000aa', false);
do $$ begin
  assert (select count(*) from public.intel_results) = 1;
  assert (select bool_and(client_id = 'ruah') from public.intel_results);
  assert (select count(*) from public.intel_feature_usage where client_id = 'roove') = 0;
  begin
    perform public.intel_reserve('serpapi', 'ruah', 1, 'f', 'news');
    raise exception 'authenticated conseguiu reservar crédito';
  exception when insufficient_privilege then null;
  end;
  begin
    insert into public.intel_results (client_id, feature, need, url_hash, title, url, collected_at, provider)
    values ('ruah', 'x', 'news', 'h9', 't', 'https://a.com/9', now(), 'x');
    raise exception 'authenticated conseguiu escrever';
  exception when insufficient_privilege then null;
  end;
  begin
    perform 1 from public.intel_usage_ledger;
    raise exception 'authenticated leu o razão global';
  exception when insufficient_privilege then null;
  end;
end $$;
select set_config('request.jwt.claim.sub', '00000000-0000-4000-8000-0000000000bb', false);
do $$ begin
  assert (select count(*) from public.intel_results) = 0;
end $$;
reset role;
set role anon;
do $$ begin
  begin
    perform 1 from public.intel_results;
    raise exception 'anon leu resultados';
  exception when insufficient_privilege then null;
  end;
end $$;
reset role;
\echo 'external_intel.sql: OK'
