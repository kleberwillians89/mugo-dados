-- Matrix planning fields are editable after export. Only changed fields
-- are resent, explicitly, to the existing unreviewed calendar item.
alter table public.studio_matrix_opportunities
  add column if not exists calendar_pending_fields text[] not null default '{}';

create function public.track_matrix_calendar_changes() returns trigger
language plpgsql security invoker set search_path=public,pg_temp as $$
declare k text;
begin
  if old.calendar_item_id is not null and new.calendar_item_id=old.calendar_item_id then
    foreach k in array array['title','platform','pillar','format','week','weekday'] loop
      if to_jsonb(old)->k is distinct from to_jsonb(new)->k
         and not (k=any(new.calendar_pending_fields)) then
        new.calendar_pending_fields := array_append(new.calendar_pending_fields,k);
      end if;
    end loop;
  end if;
  return new;
end $$;
create trigger matrix_track_calendar_changes before update on public.studio_matrix_opportunities
  for each row execute function public.track_matrix_calendar_changes();
revoke all on function public.track_matrix_calendar_changes() from public,anon,authenticated;

create function public.sync_matrix_calendar_plan(p_client_id text,p_matrix_id uuid,p_opportunity_id uuid)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare m public.studio_content_matrices%rowtype;
  o public.studio_matrix_opportunities%rowtype;
  i public.studio_calendar_items%rowtype;
  fields text[]; day date; updated boolean := false;
begin
  select * into m from public.studio_content_matrices where client_id=p_client_id and id=p_matrix_id for update;
  if not found or m.status<>'ativa' then raise exception 'MATRIX_NOT_FOUND'; end if;
  select * into o from public.studio_matrix_opportunities
    where client_id=p_client_id and matrix_id=p_matrix_id and id=p_opportunity_id for update;
  if not found or o.status='descartada' or o.calendar_item_id is null then raise exception 'OPPORTUNITY_NOT_FOUND'; end if;
  fields := o.calendar_pending_fields;
  if cardinality(fields)=0 then return jsonb_build_object('updated',false,'item_id',o.calendar_item_id); end if;
  select * into i from public.studio_calendar_items
    where client_id=p_client_id and id=o.calendar_item_id and matrix_opportunity_id=o.id and deleted_at is null for update;
  if not found then raise exception 'CALENDAR_SYNC_UNAVAILABLE'; end if;
  -- Never overwrite a published item, a running publisher or a reviewed version.
  -- An existing external approval link may still be usable even if concluded.
  if i.status not in ('rascunho','rejeitado') or i.published_at is not null
    or coalesce(i.publish_status,'') in ('publicando','publicado')
    or exists(select 1 from public.studio_approval_requests r where r.client_id=p_client_id
      and r.status<>'cancelado' and r.expires_at>now() and i.id=any(r.item_ids))
    then raise exception 'CALENDAR_SYNC_REVIEWED'; end if;
  day := m.week_start + (7*(o.week-1)+o.weekday);
  update public.studio_calendar_items set
    title=case when 'title'=any(fields) then o.title else i.title end,
    channel=case when 'platform'=any(fields) then o.platform else i.channel end,
    pillar=case when 'pillar'=any(fields) then o.pillar else i.pillar end,
    format=case when 'format'=any(fields) then o.format else i.format end,
    scheduled_at=case when fields && array['week','weekday'] then
      (day+(i.scheduled_at at time zone 'America/Sao_Paulo')::time) at time zone 'America/Sao_Paulo'
      else i.scheduled_at end,
    month=case when fields && array['week','weekday'] then date_trunc('month',day::timestamp)::date else i.month end,
    updated_at=now()
  where client_id=p_client_id and id=i.id;
  update public.studio_matrix_opportunities set calendar_pending_fields='{}',updated_at=now()
    where client_id=p_client_id and matrix_id=p_matrix_id and id=o.id;
  return jsonb_build_object('updated',true,'item_id',i.id);
end $$;
revoke all on function public.sync_matrix_calendar_plan(text,uuid,uuid) from public,anon,authenticated;
grant execute on function public.sync_matrix_calendar_plan(text,uuid,uuid) to service_role;

-- Legacy approved planning must go back through internal approval, not a
-- direct-final shortcut. Reopen and submit in one transaction.
create function public.resubmit_legacy_matrix_review(p_client_id text,p_matrix_id uuid,p_expected_status text,
  p_expected_version integer,p_action text,p_actor_id uuid,p_actor_name text,p_comment text)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
begin
  if p_expected_status<>'aprovada' or p_action<>'submit' then raise exception 'MATRIX_REVIEW_CHANGED'; end if;
  update public.studio_content_matrices set approval_status='rascunho'
    where client_id=p_client_id and id=p_matrix_id and status='ativa'
      and approval_status='aprovada' and approval_version=p_expected_version;
  if not found then raise exception 'MATRIX_REVIEW_CHANGED'; end if;
  return public.transition_matrix_review(p_client_id,p_matrix_id,'rascunho',p_expected_version,
    'submit',p_actor_id,p_actor_name,p_comment);
end $$;
revoke all on function public.resubmit_legacy_matrix_review(text,uuid,text,integer,text,uuid,text,text) from public,anon,authenticated;
grant execute on function public.resubmit_legacy_matrix_review(text,uuid,text,integer,text,uuid,text,text) to service_role;
notify pgrst,'reload schema';
