\set ON_ERROR_STOP on
CREATE SCHEMA auth;
CREATE TABLE auth.users(id uuid primary key);
CREATE TABLE public.clients(id text primary key);
CREATE TABLE public.platform_admins(user_id uuid primary key, role text not null);
CREATE TABLE public.client_memberships(user_id uuid not null, client_id text not null, role text not null, status text);
CREATE ROLE service_role BYPASSRLS;
CREATE ROLE anon;
CREATE ROLE authenticated;
GRANT SELECT ON public.clients, public.platform_admins, public.client_memberships TO service_role;
CREATE FUNCTION public.is_platform_admin(p_user_id uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$ SELECT EXISTS(SELECT 1 FROM public.platform_admins WHERE user_id=p_user_id AND role='platform_admin') $$;
INSERT INTO auth.users VALUES ('11111111-1111-4111-8111-111111111111'),('22222222-2222-4222-8222-222222222222'),('33333333-3333-4333-8333-333333333333');
INSERT INTO public.clients VALUES ('tenant-a'),('tenant-b');
INSERT INTO public.platform_admins VALUES ('11111111-1111-4111-8111-111111111111','platform_admin');
INSERT INTO public.client_memberships VALUES ('22222222-2222-4222-8222-222222222222','tenant-a','client_admin','active'),('33333333-3333-4333-8333-333333333333','tenant-a','agency_admin','inactive');
\ir ../../../supabase/migrations/20270105_000114_tenant_commercial_modules.sql
SELECT public.save_tenant_commercial_modules('tenant-a','["meta"]',NULL,'11111111-1111-4111-8111-111111111111');
\ir ../../../supabase/migrations/20270202000900_000203_tenant_operation_mode.sql
DO $$ BEGIN
  ASSERT (SELECT operation_mode='agency_managed' AND version=1 AND module_keys='["meta"]'::jsonb FROM public.tenant_commercial_modules WHERE client_id='tenant-a');
  ASSERT (SELECT count(*)=1 FROM public.tenant_commercial_modules);
  ASSERT NOT has_function_privilege('authenticated','public.save_tenant_operation_config(text,jsonb,bigint,uuid,text)','EXECUTE');
  ASSERT NOT has_function_privilege('anon','public.save_tenant_operation_config(text,jsonb,bigint,uuid,text)','EXECUTE');
  ASSERT NOT has_table_privilege('service_role','public.tenant_commercial_module_audit','UPDATE');
END $$;
SET ROLE service_role;
SELECT public.save_tenant_operation_config('tenant-a','["meta"]',1,'11111111-1111-4111-8111-111111111111','independent');
DO $$ BEGIN
  ASSERT (SELECT operation_mode='independent' AND version=2 FROM public.tenant_commercial_modules WHERE client_id='tenant-a');
  ASSERT (SELECT previous_operation_mode='agency_managed' AND operation_mode='independent' FROM public.tenant_commercial_module_audit WHERE client_id='tenant-a' AND version=2);
  ASSERT NOT EXISTS(SELECT 1 FROM public.tenant_commercial_modules WHERE client_id='tenant-b');
  BEGIN
    PERFORM public.save_tenant_operation_config('tenant-a','[]',1,'11111111-1111-4111-8111-111111111111','agency_managed');
    RAISE EXCEPTION 'stale version accepted';
  EXCEPTION WHEN SQLSTATE 'P0001' THEN
    IF SQLERRM <> 'commercial_config_conflict' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM public.save_tenant_operation_config('tenant-a','[]',2,'22222222-2222-4222-8222-222222222222','agency_managed');
    RAISE EXCEPTION 'client admin accepted';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
  BEGIN
    PERFORM public.save_tenant_operation_config('tenant-b','[]',NULL,'33333333-3333-4333-8333-333333333333','independent');
    RAISE EXCEPTION 'inactive agency admin accepted';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
END $$;
SELECT public.save_tenant_commercial_modules('tenant-a','["google"]',2,'11111111-1111-4111-8111-111111111111');
DO $$ BEGIN
  ASSERT (SELECT operation_mode='independent' AND version=3 AND module_keys='["google"]'::jsonb FROM public.tenant_commercial_modules WHERE client_id='tenant-a');
  ASSERT (SELECT count(*)=3 FROM public.tenant_commercial_module_audit);
END $$;
RESET ROLE;
SELECT 'tenant_operation_mode_ok';
