-- RASCUNHO: NÃO APLICAR. Gerar migration com CLI e testar PostgreSQL isolado antes do merge.
-- Preserva todas as memórias existentes: não há histórico que permita distinguir as corrigidas.
alter table public.brand_knowledge add column if not exists manual_validated boolean not null default true;
alter table public.brand_knowledge alter column manual_validated set default false;
alter table public.brand_documents drop constraint if exists brand_documents_status_check;
alter table public.brand_documents add constraint brand_documents_status_check
  check (status in ('pendente','aprendido','falhou','referencia','excluido'));

create or replace function public.brand_commit_knowledge(
  p_client_id text, p_document_id uuid, p_expected_updated_at timestamptz,
  p_knowledge text, p_sources integer, p_user_id uuid, p_allow_validated boolean default false
) returns boolean language plpgsql security invoker set search_path = public, pg_temp as $$
begin
  if p_document_id is not null then
    perform 1 from public.brand_documents
      where client_id = p_client_id and id = p_document_id and status in ('pendente','falhou')
      for update;
    if not found then return false; end if;
  end if;
  update public.brand_knowledge
    set knowledge = p_knowledge, sources = p_sources, updated_by = p_user_id, updated_at = clock_timestamp()
    where client_id = p_client_id and updated_at is not distinct from p_expected_updated_at
      and (not manual_validated or p_allow_validated);
  if found then return true; end if;
  if p_expected_updated_at is not null then return false; end if;
  insert into public.brand_knowledge(client_id, knowledge, sources, updated_by, updated_at)
    values (p_client_id, p_knowledge, p_sources, p_user_id, clock_timestamp())
    on conflict (client_id) do nothing;
  return found;
end;
$$;
revoke all on function public.brand_commit_knowledge(text, uuid, timestamptz, text, integer, uuid, boolean) from public, anon, authenticated;
grant execute on function public.brand_commit_knowledge(text, uuid, timestamptz, text, integer, uuid, boolean) to service_role;

create or replace function public.brand_exclude_document(p_client_id text, p_document_id uuid)
returns boolean language plpgsql security invoker set search_path = public, pg_temp as $$
begin
  update public.brand_documents set status='excluido', summary=null, facts_added=0,
      chars_read=0, chars_total=0, truncated=false, error=null
    where client_id=p_client_id and id=p_document_id and kind <> 'conversa';
  if not found then return false; end if;
  delete from public.brand_chunks where client_id=p_client_id and document_id=p_document_id;
  return true;
end;
$$;
revoke all on function public.brand_exclude_document(text, uuid) from public, anon, authenticated;
grant execute on function public.brand_exclude_document(text, uuid) to service_role;
notify pgrst, 'reload schema';
