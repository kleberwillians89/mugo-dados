\set ON_ERROR_STOP on
\ir dashboard_direct_read_guard.sql
-- Restore baseline after preceding fixture's revocation checks.
UPDATE public.tenant_commercial_modules SET operation_mode='independent' WHERE client_id='independent';
UPDATE public.client_memberships SET status='active' WHERE client_id='legacy';
DO $$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['ad_account_daily_stats','ad_daily_stats','campaign_daily_stats','fbits_order_daily_stats','ga4_campaign_stats','ga4_channel_stats','ga4_daily_stats','ga4_event_stats','ga4_landing_page_stats','ig_comments','ig_media','ig_online_followers','ig_profile_snapshots','promoted_post_daily_stats'] LOOP
  EXECUTE format('CREATE TABLE public.%I (client_id text primary key, amount numeric)',t);
  EXECUTE format('INSERT INTO public.%I VALUES (''legacy'',10),(''independent'',20),(''managed'',30),(''inactive'',40),(''foreign'',50)',t);
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('GRANT SELECT ON public.%I TO authenticated,anon,service_role',t);
  EXECUTE format('CREATE POLICY member_select ON public.%I FOR SELECT USING (public.is_client_member(client_id))',t);
 END LOOP;
END $$;
\ir ../../../supabase/migrations/20270202002500_000219_source_direct_read_guard.sql
DO $$ BEGIN
 ASSERT (SELECT count(*)=14 FROM pg_policies WHERE schemaname='public' AND policyname='commercial_source_direct_guard' AND permissive='RESTRICTIVE');
END $$;
CREATE FUNCTION public.assert_source_scope(expected text[]) RETURNS void LANGUAGE plpgsql SECURITY INVOKER AS $$
DECLARE t text; actual text[];
BEGIN
 FOREACH t IN ARRAY ARRAY['ad_account_daily_stats','ad_daily_stats','campaign_daily_stats','fbits_order_daily_stats','ga4_campaign_stats','ga4_channel_stats','ga4_daily_stats','ga4_event_stats','ga4_landing_page_stats','ig_comments','ig_media','ig_online_followers','ig_profile_snapshots','promoted_post_daily_stats'] LOOP
   EXECUTE format('SELECT coalesce(array_agg(client_id order by client_id), ARRAY[]::text[]) FROM public.%I',t) INTO actual;
   IF actual <> expected THEN RAISE EXCEPTION 'scope mismatch %: % expected %',t,actual,expected; END IF;
 END LOOP;
END $$;
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','11111111-1111-4111-8111-111111111111',false);
SELECT public.assert_source_scope(ARRAY['legacy','managed']);
SELECT set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',false);
SELECT public.assert_source_scope(ARRAY['independent']);
SELECT set_config('request.jwt.claim.sub','33333333-3333-4333-8333-333333333333',false);
SELECT public.assert_source_scope(ARRAY['independent']);
-- Existing membership-only policies do not grant global admins unlinked rows.
SELECT set_config('request.jwt.claim.sub','44444444-4444-4444-8444-444444444444',false);
SELECT public.assert_source_scope(ARRAY[]::text[]);
SELECT set_config('request.jwt.claim.sub','55555555-5555-4555-8555-555555555555',false);
SELECT public.assert_source_scope(ARRAY[]::text[]);
SELECT set_config('request.jwt.claim.sub','',false);
SELECT public.assert_source_scope(ARRAY[]::text[]);
RESET ROLE;
-- Test anon with the same existing membership predicate and no JWT.
GRANT USAGE ON SCHEMA auth TO anon;
SET ROLE anon;
SELECT public.assert_source_scope(ARRAY[]::text[]);
RESET ROLE;
UPDATE public.tenant_commercial_modules SET operation_mode='agency_managed' WHERE client_id='independent';
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','11111111-1111-4111-8111-111111111111',false);
SELECT public.assert_source_scope(ARRAY['independent','legacy','managed']);
RESET ROLE;
UPDATE public.client_memberships SET status='inactive' WHERE client_id='legacy';
SET ROLE authenticated;
SELECT public.assert_source_scope(ARRAY['independent','managed']);
RESET ROLE;
SET ROLE service_role;
SELECT public.assert_source_scope(ARRAY['foreign','inactive','independent','legacy','managed']);
RESET ROLE;
SELECT 'source_direct_read_guard_ok';
