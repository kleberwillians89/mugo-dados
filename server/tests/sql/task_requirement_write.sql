-- Somente PostgreSQL isolado com migrations 000175 e 000176.
begin;
insert into public.studio_tasks(id,client_id,status) values
  ('11111111-1111-4111-8111-111111111111','tenant-a','in_progress'),
  ('22222222-2222-4222-8222-222222222222','tenant-b','in_progress');
insert into public.task_work_links(id,client_id,task_id) values
  ('33333333-3333-4333-8333-333333333333','tenant-a','11111111-1111-4111-8111-111111111111'),
  ('44444444-4444-4444-8444-444444444444','tenant-a','11111111-1111-4111-8111-111111111111');
select public.assign_task_deliverable_content('tenant-a','11111111-1111-4111-8111-111111111111',
  '55555555-5555-4555-8555-555555555555','33333333-3333-4333-8333-333333333333','Post',true,'final',null);
select public.assign_task_deliverable_content('tenant-a','11111111-1111-4111-8111-111111111111',
  '55555555-5555-4555-8555-555555555555','33333333-3333-4333-8333-333333333333','Post',true,'final',null);
do $$ begin
  if (select count(*) from public.studio_task_deliverable_requirements where client_id='tenant-a') <> 1 or
     (select count(*) from public.studio_task_deliverable_content where client_id='tenant-a') <> 1 then
    raise exception 'repetição duplicou registros';
  end if;
  begin
    perform public.assign_task_deliverable_content('tenant-b','22222222-2222-4222-8222-222222222222',
      '66666666-6666-4666-8666-666666666666','33333333-3333-4333-8333-333333333333','Post',true,'final',null);
    raise exception 'vínculo entre tenants aceito';
  exception when raise_exception then if sqlerrm <> 'WORK_LINK_NOT_FOUND' then raise; end if; end;
  begin
    perform public.assign_task_deliverable_content('tenant-a','11111111-1111-4111-8111-111111111111',
      '55555555-5555-4555-8555-555555555555','33333333-3333-4333-8333-333333333333','Post',true,'intermediate',null);
    raise exception 'classificação conflitante aceita';
  exception when raise_exception then if sqlerrm <> 'DELIVERABLE_CONFLICT' then raise; end if; end;
end $$;
select public.assign_task_deliverable_content('tenant-a','11111111-1111-4111-8111-111111111111',
  '55555555-5555-4555-8555-555555555555','44444444-4444-4444-8444-444444444444','Post',true,'intermediate',null);
insert into public.studio_task_deliverable_versions(id,client_id,task_id,requirement_id,link_id,version,snapshot,submitted_by)
values ('88888888-8888-4888-8888-888888888888','tenant-a','11111111-1111-4111-8111-111111111111',
  '55555555-5555-4555-8555-555555555555','44444444-4444-4444-8444-444444444444',1,'{"text":"texto intermediário"}',
  'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
update public.studio_task_deliverable_versions set status='approved',decided_at=now(),decided_by='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
where id='88888888-8888-4888-8888-888888888888';
do $$ begin
  begin
    perform public.set_task_requirement_completion('tenant-a','11111111-1111-4111-8111-111111111111',
      '55555555-5555-4555-8555-555555555555',true,'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
    raise exception 'conclusão sem aprovação aceita';
  exception when raise_exception then if sqlerrm <> 'DELIVERABLE_APPROVAL_REQUIRED' then raise; end if; end;
end $$;
insert into public.studio_task_deliverable_versions(id,client_id,task_id,requirement_id,link_id,version,snapshot,submitted_by)
values ('77777777-7777-4777-8777-777777777777','tenant-a','11111111-1111-4111-8111-111111111111',
  '55555555-5555-4555-8555-555555555555','33333333-3333-4333-8333-333333333333',2,'{"text":"revisão"}',
  'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
update public.studio_task_deliverable_versions set status='approved',decided_at=now(),decided_by='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
where id='77777777-7777-4777-8777-777777777777';
select public.set_task_requirement_completion('tenant-a','11111111-1111-4111-8111-111111111111',
  '55555555-5555-4555-8555-555555555555',true,'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
do $$ begin
  if not exists(select 1 from public.studio_task_deliverable_requirements where id='55555555-5555-4555-8555-555555555555'
    and completed_at is not null and completed_version_id='77777777-7777-4777-8777-777777777777') then
    raise exception 'versão aprovada não vinculada à conclusão';
  end if;
end $$;
rollback;
