-- Internal strategic report pilot: immutable evidence attached to an existing
-- intelligence analysis; specialist comments never mutate the AI snapshot.
create unique index ai_analyses_client_id_id_strategic_idx on public.ai_analyses(client_id,id);
create table public.strategic_report_evidence (
  analysis_id uuid primary key,
  client_id text not null references public.clients(id) on delete cascade,
  evidence jsonb not null,
  captured_at timestamptz not null default now(),
  unique(client_id,analysis_id),
  foreign key(client_id,analysis_id) references public.ai_analyses(client_id,id) on delete cascade
);
create table public.strategic_report_notes (
  client_id text not null,
  analysis_id uuid not null,
  topic text not null check(topic in ('executive','performance','consumer','market','next_steps')),
  author_id uuid not null,
  author_name text not null check(length(author_name)<=120),
  body text not null check(length(body)<=3000),
  updated_at timestamptz not null default now(),
  primary key(analysis_id,topic,author_id),
  foreign key(client_id,analysis_id) references public.strategic_report_evidence(client_id,analysis_id) on delete cascade
);
alter table public.strategic_report_evidence enable row level security;
alter table public.strategic_report_notes enable row level security;
revoke all on public.strategic_report_evidence,public.strategic_report_notes from public,anon,authenticated,service_role;
grant select,insert on public.strategic_report_evidence to service_role;
grant select,insert,update on public.strategic_report_notes to service_role;
notify pgrst,'reload schema';
