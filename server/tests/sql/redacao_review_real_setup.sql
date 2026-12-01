-- Pré-requisitos sintéticos para executar os RPCs reais de 171 e 175–178 em PostgreSQL isolado.
create table public.clients(id text primary key);
create table public.studio_tasks(id uuid primary key,client_id text not null,status text not null,title text not null default 'Tarefa',
  updated_at timestamptz,completed_at timestamptz,approved_at timestamptz,approval_round integer not null default 0,
  visible_to_client boolean not null default false,needs_client_approval boolean not null default false,unique(client_id,id));
create table public.studio_task_events(id uuid primary key default gen_random_uuid(),client_id text not null,task_id uuid not null references public.studio_tasks(id),
  kind text not null,internal boolean not null,comment text,actor_id uuid,actor_name text,actor_side text,created_at timestamptz not null default now());
create table public.task_work_links(id uuid primary key,client_id text not null,task_id uuid not null,module text not null,
  record_id text,link_status text not null default 'linked');
create table public.studio_documents(id uuid primary key,client_id text not null,status text not null,title text not null,
  content_html text not null,content_text text not null,updated_at timestamptz not null,updated_by uuid);
