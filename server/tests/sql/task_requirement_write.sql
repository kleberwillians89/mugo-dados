-- Somente PostgreSQL isolado com migrations 000175 e 000176.
begin;
insert into public.studio_tasks(id,client_id,status) values
  ('11111111-1111-4111-8111-111111111111','tenant-a','in_progress'),
  ('22222222-2222-4222-8222-222222222222','tenant-b','in_progress');
insert into public.task_work_links(id,client_id,task_id) values
  ('33333333-3333-4333-8333-333333333333','tenant-a','11111111-1111-4111-8111-111111111111');
select public.assign_task_deliverable_content('tenant-a','11111111-1111-4111-8111-111111111111',
  '55555555-5555-4555-8555-555555555555','33333333-3333-4333-8333-333333333333','Post',true,'final',null);
select public.assign_task_deliverable_content('tenant-a','11111111-1111-4111-8111-111111111111',
  '55555555-5555-4555-8555-555555555555','33333333-3333-4333-8333-333333333333','Post',true,'final',null);
do $$ begin
  if (select count(*) from public.studio_task_deliverable_requirements) <> 1 or
     (select count(*) from public.studio_task_deliverable_content) <> 1 then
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
rollback;
