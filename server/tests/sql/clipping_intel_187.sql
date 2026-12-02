-- Fixture isolada: tabelas mínimas do clipping (contratos de 000059/000073) + migration real 000187.
\set ON_ERROR_STOP on
create table public.studio_clippings (id uuid primary key default gen_random_uuid(), client_id text not null,
  url text not null, published_at timestamptz);
create table public.news_articles (url_hash text primary key, url text not null, title text not null,
  provider text not null default 'rss' check (provider in ('rss', 'google_news', 'gdelt')));
\ir ../../../supabase/migrations/20270201001500_000187_clipping_external_intel.sql
\ir ../../../supabase/migrations/20270201001500_000187_clipping_external_intel.sql
do $$ begin
  insert into public.news_articles (url_hash, url, title, provider, author) values ('a', 'https://a.com', 't', 'serpapi', 'Ana');
  insert into public.news_articles (url_hash, url, title, provider) values ('b', 'https://b.com', 't', 'rss');
  begin
    insert into public.news_articles (url_hash, url, title, provider) values ('c', 'https://c.com', 't', 'inventado');
    raise exception 'fornecedor desconhecido entrou';
  exception when check_violation then null;
  end;
  insert into public.studio_clippings (client_id, url, author, category, provider, recommended_action, deep_analysis)
  values ('ruah', 'https://a.com', 'Ana', 'consumo', 'serpapi', 'Post sobre o lançamento', '{"source":"firecrawl"}');
  begin
    insert into public.studio_clippings (client_id, url, category) values ('ruah', 'https://a.com', 'fofoca');
    raise exception 'categoria inválida entrou';
  exception when check_violation then null;
  end;
end $$;
\echo 'clipping_intel_187.sql: OK'
