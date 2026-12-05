\ir matrix_final_review.sql
-- Additional minimal tables for the actual PostgREST/API read path.
alter table public.studio_briefs add column client_id text, add column tasks jsonb default '[]';
alter table public.studio_calendar_items add column client_id text, add column deleted_at timestamptz;
create table public.studio_tasks(id uuid primary key,client_id text,status text,category text,calendar_item_id uuid);
create table public.task_work_links(id uuid primary key default gen_random_uuid(),client_id text,task_id uuid,module text,record_id text,operation_key text,link_status text);
create table public.studio_approval_requests(id uuid primary key default gen_random_uuid(),client_id text,status text,item_ids uuid[],expires_at timestamptz);
grant select on public.studio_briefs,public.studio_calendar_items,public.studio_tasks,public.task_work_links,public.studio_approval_requests to service_role;
insert into public.studio_tasks values ('50000000-0000-4000-8000-000000000001','a','pending','Social media',null);
insert into public.studio_briefs(id,client_id,tasks) values ('60000000-0000-4000-8000-000000000001','a',
'[{"task_id":"50000000-0000-4000-8000-000000000001","role":"social_media"}]');
insert into public.studio_content_matrices(id,client_id,week_start,brief_id,summary,focus) values
('10000000-0000-4000-8000-000000000004','a','2026-12-07','60000000-0000-4000-8000-000000000001','Planejamento','Interno');
insert into public.studio_matrix_opportunities(id,matrix_id,client_id,platform,pillar,week,weekday,format,title,caption_draft)
values ('20000000-0000-4000-8000-000000000004','10000000-0000-4000-8000-000000000004','a','instagram','Marca',1,1,'imagem','Tema da campanha','Interno');
insert into public.studio_calendar_items(id,client_id,channel,origin,status,art_url)
values ('30000000-0000-4000-8000-000000000004','a','instagram','matriz','rascunho',null);
update public.studio_matrix_opportunities set status='exportada',calendar_item_id='30000000-0000-4000-8000-000000000004'
where id='20000000-0000-4000-8000-000000000004';
