-- Versioned campaign review and durable provider receipt. Legacy drafts remain nullable.
alter table public.studio_ad_drafts add column if not exists proposal_reviews jsonb;
alter table public.studio_ad_drafts add column if not exists proposal_execution jsonb;

-- Invoker trigger: older backends cannot claim or finalize enrolled proposals.
create or replace function public.guard_media_proposal_execution()
returns trigger language plpgsql security invoker set search_path = pg_catalog, public as $$
declare approval jsonb;
begin
  if tg_op = 'DELETE' then
    if old.proposal_reviews is not null and old.status = 'publicando' then
      raise exception 'Versioned campaign has an unresolved execution' using errcode = '23514';
    end if;
    return old;
  end if;
  if old.proposal_reviews is not null and new.proposal_reviews is null then
    raise exception 'Versioned campaign cannot leave approval flow' using errcode = '23514';
  end if;
  if new.proposal_reviews is null then return new; end if;
  if jsonb_typeof(new.proposal_reviews) is distinct from 'array' then
    raise exception 'Invalid review history' using errcode = '23514';
  end if;
  if old.status <> 'publicando' and new.status = 'publicando' then
    approval := old.proposal_reviews -> -1;
    if approval is null or old.status not in ('rascunho','erro')
       or new.proposal_reviews is distinct from old.proposal_reviews
       or new.payload is distinct from old.payload
       or new.proposal_execution is null
       or new.proposal_execution->>'state' is distinct from 'running'
       or nullif(new.proposal_execution->>'token','') is null
       or new.proposal_execution->>'token' is not distinct from old.proposal_execution->>'token'
       or new.proposal_execution->>'version' is distinct from approval->>'version'
       or nullif(approval->>'version','') is null
       or (approval->>'revision')::timestamptz is distinct from old.updated_at then
      raise exception 'Versioned campaign requires a fresh approved execution claim' using errcode = '23514';
    end if;
  end if;
  if old.status = 'publicando' then
    if new.payload is distinct from old.payload or new.proposal_reviews is distinct from old.proposal_reviews
       or new.proposal_execution->>'token' is distinct from old.proposal_execution->>'token'
       or new.proposal_execution->>'version' is distinct from old.proposal_execution->>'version' then
      raise exception 'Cannot change the claimed campaign' using errcode = '23514';
    end if;
    if new.status not in ('publicando','publicada') and (
       new.status = 'erro' and old.proposal_execution->>'state' = 'running'
       and new.proposal_execution->>'state' = 'preflight_failed'
       and old.payload->>'platform' = 'google_ads') is not true then
      raise exception 'Unresolved versioned campaign cannot be retried' using errcode = '23514';
    end if;
    if old.proposal_execution->>'state' = 'confirmed' and (
       new.proposal_execution->>'state' is distinct from 'confirmed'
       or new.proposal_execution->'ids' is distinct from old.proposal_execution->'ids') then
      raise exception 'Provider receipt cannot change' using errcode = '23514';
    end if;
    if new.status = 'publicada' and (
       old.proposal_execution->>'state' is distinct from 'confirmed'
       or nullif(old.proposal_execution->'ids'->>'campaign_id','') is null
       or new.meta_ids is distinct from old.proposal_execution->'ids'
       or new.proposal_execution->'ids' is distinct from old.proposal_execution->'ids') then
      raise exception 'Versioned campaign requires durable provider confirmation' using errcode = '23514';
    end if;
  elsif new.status = 'publicada' and old.status <> 'publicada' then
    raise exception 'Versioned campaign must be claimed before finalization' using errcode = '23514';
  end if;
  return new;
end;
$$;
revoke all on function public.guard_media_proposal_execution() from public, anon, authenticated;
drop trigger if exists guard_media_proposal_execution on public.studio_ad_drafts;
create trigger guard_media_proposal_execution before update or delete on public.studio_ad_drafts
for each row execute function public.guard_media_proposal_execution();
notify pgrst, 'reload schema';
