-- Fixture isolada: contratos mínimos + migration real 000188 (recomendações por módulo e prospecção qualificada).
\set ON_ERROR_STOP on
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated; end if;
  if not exists (select 1 from pg_roles where rolname = 'service_role') then create role service_role bypassrls; end if;
end $$;
create schema if not exists auth;
create or replace function auth.uid() returns uuid language sql stable as $$
  select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
grant usage on schema auth to authenticated;
create table public.clients (id text primary key);
create table public.client_memberships (user_id uuid, client_id text);
create function public.is_client_member(p_client_id text) returns boolean language sql stable security definer as $$
  select exists (select 1 from public.client_memberships m where m.client_id = p_client_id and m.user_id = auth.uid()) $$;
create function public.is_platform_admin() returns boolean language sql stable as $$ select false $$;
grant execute on function public.is_client_member(text), public.is_platform_admin() to authenticated;
create table public.prospecting_companies (client_id text not null references public.clients(id) on delete cascade,
  external_key text not null, name text not null, primary key (client_id, external_key));
insert into public.clients values ('ruah'), ('roove');
insert into public.client_memberships values ('00000000-0000-4000-8000-0000000000aa', 'ruah');
-- Sem a tabela da Prospecção (000181): a migration roda e cria intel_insights mesmo assim.
alter table public.prospecting_companies rename to prospecting_companies_off;
\ir ../../../supabase/migrations/20270201001600_000188_intel_module_insights.sql
do $$ begin assert to_regclass('public.intel_insights') is not null; end $$;
alter table public.prospecting_companies_off rename to prospecting_companies;
\ir ../../../supabase/migrations/20270201001600_000188_intel_module_insights.sql
insert into public.intel_insights (client_id, module, recommendations) values ('ruah', 'midia_on', '[]'), ('roove', 'social_media', '[]');
do $$ begin
  begin
    insert into public.intel_insights (client_id, module) values ('ruah', 'outro');
    raise exception 'módulo inválido entrou';
  exception when check_violation then null;
  end;
  insert into public.prospecting_companies (client_id, external_key, name, source_url, fit_score, origin)
  values ('ruah', 'k', 'Odonto Vida', 'https://a.com', 80, 'intel');
  begin
    insert into public.prospecting_companies (client_id, external_key, name, source_url) values ('ruah', 'k2', 'X', 'http://a.com');
    raise exception 'fonte sem https entrou';
  exception when check_violation then null;
  end;
end $$;
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-4000-8000-0000000000aa', false);
do $$ begin
  assert (select count(*) from public.intel_insights) = 1;
  assert (select bool_and(client_id = 'ruah') from public.intel_insights);
end $$;
reset role;
\echo 'intel_modules_188.sql: OK'
