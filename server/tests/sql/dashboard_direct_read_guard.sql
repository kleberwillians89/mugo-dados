\set ON_ERROR_STOP on
CREATE SCHEMA auth;
CREATE ROLE service_role BYPASSRLS;
CREATE ROLE anon;
CREATE ROLE authenticated;
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;
GRANT USAGE ON SCHEMA auth TO authenticated;
CREATE TABLE public.client_memberships(client_id text,user_id uuid,role text,status text,primary key(client_id,user_id));
CREATE TABLE public.platform_admins(user_id uuid primary key,role text);
CREATE TABLE public.tenant_commercial_modules(client_id text primary key,operation_mode text);
CREATE FUNCTION public.is_client_member(p_client_id text) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$ SELECT EXISTS(SELECT 1 FROM public.client_memberships WHERE client_id=p_client_id AND user_id=auth.uid()) $$;
CREATE FUNCTION public.is_platform_admin(p_user_id uuid DEFAULT auth.uid()) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$ SELECT EXISTS(SELECT 1 FROM public.platform_admins WHERE user_id=p_user_id AND role='platform_admin') $$;
INSERT INTO public.client_memberships VALUES
 ('legacy','11111111-1111-4111-8111-111111111111','client_admin','active'),
 ('independent','11111111-1111-4111-8111-111111111111','client_admin','active'),
 ('managed','11111111-1111-4111-8111-111111111111','viewer',NULL),
 ('inactive','11111111-1111-4111-8111-111111111111','client_admin','inactive'),
 ('independent','22222222-2222-4222-8222-222222222222','account_manager','active'),
 ('inactive','22222222-2222-4222-8222-222222222222','account_manager','inactive'),
 ('independent','33333333-3333-4333-8333-333333333333','agency_admin','active');
INSERT INTO public.platform_admins VALUES ('44444444-4444-4444-8444-444444444444','platform_admin');
INSERT INTO public.tenant_commercial_modules VALUES ('independent','independent'),('managed','agency_managed');
DO $$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['dashboard_daily_metrics','dashboard_campaign_metrics','dashboard_product_metrics','dashboard_source_snapshots'] LOOP
  EXECUTE format('CREATE TABLE public.%I (client_id text primary key, amount numeric)',t);
  EXECUTE format('INSERT INTO public.%I VALUES (''legacy'',10),(''independent'',20),(''managed'',30),(''inactive'',40),(''foreign'',50)',t);
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('GRANT SELECT ON public.%I TO authenticated,service_role',t);
  EXECUTE format('CREATE POLICY member_select ON public.%I FOR SELECT USING (public.is_client_member(client_id))',t);
  EXECUTE format('CREATE POLICY platform_select ON public.%I FOR SELECT TO authenticated USING (public.is_platform_admin())',t);
 END LOOP;
END $$;
-- Reproduce old exposure with the actual legacy predicates.
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','11111111-1111-4111-8111-111111111111',false);
DO $$ BEGIN ASSERT (SELECT count(*) FROM public.dashboard_daily_metrics)=4; END $$;
RESET ROLE;
\ir ../../../supabase/migrations/20270202001000_000204_dashboard_direct_read_guard.sql
DO $$
BEGIN
 ASSERT NOT has_schema_privilege('anon','mugo_private','USAGE');
 ASSERT NOT has_function_privilege('anon','mugo_private.can_read_dashboard_direct(text)','EXECUTE');
 ASSERT NOT has_table_privilege('authenticated','public.tenant_commercial_modules','SELECT');
 ASSERT (SELECT count(*)=4 FROM pg_policies WHERE schemaname='public' AND policyname LIKE 'dashboard_%_direct_guard' AND permissive='RESTRICTIVE');
END $$;
-- All four tables, multiple personas. Service role is tested separately.
CREATE FUNCTION public.assert_dashboard_scope(expected text[]) RETURNS void LANGUAGE plpgsql SECURITY INVOKER AS $$
DECLARE t text; actual text[];
BEGIN
 FOREACH t IN ARRAY ARRAY['dashboard_daily_metrics','dashboard_campaign_metrics','dashboard_product_metrics','dashboard_source_snapshots'] LOOP
   EXECUTE format('SELECT coalesce(array_agg(client_id order by client_id), ARRAY[]::text[]) FROM public.%I',t) INTO actual;
   IF actual <> expected THEN RAISE EXCEPTION 'scope mismatch %: % expected %',t,actual,expected; END IF;
 END LOOP;
END $$;
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','11111111-1111-4111-8111-111111111111',false);
SELECT public.assert_dashboard_scope(ARRAY['legacy','managed']);
SELECT set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',false);
SELECT public.assert_dashboard_scope(ARRAY['independent']);
SELECT set_config('request.jwt.claim.sub','33333333-3333-4333-8333-333333333333',false);
SELECT public.assert_dashboard_scope(ARRAY['independent']);
SELECT set_config('request.jwt.claim.sub','44444444-4444-4444-8444-444444444444',false);
SELECT public.assert_dashboard_scope(ARRAY['foreign','inactive','independent','legacy','managed']);
SELECT set_config('request.jwt.claim.sub','55555555-5555-4555-8555-555555555555',false);
SELECT public.assert_dashboard_scope(ARRAY[]::text[]);
SELECT set_config('request.jwt.claim.sub','',false);
SELECT public.assert_dashboard_scope(ARRAY[]::text[]);
RESET ROLE;
-- Contract change applies immediately without new login or cached JWT claim.
UPDATE public.tenant_commercial_modules SET operation_mode='agency_managed' WHERE client_id='independent';
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','11111111-1111-4111-8111-111111111111',false);
SELECT public.assert_dashboard_scope(ARRAY['independent','legacy','managed']);
RESET ROLE;
UPDATE public.client_memberships SET status='inactive' WHERE client_id='legacy';
SET ROLE authenticated;
SELECT public.assert_dashboard_scope(ARRAY['independent','managed']);
RESET ROLE;
SET ROLE service_role;
SELECT public.assert_dashboard_scope(ARRAY['foreign','inactive','independent','legacy','managed']);
RESET ROLE;
SELECT 'dashboard_direct_read_guard_ok';
