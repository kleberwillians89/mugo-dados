-- Executar somente em PostgreSQL isolado com o RPC real das migrations 171 e 175–178.
begin;
insert into public.clients(id) values ('tenant-a'),('tenant-b');
insert into public.studio_tasks(id,client_id,status) values ('11111111-1111-4111-8111-111111111111','tenant-a','in_progress');
insert into public.studio_documents(id,client_id,status,title,content_html,content_text,updated_at) values
 ('22222222-2222-4222-8222-222222222222','tenant-a','rascunho','Texto','<p>Original</p>','Original','2026-01-01T00:00:00Z');
insert into public.task_work_links(id,client_id,task_id,module,record_id) values
 ('33333333-3333-4333-8333-333333333333','tenant-a','11111111-1111-4111-8111-111111111111','redacao','22222222-2222-4222-8222-222222222222');
insert into public.studio_task_deliverable_requirements(id,client_id,task_id,title,approval_required) values
 ('44444444-4444-4444-8444-444444444444','tenant-a','11111111-1111-4111-8111-111111111111','Legenda',true),
 ('66666666-6666-4666-8666-666666666666','tenant-a','11111111-1111-4111-8111-111111111111','Outro',false);
insert into public.studio_task_deliverable_content(client_id,task_id,requirement_id,link_id,content_role) values
 ('tenant-a','11111111-1111-4111-8111-111111111111','44444444-4444-4444-8444-444444444444','33333333-3333-4333-8333-333333333333','final');
select public.submit_redacao_deliverable_review('tenant-a','11111111-1111-4111-8111-111111111111',
 '44444444-4444-4444-8444-444444444444','33333333-3333-4333-8333-333333333333','22222222-2222-4222-8222-222222222222',
 '55555555-5555-4555-8555-555555555555','2026-01-01T00:00:00Z','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','Redator');
do $$ begin
  if (select status from public.studio_tasks where id='11111111-1111-4111-8111-111111111111') <> 'internal_review' then raise exception 'submissão não sincronizada'; end if;
  begin
    perform public.decide_redacao_deliverable_review('tenant-b','11111111-1111-4111-8111-111111111111','55555555-5555-4555-8555-555555555555','approved',null,'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','Aprovador');
    raise exception 'decisão entre tenants aceita';
  exception when raise_exception then if sqlerrm <> 'TASK_NOT_FOUND' then raise; end if; end;
  begin
    perform public.decide_redacao_deliverable_review('tenant-a','11111111-1111-4111-8111-111111111111','55555555-5555-4555-8555-555555555555','changes_requested',null,'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','Aprovador');
    raise exception 'ajuste sem comentário aceito';
  exception when raise_exception then if sqlerrm <> 'COMMENT_REQUIRED' then raise; end if; end;
  if (select status from public.studio_task_deliverable_versions where id='55555555-5555-4555-8555-555555555555') <> 'pending'
     or (select status from public.studio_tasks where id='11111111-1111-4111-8111-111111111111') <> 'internal_review' then raise exception 'falha parcial após rejeição'; end if;
end $$;
-- Força falha no registro de histórico para comprovar rollback integral do RPC real.
create function pg_temp.reject_review_event() returns trigger language plpgsql as $$ begin raise exception 'TEST_EVENT_FAILURE'; end $$;
create trigger test_reject_review_event before insert on public.studio_task_events for each row execute function pg_temp.reject_review_event();
do $$ begin
  begin
    perform public.decide_redacao_deliverable_review('tenant-a','11111111-1111-4111-8111-111111111111','55555555-5555-4555-8555-555555555555','approved',null,'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','Aprovador');
    raise exception 'falha de histórico ignorada';
  exception when raise_exception then if sqlerrm <> 'TEST_EVENT_FAILURE' then raise; end if; end;
  if (select status from public.studio_task_deliverable_versions where id='55555555-5555-4555-8555-555555555555') <> 'pending'
    or (select completed_at from public.studio_task_deliverable_requirements where id='44444444-4444-4444-8444-444444444444') is not null
    or (select status from public.studio_tasks where id='11111111-1111-4111-8111-111111111111') <> 'internal_review' then raise exception 'rollback incompleto'; end if;
end $$;
drop trigger test_reject_review_event on public.studio_task_events;
select public.decide_redacao_deliverable_review('tenant-a','11111111-1111-4111-8111-111111111111','55555555-5555-4555-8555-555555555555','approved',null,'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','Aprovador');
do $$ begin
  if (select status from public.studio_tasks where id='11111111-1111-4111-8111-111111111111') <> 'in_progress' then raise exception 'tarefa concluída com requisito pendente'; end if;
  begin
    update public.studio_tasks set status='completed' where id='11111111-1111-4111-8111-111111111111';
    raise exception 'conclusão prematura aceita';
  exception when raise_exception then if sqlerrm <> 'TASK_DELIVERABLES_INCOMPLETE' then raise; end if; end;
end $$;
update public.studio_documents set content_text='Alterado',content_html='<p>Alterado</p>',updated_at='2026-01-02T00:00:00Z' where id='22222222-2222-4222-8222-222222222222';
update public.studio_task_deliverable_requirements set completed_at=now() where id='66666666-6666-4666-8666-666666666666';
do $$ begin
  begin
    update public.studio_tasks set status='completed' where id='11111111-1111-4111-8111-111111111111';
    raise exception 'versão alterada aceita';
  exception when raise_exception then if sqlerrm <> 'TASK_DELIVERABLES_INCOMPLETE' then raise; end if; end;
end $$;
select public.submit_redacao_deliverable_review('tenant-a','11111111-1111-4111-8111-111111111111',
 '44444444-4444-4444-8444-444444444444','33333333-3333-4333-8333-333333333333','22222222-2222-4222-8222-222222222222',
 '77777777-7777-4777-8777-777777777777','2026-01-02T00:00:00Z','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','Redator');
select public.decide_redacao_deliverable_review('tenant-a','11111111-1111-4111-8111-111111111111','77777777-7777-4777-8777-777777777777','changes_requested','Ajustar','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','Aprovador');
update public.studio_documents set content_text='Final',content_html='<p>Final</p>',updated_at='2026-01-03T00:00:00Z' where id='22222222-2222-4222-8222-222222222222';
select public.submit_redacao_deliverable_review('tenant-a','11111111-1111-4111-8111-111111111111',
 '44444444-4444-4444-8444-444444444444','33333333-3333-4333-8333-333333333333','22222222-2222-4222-8222-222222222222',
 '88888888-8888-4888-8888-888888888888','2026-01-03T00:00:00Z','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','Redator');
select public.decide_redacao_deliverable_review('tenant-a','11111111-1111-4111-8111-111111111111','88888888-8888-4888-8888-888888888888','approved',null,'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','Aprovador');
do $$ begin
  if (select status from public.studio_tasks where id='11111111-1111-4111-8111-111111111111') <> 'completed' then raise exception 'tarefa não concluída após requisitos'; end if;
  if (select snapshot->>'content_text' from public.studio_task_deliverable_versions where id='88888888-8888-4888-8888-888888888888') <> 'Final' then raise exception 'versão submetida incorreta'; end if;
end $$;
update public.studio_documents set content_text='Outra edição',content_html='<p>Outra edição</p>' where id='22222222-2222-4222-8222-222222222222';
do $$ begin
  if (select status from public.studio_tasks where id='11111111-1111-4111-8111-111111111111') <> 'in_progress' then raise exception 'edição não reabriu tarefa'; end if;
end $$;
rollback;
