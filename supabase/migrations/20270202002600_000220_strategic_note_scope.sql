-- Separate scoped editorial contributions from unrestricted historical notes.
-- Old deployments continue using the original table unchanged.
begin;
create table public.strategic_report_scoped_notes (
  client_id text not null,
  analysis_id uuid not null,
  scope_marker text not null check(length(scope_marker) between 20 and 240),
  topic text not null check(topic in ('executive','performance','consumer','market','next_steps')),
  author_id uuid not null,
  author_name text not null check(length(author_name)<=120),
  body text not null check(length(body)<=3000),
  updated_at timestamptz not null default now(),
  primary key(analysis_id,scope_marker,topic,author_id),
  foreign key(client_id,analysis_id) references public.strategic_report_evidence(client_id,analysis_id) on delete cascade
);
alter table public.strategic_report_scoped_notes enable row level security;
revoke all on public.strategic_report_scoped_notes from public,anon,authenticated,service_role;
grant select,insert,update on public.strategic_report_scoped_notes to service_role;
notify pgrst,'reload schema';
commit;
