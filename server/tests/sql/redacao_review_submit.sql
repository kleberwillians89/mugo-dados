-- PostgreSQL 17 isolado: a função de decisão existente é substituída por stub neste teste específico.
begin;
insert into public.studio_tasks(id,client_id,status) values ('11111111-1111-4111-8111-111111111111','tenant-a','in_progress');
insert into public.studio_documents(id,client_id,status,title,content_html,content_text,updated_at) values
 ('22222222-2222-4222-8222-222222222222','tenant-a','rascunho','Texto','<p>Primeiro</p>','Primeiro','2026-01-01T00:00:00Z');
insert into public.task_work_links(id,client_id,task_id,module,record_id) values
 ('33333333-3333-4333-8333-333333333333','tenant-a','11111111-1111-4111-8111-111111111111','redacao','22222222-2222-4222-8222-222222222222');
insert into public.studio_task_deliverable_requirements(id,client_id,task_id,title,approval_required) values
 ('44444444-4444-4444-8444-444444444444','tenant-a','11111111-1111-4111-8111-111111111111','Legenda',true);
insert into public.studio_task_deliverable_content(client_id,task_id,requirement_id,link_id,content_role) values
 ('tenant-a','11111111-1111-4111-8111-111111111111','44444444-4444-4444-8444-444444444444','33333333-3333-4333-8333-333333333333','final');
select public.submit_redacao_deliverable_review('tenant-a','11111111-1111-4111-8111-111111111111',
 '44444444-4444-4444-8444-444444444444','33333333-3333-4333-8333-333333333333','22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555555',
 '2026-01-01T00:00:00Z','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','Pessoa');
update public.studio_documents set content_text='Alterado',updated_at='2026-01-02T00:00:00Z' where id='22222222-2222-4222-8222-222222222222';
do $$ begin
  begin
    perform public.submit_redacao_deliverable_review('tenant-b','11111111-1111-4111-8111-111111111111',
      '44444444-4444-4444-8444-444444444444','33333333-3333-4333-8333-333333333333','22222222-2222-4222-8222-222222222222','77777777-7777-4777-8777-777777777777',
      '2026-01-01T00:00:00Z','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','Pessoa');
    raise exception 'submissão entre tenants aceita';
  exception when raise_exception then if sqlerrm <> 'TASK_NOT_FOUND' then raise; end if; end;
  if (select status from public.studio_tasks where id='11111111-1111-4111-8111-111111111111') <> 'internal_review' then raise exception 'tarefa não submetida'; end if;
  if (select snapshot->>'content_text' from public.studio_task_deliverable_versions where id='55555555-5555-4555-8555-555555555555') <> 'Primeiro' then raise exception 'versão não preservada'; end if;
  perform public.submit_redacao_deliverable_review('tenant-a','11111111-1111-4111-8111-111111111111',
    '44444444-4444-4444-8444-444444444444','33333333-3333-4333-8333-333333333333','22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555555',
    '2026-01-01T00:00:00Z','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','Pessoa');
  if (select count(*) from public.studio_task_deliverable_versions where client_id='tenant-a') <> 1 then raise exception 'retry duplicado'; end if;
  begin
    perform public.submit_redacao_deliverable_review('tenant-a','11111111-1111-4111-8111-111111111111',
      '44444444-4444-4444-8444-444444444444','33333333-3333-4333-8333-333333333333','22222222-2222-4222-8222-222222222222','66666666-6666-4666-8666-666666666666',
      '2026-01-01T00:00:00Z','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','Pessoa');
    raise exception 'documento alterado aceito';
  exception when raise_exception then if sqlerrm <> 'DOCUMENT_CHANGED' then raise; end if; end;
end $$;
rollback;
