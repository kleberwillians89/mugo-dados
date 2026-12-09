create table public.mugo_ia_attachment_parts (
  client_id text not null references public.clients(id) on delete cascade,
  user_id uuid not null,
  upload_id uuid not null,
  part integer not null check (part between 0 and 49),
  size_bytes integer not null check (size_bytes between 1 and 2097152),
  data text not null check (length(data) = 4 * ((size_bytes + 2) / 3)),
  created_at timestamptz not null default now(),
  message_id uuid references public.brand_agent_messages(id) on delete cascade,
  primary key (client_id, user_id, upload_id, part)
);

create index mugo_ia_attachment_parts_message_idx on public.mugo_ia_attachment_parts (message_id);
create index mugo_ia_attachment_parts_pending_idx on public.mugo_ia_attachment_parts (created_at) where message_id is null;

alter table public.mugo_ia_attachment_parts enable row level security;
revoke all on public.mugo_ia_attachment_parts from public, anon, authenticated;
grant select, insert, update, delete on public.mugo_ia_attachment_parts to service_role;

create function public.mugo_ia_stage_attachment_part(
  p_client text, p_user uuid, p_upload uuid, p_part integer, p_size integer, p_data text
) returns boolean language plpgsql set search_path = '' as $$
begin
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_client || ':' || p_user::text, 0));
  if exists (select 1 from public.mugo_ia_attachment_parts
             where client_id = p_client and user_id = p_user and upload_id = p_upload and message_id is not null) then
    return false;
  end if;

  if p_part = 0 then
    delete from public.mugo_ia_attachment_parts where ctid in (
      select ctid from public.mugo_ia_attachment_parts
      where message_id is null and created_at < now() - interval '1 hour'
      order by created_at limit 100
    );
  end if;

  if exists (select 1 from public.mugo_ia_attachment_parts
             where client_id = p_client and user_id = p_user and upload_id = p_upload and part = p_part) then
    return exists (select 1 from public.mugo_ia_attachment_parts where client_id = p_client and user_id = p_user
                   and upload_id = p_upload and part = p_part and data = p_data);
  end if;

  if coalesce((select sum(size_bytes) from public.mugo_ia_attachment_parts
               where client_id = p_client and user_id = p_user and message_id is null
                 and created_at >= now() - interval '1 hour'), 0) + p_size > 314572800 then
    return false;
  end if;

  insert into public.mugo_ia_attachment_parts (client_id, user_id, upload_id, part, size_bytes, data)
  values (p_client, p_user, p_upload, p_part, p_size, p_data);
  return true;
end;
$$;

revoke all on function public.mugo_ia_stage_attachment_part(text, uuid, uuid, integer, integer, text)
  from public, anon, authenticated;
grant execute on function public.mugo_ia_stage_attachment_part(text, uuid, uuid, integer, integer, text) to service_role;

create function public.mugo_ia_bind_attachment_parts() returns trigger
language plpgsql set search_path = '' as $$
declare
  attachment jsonb;
  declared_size integer;
  part_count integer;
  updated_count integer;
begin
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(new.client_id || ':' || new.user_id::text, 0));
  for attachment in select value from pg_catalog.jsonb_array_elements(new.mugo_attachments) where value ? 'upload_id' loop
    declared_size := (attachment->>'size_bytes')::integer;
    part_count := (declared_size + 2097151) / 2097152;
    update public.mugo_ia_attachment_parts
      set message_id = new.id
      where client_id = new.client_id and user_id = new.user_id
        and upload_id = (attachment->>'upload_id')::uuid and message_id is null
        and created_at >= now() - interval '1 hour'
        and part < part_count
        and size_bytes = least(2097152, declared_size - part * 2097152);
    get diagnostics updated_count = row_count;
    if updated_count <> part_count then
      raise exception 'Mugô IA attachment upload is incomplete or already used';
    end if;
  end loop;
  return new;
end;
$$;

revoke all on function public.mugo_ia_bind_attachment_parts() from public, anon, authenticated;
grant execute on function public.mugo_ia_bind_attachment_parts() to service_role;

create trigger mugo_ia_bind_attachment_parts
after insert on public.brand_agent_messages for each row
when (new.role = 'user' and new.meta->>'channel' = 'mugo_ia' and new.mugo_attachments is not null)
execute function public.mugo_ia_bind_attachment_parts();
