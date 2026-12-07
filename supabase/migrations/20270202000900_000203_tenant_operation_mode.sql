-- Stage A: declarative operating model, no access enforcement or automatic activation.
BEGIN;
ALTER TABLE public.tenant_commercial_modules
  ADD COLUMN operation_mode text NOT NULL DEFAULT 'agency_managed'
    CHECK (operation_mode IN ('agency_managed','independent'));
ALTER TABLE public.tenant_commercial_module_audit
  ADD COLUMN previous_operation_mode text CHECK (previous_operation_mode IN ('agency_managed','independent')),
  ADD COLUMN operation_mode text CHECK (operation_mode IN ('agency_managed','independent'));
-- The new RPC shares the existing tenant lock/version and append-only audit.
-- Old RPCs leave the mode untouched (legacy audit fields remain NULL).
create or replace function public.save_tenant_operation_config(
  p_client_id text,
  p_module_keys jsonb,
  p_expected_version bigint,
  p_actor_user_id uuid,
  p_operation_mode text
)
returns jsonb
language plpgsql
security invoker
set search_path = public
as $$
declare
  v_existing public.tenant_commercial_modules%rowtype;
  v_saved public.tenant_commercial_modules%rowtype;
begin
  if not (
    public.is_platform_admin(p_actor_user_id)
    or exists (select 1 from public.client_memberships where user_id = p_actor_user_id and role = 'agency_admin' and coalesce(status,'active') = 'active')
  ) then
    raise exception 'commercial_admin_required' using errcode = '42501';
  end if;
  if p_operation_mode is null or p_operation_mode not in ('agency_managed','independent') then
    raise exception 'commercial_operation_mode_invalid' using errcode = '22023';
  end if;
  if not exists (select 1 from public.clients where id = p_client_id) then
    raise exception 'commercial_client_not_found' using errcode = 'P0002';
  end if;
  if p_module_keys is null or jsonb_typeof(p_module_keys) <> 'array' then
    raise exception 'commercial_modules_invalid' using errcode = '22023';
  end if;
  if exists (
      select 1 from jsonb_array_elements(p_module_keys) as item(value)
      where jsonb_typeof(item.value) <> 'string'
         or item.value #>> '{}' not in (
           'social_media','meta','google','ecommerce','crm','whatsapp',
           'email_marketing','media','engagement','clipping','benchmark',
           'reports','planning','creators'
         )
    )
    or (select count(*) from jsonb_array_elements_text(p_module_keys)) <>
       (select count(distinct module_key) from jsonb_array_elements_text(p_module_keys) as entries(module_key))
  then
    raise exception 'commercial_modules_invalid' using errcode = '22023';
  end if;

  perform pg_advisory_xact_lock(hashtextextended(p_client_id, 2081));
  select * into v_existing from public.tenant_commercial_modules
    where client_id = p_client_id for update;
  if found then
    if p_expected_version is distinct from v_existing.version then
      raise exception 'commercial_config_conflict' using errcode = 'P0001';
    end if;
    update public.tenant_commercial_modules
       set module_keys = p_module_keys, operation_mode = p_operation_mode, version = v_existing.version + 1,
           updated_by = p_actor_user_id, updated_at = now()
     where client_id = p_client_id returning * into v_saved;
  else
    if p_expected_version is not null then
      raise exception 'commercial_config_conflict' using errcode = 'P0001';
    end if;
    insert into public.tenant_commercial_modules(client_id, module_keys, updated_by, operation_mode)
      values (p_client_id, p_module_keys, p_actor_user_id, p_operation_mode)
      returning * into v_saved;
  end if;
  insert into public.tenant_commercial_module_audit
    (client_id, actor_user_id, previous_module_keys, module_keys, previous_version, version, previous_operation_mode, operation_mode)
  values (p_client_id, p_actor_user_id,
          case when v_existing.client_id is null then null else v_existing.module_keys end,
          v_saved.module_keys,
          case when v_existing.client_id is null then null else v_existing.version end,
          v_saved.version,
          v_existing.operation_mode, v_saved.operation_mode);
  return to_jsonb(v_saved);
end;
$$;
revoke all on function public.save_tenant_operation_config(text,jsonb,bigint,uuid,text) from public, anon, authenticated;
grant execute on function public.save_tenant_operation_config(text,jsonb,bigint,uuid,text) to service_role;
notify pgrst, 'reload schema';
COMMIT;
