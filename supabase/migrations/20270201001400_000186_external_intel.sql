-- LOCAL: NAO APLICADA. 000186; depende só de public.clients, client_memberships e is_client_member/
-- is_platform_admin (000001/000027). Independente de 182–185.
--
-- Inteligência externa (PR 2): franquia por fornecedor, reserva ATÔMICA de crédito antes de cada
-- chamada (20% de reserva de segurança, limite desconhecido = bloqueado, sem excedente), limites por
-- empresa e por plano, histórico de execuções, resultados por empresa (RLS) e agendamentos.
--
-- Escrita só pelo backend (service_role). Membro da empresa lê só os resultados/consumo da própria
-- empresa; super admin lê tudo. Coleta pública compartilhada não carrega client_id.

begin;

-- ------------------------------------------------------------------ fornecedores e franquia
create table if not exists public.intel_providers (
  provider text primary key check (provider in ('brave','tavily','serpapi','firecrawl','apify')),
  enabled boolean not null default false,
  unit text not null default 'request',
  monthly_limit_units integer check (monthly_limit_units is null or monthly_limit_units >= 0),
  safety_reserve_pct smallint not null default 20 check (safety_reserve_pct between 20 and 100),
  cycle_anchor_day smallint not null default 1 check (cycle_anchor_day between 1 and 28),
  reported_limit integer,
  reported_remaining integer,
  reported_at timestamptz,
  renews_at timestamptz,
  min_interval_ms integer not null default 0 check (min_interval_ms between 0 and 600000),
  allow_persist boolean not null default false,
  allow_cross_tenant boolean not null default false,
  -- Preenchido = só essas empresas podem usar o fornecedor (ex.: Apify só na Mugô até o plano pago).
  allowed_client_ids text[],
  last_call_at timestamptz,
  last_error_code text,
  last_error_at timestamptz,
  updated_at timestamptz not null default now(),
  updated_by uuid
);

insert into public.intel_providers (provider, unit) values
  ('brave','request'), ('tavily','credit'), ('serpapi','search'), ('firecrawl','credit'), ('apify','usd_cent')
on conflict (provider) do nothing;

-- ------------------------------------------------------------------ planos e empresas
-- Reaplicação sobre versão anterior desta migration (sem a coluna).
alter table public.intel_providers add column if not exists allowed_client_ids text[];

create table if not exists public.intel_plan_limits (
  plan text primary key check (length(plan) between 1 and 40),
  limits jsonb not null,
  updated_at timestamptz not null default now()
);

insert into public.intel_plan_limits (plan, limits) values
  ('gratuito', '{"clipping_runs_per_week": 2, "references_per_week": 10, "manual_searches_per_month": 5,
                 "competitor_analyses_per_month": 2, "recommendations_per_week": 5}'::jsonb)
on conflict (plan) do nothing;

-- Sem linha = empresa ativa no plano gratuito (vale para as atuais e as futuras).
create table if not exists public.intel_tenant_settings (
  client_id text primary key references public.clients(id) on delete cascade,
  enabled boolean not null default true,
  plan text not null default 'gratuito' references public.intel_plan_limits(plan),
  limits jsonb not null default '{}'::jsonb,
  monthly_unit_cap integer check (monthly_unit_cap is null or monthly_unit_cap >= 0),
  updated_at timestamptz not null default now(),
  updated_by uuid
);

-- ------------------------------------------------------------------ consumo
create table if not exists public.intel_usage_ledger (
  id uuid primary key default gen_random_uuid(),
  provider text not null references public.intel_providers(provider),
  client_id text references public.clients(id) on delete set null,
  feature text not null check (length(feature) between 1 and 80),
  need text not null check (length(need) between 1 and 40),
  query_hash text,
  units_reserved integer not null check (units_reserved > 0),
  units_used integer check (units_used is null or units_used >= 0),
  status text not null default 'reserved' check (status in ('reserved','committed','released')),
  cycle_start date not null,
  error_code text,
  created_at timestamptz not null default now(),
  settled_at timestamptz
);
create index if not exists intel_usage_ledger_cycle_idx on public.intel_usage_ledger (provider, cycle_start, status);
create index if not exists intel_usage_ledger_client_idx on public.intel_usage_ledger (client_id, cycle_start);
create index if not exists intel_usage_ledger_open_idx on public.intel_usage_ledger (provider, created_at) where status = 'reserved';

create table if not exists public.intel_feature_usage (
  id uuid primary key default gen_random_uuid(),
  client_id text not null references public.clients(id) on delete cascade,
  limit_key text not null,
  period_key text not null,
  ref text,
  created_at timestamptz not null default now()
);
create index if not exists intel_feature_usage_idx on public.intel_feature_usage (client_id, limit_key, period_key);

-- ------------------------------------------------------------------ histórico, cache e resultados
create table if not exists public.intel_runs (
  id uuid primary key default gen_random_uuid(),
  client_id text references public.clients(id) on delete set null,
  feature text not null,
  need text not null,
  query_hash text,
  status text not null,
  provider text,
  providers_tried jsonb not null default '[]'::jsonb,
  items_count integer not null default 0,
  elapsed_ms integer,
  created_at timestamptz not null default now()
);
create index if not exists intel_runs_recent_idx on public.intel_runs (created_at desc);
create index if not exists intel_runs_client_idx on public.intel_runs (client_id, created_at desc);

-- Só resultado de consulta PÚBLICA (sem client_id) e só de fornecedor com allow_persist.
create table if not exists public.intel_query_cache (
  query_hash text primary key,
  need text not null,
  provider text not null references public.intel_providers(provider),
  status text not null,
  items jsonb not null default '[]'::jsonb,
  fetched_at timestamptz not null default now(),
  expires_at timestamptz not null
);
create index if not exists intel_query_cache_expiry_idx on public.intel_query_cache (expires_at);

create table if not exists public.intel_results (
  id uuid primary key default gen_random_uuid(),
  client_id text not null references public.clients(id) on delete cascade,
  feature text not null,
  need text not null,
  url_hash text not null,
  title text not null check (length(title) between 1 and 300),
  url text not null check (url ~ '^https://' and length(url) <= 2048),
  source_name text,
  author text,
  published_at timestamptz,
  collected_at timestamptz not null,
  snippet text,
  provider text not null,
  query_hash text,
  ai_summary text,
  relevance_reason text,
  recommended_action text,
  status text not null default 'novo' check (status in ('novo','salvo','descartado','encaminhado')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (client_id, feature, url_hash)
);
create index if not exists intel_results_client_idx on public.intel_results (client_id, feature, collected_at desc);

create table if not exists public.intel_schedules (
  client_id text not null references public.clients(id) on delete cascade,
  feature text not null,
  cadence text not null check (cadence in ('daily','twice_weekly','weekly','monthly')),
  enabled boolean not null default true,
  next_run_at timestamptz not null default now(),
  last_run_at timestamptz,
  locked_until timestamptz,
  primary key (client_id, feature)
);
create index if not exists intel_schedules_due_idx on public.intel_schedules (next_run_at) where enabled;

-- ------------------------------------------------------------------ RLS
alter table public.intel_providers enable row level security;
alter table public.intel_plan_limits enable row level security;
alter table public.intel_tenant_settings enable row level security;
alter table public.intel_usage_ledger enable row level security;
alter table public.intel_feature_usage enable row level security;
alter table public.intel_runs enable row level security;
alter table public.intel_query_cache enable row level security;
alter table public.intel_results enable row level security;
alter table public.intel_schedules enable row level security;

revoke all on public.intel_providers, public.intel_plan_limits, public.intel_tenant_settings,
  public.intel_usage_ledger, public.intel_feature_usage, public.intel_runs, public.intel_query_cache,
  public.intel_results, public.intel_schedules from public, anon, authenticated;

grant select, insert, update, delete on public.intel_providers, public.intel_plan_limits,
  public.intel_tenant_settings, public.intel_usage_ledger, public.intel_feature_usage, public.intel_runs,
  public.intel_query_cache, public.intel_results, public.intel_schedules to service_role;

-- Leitura pelo app: só a própria empresa (membro) ou super admin. Nada de escrita direta.
grant select on public.intel_results, public.intel_tenant_settings, public.intel_feature_usage to authenticated;

drop policy if exists intel_results_member_read on public.intel_results;
create policy intel_results_member_read on public.intel_results for select to authenticated
  using (public.is_client_member(client_id) or public.is_platform_admin());

drop policy if exists intel_tenant_settings_member_read on public.intel_tenant_settings;
create policy intel_tenant_settings_member_read on public.intel_tenant_settings for select to authenticated
  using (public.is_client_member(client_id) or public.is_platform_admin());

drop policy if exists intel_feature_usage_member_read on public.intel_feature_usage;
create policy intel_feature_usage_member_read on public.intel_feature_usage for select to authenticated
  using (public.is_client_member(client_id) or public.is_platform_admin());

-- ------------------------------------------------------------------ funções
create or replace function public.intel_cycle_start(p_anchor smallint, p_now timestamptz default now())
returns date language sql immutable as $$
  select case
    when extract(day from (p_now at time zone 'UTC'))::int >= p_anchor
      then (date_trunc('month', p_now at time zone 'UTC')::date + (p_anchor - 1))
    else ((date_trunc('month', p_now at time zone 'UTC') - interval '1 month')::date + (p_anchor - 1))
  end
$$;

-- Empresas que dividem a franquia: todas, menos as desligadas.
create or replace function public.intel_active_tenants()
returns integer language sql stable security definer set search_path = public as $$
  select count(*)::int from public.clients c
  left join public.intel_tenant_settings s on s.client_id = c.id
  where coalesce(s.enabled, true)
$$;

create or replace function public.intel_reserve(
  p_provider text, p_client_id text, p_units integer, p_feature text, p_need text, p_query_hash text default null
) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_p public.intel_providers%rowtype;
  v_cycle date;
  v_used bigint;
  v_usable bigint;
  v_since bigint;
  v_floor bigint;
  v_tenants integer;
  v_fair bigint;
  v_cap bigint;
  v_tenant_used bigint;
  v_tenant_enabled boolean;
  v_tenant_cap integer;
  v_id uuid;
  v_limit bigint;
begin
  if p_units is null or p_units <= 0 or p_units > 100000 then
    return jsonb_build_object('ok', false, 'reason', 'invalid_units');
  end if;

  -- Linha do fornecedor travada: reservas concorrentes do mesmo fornecedor são serializadas.
  select * into v_p from public.intel_providers where provider = p_provider for update;
  if not found or not v_p.enabled then
    return jsonb_build_object('ok', false, 'reason', 'provider_disabled');
  end if;
  -- Franquia: a configurada pela equipe; sem ela, a informada pelo próprio fornecedor (intel_report_quota).
  v_limit := coalesce(v_p.monthly_limit_units, v_p.reported_limit);
  if v_limit is null then
    return jsonb_build_object('ok', false, 'reason', 'limit_unknown');
  end if;
  if v_p.allowed_client_ids is not null and (p_client_id is null or not (p_client_id = any (v_p.allowed_client_ids))) then
    return jsonb_build_object('ok', false, 'reason', 'tenant_not_allowed');
  end if;
  if v_p.min_interval_ms > 0 and v_p.last_call_at is not null
     and now() - v_p.last_call_at < make_interval(secs => v_p.min_interval_ms / 1000.0) then
    return jsonb_build_object('ok', false, 'reason', 'frequency_limit');
  end if;

  if p_client_id is not null then
    select s.enabled, s.monthly_unit_cap into v_tenant_enabled, v_tenant_cap
      from public.intel_tenant_settings s where s.client_id = p_client_id;
    if not exists (select 1 from public.clients where id = p_client_id) then
      return jsonb_build_object('ok', false, 'reason', 'unknown_tenant');
    end if;
    if v_tenant_enabled is false then
      return jsonb_build_object('ok', false, 'reason', 'tenant_disabled');
    end if;
  end if;

  -- Reserva esquecida (processo caiu no meio) volta para o saldo após 15 minutos.
  update public.intel_usage_ledger set status = 'released', settled_at = now(), error_code = 'expired'
   where provider = p_provider and status = 'reserved' and created_at < now() - interval '15 minutes';

  v_cycle := public.intel_cycle_start(v_p.cycle_anchor_day);
  select coalesce(sum(case when status = 'reserved' then units_reserved else coalesce(units_used, 0) end), 0)
    into v_used
    from public.intel_usage_ledger
   where provider = p_provider and cycle_start = v_cycle and status in ('reserved', 'committed');

  v_usable := floor(v_limit * (100 - v_p.safety_reserve_pct) / 100.0);
  if v_used + p_units > v_usable then
    return jsonb_build_object('ok', false, 'reason', 'insufficient_credits', 'usable', v_usable, 'used', v_used);
  end if;

  -- Saldo informado pelo próprio fornecedor também precisa manter a reserva de segurança.
  if v_p.reported_remaining is not null and v_p.reported_at is not null then
    select coalesce(sum(case when status = 'reserved' then units_reserved else coalesce(units_used, 0) end), 0)
      into v_since
      from public.intel_usage_ledger
     where provider = p_provider and created_at >= v_p.reported_at and status in ('reserved', 'committed');
    v_floor := ceil(coalesce(v_p.reported_limit, v_limit) * v_p.safety_reserve_pct / 100.0);
    if v_p.reported_remaining - v_since - p_units < v_floor then
      return jsonb_build_object('ok', false, 'reason', 'insufficient_credits', 'source', 'provider_balance');
    end if;
  end if;

  -- Divisão justa entre empresas ativas; teto individual nunca passa do orçamento global.
  if p_client_id is not null then
    v_tenants := greatest(public.intel_active_tenants(), 1);
    v_fair := floor(v_usable / v_tenants::numeric);
    v_cap := least(v_fair, coalesce(v_tenant_cap, v_fair));
    select coalesce(sum(case when status = 'reserved' then units_reserved else coalesce(units_used, 0) end), 0)
      into v_tenant_used
      from public.intel_usage_ledger
     where provider = p_provider and cycle_start = v_cycle and client_id = p_client_id
       and status in ('reserved', 'committed');
    if v_tenant_used + p_units > v_cap then
      return jsonb_build_object('ok', false, 'reason', 'tenant_limit', 'cap', v_cap, 'used', v_tenant_used);
    end if;
  end if;

  insert into public.intel_usage_ledger (provider, client_id, feature, need, query_hash, units_reserved, cycle_start)
  values (p_provider, p_client_id, left(coalesce(p_feature, 'intel'), 80), left(coalesce(p_need, 'market'), 40),
          left(p_query_hash, 64), p_units, v_cycle)
  returning id into v_id;
  update public.intel_providers set last_call_at = now() where provider = p_provider;
  return jsonb_build_object('ok', true, 'id', v_id, 'usable', v_usable, 'used', v_used + p_units);
end
$$;

create or replace function public.intel_settle(
  p_id uuid, p_units_used integer, p_ok boolean, p_error_code text default null
) returns boolean
language plpgsql security definer set search_path = public as $$
declare
  v_provider text;
begin
  update public.intel_usage_ledger
     set status = case when coalesce(p_units_used, 0) > 0 then 'committed' else 'released' end,
         units_used = greatest(coalesce(p_units_used, 0), 0),
         error_code = left(p_error_code, 80),
         settled_at = now()
   where id = p_id and status = 'reserved'
  returning provider into v_provider;
  if v_provider is null then
    return false;
  end if;
  if not p_ok then
    update public.intel_providers set last_error_code = left(p_error_code, 80), last_error_at = now()
     where provider = v_provider;
  end if;
  return true;
end
$$;

create or replace function public.intel_report_quota(
  p_provider text, p_remaining integer, p_limit integer default null, p_renews_at timestamptz default null
) returns void
language sql security definer set search_path = public as $$
  update public.intel_providers
     set reported_remaining = p_remaining,
         reported_limit = coalesce(p_limit, reported_limit),
         renews_at = coalesce(p_renews_at, renews_at),
         reported_at = now()
   where provider = p_provider
$$;

-- Limite de uso por empresa (ex.: clipping 2x/semana). Atômico por empresa+limite.
create or replace function public.intel_claim_feature(p_client_id text, p_limit_key text, p_ref text default null)
returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_enabled boolean;
  v_plan text;
  v_overrides jsonb;
  v_limit integer;
  v_period text;
  v_count integer;
  v_local timestamp := now() at time zone 'America/Sao_Paulo';
begin
  if p_limit_key !~ '^[a-z_]+_per_(week|month)$' then
    return jsonb_build_object('ok', false, 'reason', 'invalid_limit_key');
  end if;
  if not exists (select 1 from public.clients where id = p_client_id) then
    return jsonb_build_object('ok', false, 'reason', 'unknown_tenant');
  end if;
  select s.enabled, s.plan, s.limits into v_enabled, v_plan, v_overrides
    from public.intel_tenant_settings s where s.client_id = p_client_id;
  if v_enabled is false then
    return jsonb_build_object('ok', false, 'reason', 'tenant_disabled');
  end if;
  select coalesce((v_overrides ->> p_limit_key)::int, (l.limits ->> p_limit_key)::int) into v_limit
    from public.intel_plan_limits l where l.plan = coalesce(v_plan, 'gratuito');
  if v_limit is null then
    return jsonb_build_object('ok', false, 'reason', 'limit_unknown');
  end if;
  v_period := case when p_limit_key like '%_per_week'
                   then to_char(v_local, 'IYYY-"W"IW') else to_char(v_local, 'YYYY-MM') end;
  perform pg_advisory_xact_lock(hashtextextended(p_client_id || '|' || p_limit_key, 0));
  select count(*) into v_count from public.intel_feature_usage
   where client_id = p_client_id and limit_key = p_limit_key and period_key = v_period;
  if v_count >= v_limit then
    return jsonb_build_object('ok', false, 'reason', 'tenant_limit', 'limit', v_limit, 'used', v_count, 'period', v_period);
  end if;
  insert into public.intel_feature_usage (client_id, limit_key, period_key, ref)
  values (p_client_id, p_limit_key, v_period, left(p_ref, 200));
  return jsonb_build_object('ok', true, 'limit', v_limit, 'used', v_count + 1, 'remaining', v_limit - v_count - 1,
                            'period', v_period);
end
$$;

-- Agendamentos assíncronos: pega os vencidos sem disputa entre execuções paralelas.
create or replace function public.intel_claim_due_schedules(p_limit integer default 20)
returns setof public.intel_schedules
language plpgsql security definer set search_path = public as $$
begin
  return query
  update public.intel_schedules s
     set locked_until = now() + interval '10 minutes'
   where (s.client_id, s.feature) in (
     select client_id, feature from public.intel_schedules
      where enabled and next_run_at <= now() and (locked_until is null or locked_until < now())
      order by next_run_at
      limit greatest(1, least(p_limit, 200))
      for update skip locked)
  returning s.*;
end
$$;

revoke all on function public.intel_reserve(text, text, integer, text, text, text),
  public.intel_settle(uuid, integer, boolean, text),
  public.intel_report_quota(text, integer, integer, timestamptz),
  public.intel_claim_feature(text, text, text),
  public.intel_claim_due_schedules(integer),
  public.intel_active_tenants() from public, anon, authenticated;
grant execute on function public.intel_reserve(text, text, integer, text, text, text),
  public.intel_settle(uuid, integer, boolean, text),
  public.intel_report_quota(text, integer, integer, timestamptz),
  public.intel_claim_feature(text, text, text),
  public.intel_claim_due_schedules(integer),
  public.intel_active_tenants() to service_role;

notify pgrst, 'reload schema';

commit;
