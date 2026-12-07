-- Append-only human decisions about recommendations from an immutable report.
-- No job, task, campaign or external action is authorized by this table.
create table public.strategic_report_decisions (
  id uuid primary key default gen_random_uuid(),
  client_id text not null,
  analysis_id uuid not null,
  action_key text not null check(action_key ~ '^[a-f0-9]{64}$'),
  decision text not null check(decision in ('adopted','completed','declined','reconsider')),
  recommendation text not null check(length(recommendation) between 1 and 1200),
  metric_id text not null check(length(metric_id) between 1 and 200),
  baseline jsonb not null check(jsonb_typeof(baseline)='object'),
  period_start date not null,
  period_end date not null check(period_end>=period_start),
  author_id uuid not null,
  author_name text not null check(length(author_name)<=120),
  recorded_at timestamptz not null default clock_timestamp(),
  foreign key(client_id,analysis_id) references public.strategic_report_evidence(client_id,analysis_id) on delete cascade
);
create index strategic_report_decisions_period_idx on public.strategic_report_decisions(client_id,period_end,recorded_at desc,id desc);
create index strategic_report_decisions_analysis_idx on public.strategic_report_decisions(client_id,analysis_id,recorded_at desc,id desc);
alter table public.strategic_report_decisions enable row level security;
revoke all on public.strategic_report_decisions from public,anon,authenticated,service_role;
grant select,insert on public.strategic_report_decisions to service_role;
notify pgrst,'reload schema';
