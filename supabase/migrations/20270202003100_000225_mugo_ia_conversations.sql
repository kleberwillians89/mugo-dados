alter table public.brand_agent_messages
  add column mugo_conversation_id uuid not null default '00000000-0000-0000-0000-000000000000',
  add column mugo_attachments jsonb,
  drop constraint brand_agent_messages_content_check,
  add constraint brand_agent_messages_content_check check (
    length(content) >= 1 and (coalesce(meta->>'channel', '') = 'mugo_ia' or length(content) <= 6000)
  );

create index brand_agent_messages_mugo_conversation_idx
  on public.brand_agent_messages (client_id, user_id, mugo_conversation_id, created_at desc, id desc)
  where meta->>'channel' = 'mugo_ia';

create view public.mugo_ia_conversations with (security_invoker = true) as
select distinct on (client_id, user_id, mugo_conversation_id)
  client_id, user_id, mugo_conversation_id as id,
  left(regexp_replace(left(content, 300), '[[:space:]]+', ' ', 'g'), 80) as title,
  max(created_at) over (partition by client_id, user_id, mugo_conversation_id) as updated_at
from public.brand_agent_messages
where meta->>'channel' = 'mugo_ia'
order by client_id, user_id, mugo_conversation_id, (role = 'user') desc, created_at, id;

revoke all on public.mugo_ia_conversations from public, anon, authenticated;
grant select on public.mugo_ia_conversations to service_role;
