-- Additive: not applied remotely. Final editorial evidence is not a new approval
-- state or a new permission. Only service-role code behind existing decisions
-- may record it. No backfill from unversioned statuses.
create table public.studio_final_piece_evidence (
  id uuid primary key default gen_random_uuid(),
  client_id text not null references public.clients(id) on delete cascade,
  item_id uuid not null references public.studio_calendar_items(id) on delete cascade,
  decision text not null check (decision in ('approved','changes')),
  authority text not null check (authority in ('authenticated_final','delegated_link')),
  actor_id uuid,
  link_event_id uuid references public.studio_approval_events(id) on delete cascade,
  view_revision timestamptz not null,
  decision_at timestamptz not null,
  snapshot jsonb not null check (jsonb_typeof(snapshot)='object'),
  comment text check (char_length(comment)<=1000),
  invalidated_at timestamptz,
  created_at timestamptz not null default now(),
  unique(client_id,item_id,decision_at),
  check ((authority='authenticated_final' and actor_id is not null and link_event_id is null)
      or (authority='delegated_link' and actor_id is null and link_event_id is not null))
);
alter table public.studio_final_piece_evidence enable row level security;
revoke all on public.studio_final_piece_evidence from public,anon,authenticated;
grant select,insert,update on public.studio_final_piece_evidence to service_role;
create index studio_final_piece_evidence_active_idx on public.studio_final_piece_evidence(client_id,item_id,decision_at desc)
  where invalidated_at is null;

-- Scope of the approval: editorial fields and references, not the bytes of
-- remotely mutable Canva/Drive files nor performance. Never include signals,
-- private directions, contact data, or entire rows in the evidence snapshot.
create function public.final_piece_snapshot(p_row public.studio_calendar_items)
returns jsonb language sql stable security invoker set search_path=public,pg_temp as $$
  select jsonb_build_object('scheduled_at',p_row.scheduled_at,'channel',p_row.channel,
    'format',p_row.format,'pillar',p_row.pillar,'title',p_row.title,'hook',p_row.hook,
    'caption_draft',p_row.caption_draft,'art_url',p_row.art_url)
$$;
revoke all on function public.final_piece_snapshot(public.studio_calendar_items) from public,anon,authenticated;
grant execute on function public.final_piece_snapshot(public.studio_calendar_items) to service_role;

-- The existing write paths stay unchanged. A change of editorial content,
-- review authority or status permanently invalidates evidence; editing back
-- to the original text cannot resurrect it. Publication alone is not a new
-- approval and need not invalidate an unchanged approved piece.
create function public.invalidate_final_piece_evidence()
returns trigger language plpgsql security invoker set search_path=public,pg_temp as $$
begin
  if new.client_id is distinct from old.client_id or new.deleted_at is not null
     or public.final_piece_snapshot(new) is distinct from public.final_piece_snapshot(old)
     or new.reviewed_at is distinct from old.reviewed_at
     or new.reviewed_by is distinct from old.reviewed_by
     or new.review_note is distinct from old.review_note
     or new.reels_options is distinct from old.reels_options
     or new.collaborators is distinct from old.collaborators
     or new.product_tags is distinct from old.product_tags
     or (new.status is distinct from old.status and not (old.status='aprovado' and new.status='publicado')) then
    update public.studio_final_piece_evidence set invalidated_at=now()
    where client_id=old.client_id and item_id=old.id and invalidated_at is null;
  end if;
  return new;
end $$;
revoke all on function public.invalidate_final_piece_evidence() from public,anon,authenticated;
grant execute on function public.invalidate_final_piece_evidence() to service_role;
create trigger studio_final_piece_evidence_invalidate after update on public.studio_calendar_items
  for each row execute function public.invalidate_final_piece_evidence();

-- The backend has checked the reviewed revision before and after the legacy
-- decision. Lock the exact committed row before recording; a subsequent edit
-- either wins before this lock (no evidence), or invalidates it afterwards.
create function public.record_final_piece_evidence(
  p_client_id text,p_item_id uuid,p_view_revision timestamptz,p_commit_revision timestamptz,
  p_decision_at timestamptz,p_decision text,p_actor_id uuid,p_link_event_id uuid,p_comment text
) returns boolean language plpgsql security invoker set search_path=public,pg_temp as $$
declare r public.studio_calendar_items%rowtype; a text; e public.studio_approval_events%rowtype;
begin
  if p_view_revision is null or p_commit_revision is null or p_decision_at is null
     or p_view_revision>p_commit_revision
     or p_decision is null or p_decision not in ('approved','changes')
     or (p_actor_id is null)=(p_link_event_id is null) then return false; end if;
  select * into r from public.studio_calendar_items
    where client_id=p_client_id and id=p_item_id and deleted_at is null for update;
  if not found or r.updated_at is distinct from p_commit_revision or r.reviewed_at is distinct from p_decision_at
     or r.status is distinct from (case when p_decision='approved' then 'aprovado' else 'rejeitado' end)
     then return false; end if;
  if p_actor_id is not null then
    if r.reviewed_by is distinct from p_actor_id::text then return false; end if;
    -- The authenticated route additionally checks the current final-stage
    -- request and effective permission; generic status updates never call us.
    if not exists(select 1 from public.studio_approval_requests q
      where q.client_id=p_client_id and p_item_id=any(q.item_ids) and q.status='aberto'
        and q.expires_at>=p_decision_at) then return false; end if;
    a:='authenticated_final';
  else
    select * into e from public.studio_approval_events
      where id=p_link_event_id and client_id=p_client_id and item_id=p_item_id;
    if not found or r.reviewed_by is distinct from ('cliente:'||e.reviewer_name)
       or e.action is distinct from (case when p_decision='approved' then 'aprovado' else 'ajuste_solicitado' end)
       or not exists(select 1 from public.studio_approval_requests q
          where q.id=e.request_id and q.client_id=p_client_id and p_item_id=any(q.item_ids)
            and q.status in ('aberto','concluido') and q.expires_at>=p_decision_at)
       then return false; end if;
    -- This is a delegated bearer-link decision, not proof of the named person's identity.
    a:='delegated_link'; p_comment:=e.comment;
  end if;
  if p_decision='changes' and nullif(trim(coalesce(p_comment,'')),'') is null then return false; end if;
  insert into public.studio_final_piece_evidence(client_id,item_id,decision,authority,actor_id,link_event_id,
    view_revision,decision_at,snapshot,comment)
  values(p_client_id,p_item_id,p_decision,a,p_actor_id,p_link_event_id,p_view_revision,p_decision_at,
    public.final_piece_snapshot(r),nullif(left(trim(coalesce(p_comment,'')),1000),''))
  on conflict(client_id,item_id,decision_at) do nothing;
  return exists(select 1 from public.studio_final_piece_evidence
    where client_id=p_client_id and item_id=p_item_id and decision_at=p_decision_at
      and decision=p_decision and authority=a and actor_id is not distinct from p_actor_id
      and link_event_id is not distinct from p_link_event_id and invalidated_at is null);
end $$;
revoke all on function public.record_final_piece_evidence(text,uuid,timestamptz,timestamptz,timestamptz,text,uuid,uuid,text)
  from public,anon,authenticated;
grant execute on function public.record_final_piece_evidence(text,uuid,timestamptz,timestamptz,timestamptz,text,uuid,uuid,text) to service_role;
notify pgrst,'reload schema';
