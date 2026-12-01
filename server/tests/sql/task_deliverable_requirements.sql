-- Execute somente em PostgreSQL isolado após a migration 000175.
begin;
insert into public.studio_tasks(id, client_id, status) values
 ('11111111-1111-4111-8111-111111111111','tenant-a','in_progress'),
 ('22222222-2222-4222-8222-222222222222','tenant-b','in_progress');
insert into public.task_work_links(id,client_id,task_id) values
 ('33333333-3333-4333-8333-333333333333','tenant-a','11111111-1111-4111-8111-111111111111'),
 ('44444444-4444-4444-8444-444444444444','tenant-a','11111111-1111-4111-8111-111111111111'),
 ('99999999-9999-4999-8999-999999999999','tenant-b','22222222-2222-4222-8222-222222222222');
insert into public.studio_task_deliverable_requirements(id,client_id,task_id,title,approval_required,completed_at) values
 ('55555555-5555-4555-8555-555555555555','tenant-a','11111111-1111-4111-8111-111111111111','Post',true,now()),
 ('66666666-6666-4666-8666-666666666666','tenant-a','11111111-1111-4111-8111-111111111111','Email',false,null);
insert into public.studio_task_deliverable_content(client_id,task_id,requirement_id,link_id,content_role) values
 ('tenant-a','11111111-1111-4111-8111-111111111111','55555555-5555-4555-8555-555555555555','33333333-3333-4333-8333-333333333333','final'),
 ('tenant-a','11111111-1111-4111-8111-111111111111','55555555-5555-4555-8555-555555555555','44444444-4444-4444-8444-444444444444','intermediate');
insert into public.studio_task_deliverable_versions(id,client_id,task_id,requirement_id,link_id,version,snapshot,submitted_by) values
 ('77777777-7777-4777-8777-777777777777','tenant-a','11111111-1111-4111-8111-111111111111','55555555-5555-4555-8555-555555555555','33333333-3333-4333-8333-333333333333',1,'{"text":"versão 1"}','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
do $$ begin
  begin
    update public.studio_task_deliverable_content set content_role='intermediate'
      where link_id='33333333-3333-4333-8333-333333333333';
    raise exception 'alteração de conteúdo revisado aceita';
  exception when raise_exception then if sqlerrm <> 'DELIVERABLE_REVIEWED_CONTENT_IMMUTABLE' then raise; end if; end;
  begin
    update public.studio_tasks set status='completed' where id='11111111-1111-4111-8111-111111111111';
    raise exception 'conclusão prematura aceita';
  exception when raise_exception then if sqlerrm <> 'TASK_DELIVERABLES_INCOMPLETE' then raise; end if; end;
  begin
    insert into public.studio_task_deliverable_content(client_id,task_id,requirement_id,link_id,content_role)
      values ('tenant-b','22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555555','99999999-9999-4999-8999-999999999999','final');
    raise exception 'vínculo entre tenants aceito';
  exception when foreign_key_violation then null; end;
  update public.studio_tasks set status='completed' where id='22222222-2222-4222-8222-222222222222';
end $$;
update public.studio_task_deliverable_versions set status='approved', decided_by='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', decided_at=now()
 where id='77777777-7777-4777-8777-777777777777';
update public.studio_task_deliverable_requirements set completed_version_id='77777777-7777-4777-8777-777777777777'
 where id='55555555-5555-4555-8555-555555555555';
update public.studio_task_deliverable_requirements set completed_at=now() where id='66666666-6666-4666-8666-666666666666';
insert into public.studio_task_deliverable_versions(id,client_id,task_id,requirement_id,link_id,version,snapshot,submitted_by) values
 ('88888888-8888-4888-8888-888888888888','tenant-a','11111111-1111-4111-8111-111111111111','55555555-5555-4555-8555-555555555555','33333333-3333-4333-8333-333333333333',2,'{"text":"versão 2"}','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
do $$ begin
  begin
    update public.studio_tasks set status='completed' where id='11111111-1111-4111-8111-111111111111';
    raise exception 'aprovação antiga aceita';
  exception when raise_exception then if sqlerrm <> 'TASK_DELIVERABLES_INCOMPLETE' then raise; end if; end;
end $$;
update public.studio_task_deliverable_versions set status='approved', decided_by='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', decided_at=now()
 where id='88888888-8888-4888-8888-888888888888';
update public.studio_task_deliverable_requirements set completed_version_id='88888888-8888-4888-8888-888888888888'
 where id='55555555-5555-4555-8555-555555555555';
do $$ declare v_total bigint; v_completed bigint; begin
  select total, completed into v_total, v_completed from public.studio_task_requirement_progress('tenant-a', array['11111111-1111-4111-8111-111111111111'::uuid]);
  if v_total <> 2 or v_completed <> 2 then raise exception 'progresso incorreto'; end if;
  if exists(select 1 from public.studio_task_requirement_progress('tenant-b', array['11111111-1111-4111-8111-111111111111'::uuid])) then
    raise exception 'progresso entre tenants';
  end if;
end $$;
update public.studio_tasks set status='completed' where id='11111111-1111-4111-8111-111111111111';
rollback;
