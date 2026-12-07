-- C2d: reserve a synthetic login namespace and atomically create an empty local membership.
-- No existing account or membership is modified during installation.
begin;
alter table public.user_invitations add constraint independent_generated_login_not_invitable
  check (lower(email) !~ '^mgi-[a-z0-9._-]{3,14}-[0-9a-f]{12}@acesso[.]mugo[.]ag$');

-- A null target is the authorized preflight, before creating an Auth identity.
-- The final call accepts only the state returned by preflight, not browser input.
create function public.create_independent_member_link(
  p_client_id text,p_actor_id uuid,p_target_id uuid,p_username text,p_expected_state jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  actual jsonb;
  actor_state jsonb;
begin
  if p_client_id is null or p_actor_id is null then
    raise exception 'delegation_invalid' using errcode='22023';
  end if;
  if p_target_id is not null then
    if p_target_id=p_actor_id or p_username is null
      or p_username !~ '^mgi-[a-z0-9._-]{3,14}-[0-9a-f]{12}$' or p_expected_state is null then
      raise exception 'delegation_invalid' using errcode='22023';
    end if;
    if not pg_try_advisory_xact_lock(hashtextextended(p_client_id,2081)) then
      raise exception 'delegation_conflict' using errcode='40001';
    end if;
    lock table public.client_memberships in share row exclusive mode nowait;
    lock table public.client_member_permissions in share row exclusive mode nowait;
    lock table public.platform_admins in share mode nowait;
  elsif p_username is not null or p_expected_state is not null then
    raise exception 'delegation_invalid' using errcode='22023';
  end if;
  actual := public.read_independent_delegation_state(p_client_id,p_actor_id,p_actor_id);
  actor_state := actual - 'target' - 'target_internal';
  if actual->'contract'->>'operation_mode' is distinct from 'independent'
    or actual->'actor'->>'status' is distinct from 'active'
    or coalesce(actual->'actor'->>'role','') not in ('client_admin','owner','admin')
    or not coalesce((actual->'actor'->>'access_total')::boolean,false)
    or coalesce((actual->>'actor_internal')::boolean,true) then
    raise exception 'delegation_denied' using errcode='42501';
  end if;
  if p_target_id is null then return actor_state; end if;
  if actor_state is distinct from p_expected_state then
    raise exception 'delegation_conflict' using errcode='40001';
  end if;
  -- This path is exclusively for an identity just created by the Auth Admin API.
  -- Refuse any pre-existing membership, latent permissions or internal role.
  if exists(select 1 from public.client_memberships where user_id=p_target_id)
    or exists(select 1 from public.client_member_permissions where user_id=p_target_id)
    or exists(select 1 from public.platform_admins where user_id=p_target_id)
    then raise exception 'delegation_denied' using errcode='42501'; end if;
  insert into public.client_memberships(client_id,user_id,username,role,status,permission_preset,view_all,access_total)
    values(p_client_id,p_target_id,p_username,'viewer','active','personalizado',false,false);
  return jsonb_build_object('client_id',p_client_id,'user_id',p_target_id,'login',p_username,'codes','[]'::jsonb);
end;
$$;
revoke all on function public.create_independent_member_link(text,uuid,uuid,text,jsonb) from public,anon,authenticated;
grant execute on function public.create_independent_member_link(text,uuid,uuid,text,jsonb) to service_role;
notify pgrst, 'reload schema';
commit;
