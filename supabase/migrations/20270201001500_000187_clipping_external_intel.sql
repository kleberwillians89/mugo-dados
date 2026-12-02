-- LOCAL: NAO APLICADA. 000187; depende de 000059/000073/000136 (clipping) e 000186 (intel). Aditiva e idempotente.
-- Clipping com inteligência externa (PR 3): autor, categoria, fornecedor, ação recomendada, análise aprofundada,
-- referência salva e briefing gerado a partir da notícia. Nada existente é removido nem renomeado.

begin;

alter table public.studio_clippings
  add column if not exists author text check (author is null or length(author) <= 160),
  add column if not exists category text check (category is null or category in ('noticia', 'tendencia', 'concorrente', 'mercado', 'consumo')),
  add column if not exists provider text check (provider is null or length(provider) <= 40),
  add column if not exists recommended_action text check (recommended_action is null or length(recommended_action) <= 400),
  add column if not exists deep_analysis jsonb,
  add column if not exists saved_reference_at timestamptz,
  add column if not exists brief_id uuid;

alter table public.news_articles
  add column if not exists author text check (author is null or length(author) <= 160);

-- O catálogo público passa a aceitar notícias vindas do motor de inteligência externa.
alter table public.news_articles drop constraint if exists news_articles_provider_check;
alter table public.news_articles add constraint news_articles_provider_check
  check (provider in ('rss', 'google_news', 'gdelt', 'serpapi', 'tavily', 'brave',
                      'claude_empresa', 'openai_empresa', 'gemini_empresa'));

create index if not exists studio_clippings_category_idx on public.studio_clippings (client_id, category, published_at desc);

notify pgrst, 'reload schema';

commit;
