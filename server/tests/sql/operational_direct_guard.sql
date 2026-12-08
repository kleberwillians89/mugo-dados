\set ON_ERROR_STOP on
\ir source_direct_read_guard.sql
UPDATE public.tenant_commercial_modules SET operation_mode='independent' WHERE client_id='independent';
UPDATE public.client_memberships SET status='active' WHERE client_id='legacy';
DO $$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['client_goals','client_notes','connection_audit_events','creator_client_links','creator_media_kits','creator_shortlist_items','creator_shortlists','cron_job_runs','cron_locks','intel_feature_usage','intel_insights','intel_results','intel_tenant_settings','meta_token_events','shopify_stores','studio_assets','studio_brand_profiles','studio_calendar_item_assets','studio_calendar_items','studio_campaign_learnings','studio_client_contacts','studio_media_plans','studio_media_strategies','studio_messages','sync_checkpoints'] LOOP
  EXECUTE format('CREATE TABLE public.%I (id integer primary key, client_id text not null, amount numeric)',t);
  EXECUTE format('INSERT INTO public.%I VALUES (1,''legacy'',10),(2,''independent'',20),(3,''managed'',30),(4,''inactive'',40),(5,''foreign'',50)',t);
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('GRANT SELECT ON public.%I TO authenticated,anon,service_role',t);
  EXECUTE format('CREATE POLICY member_select ON public.%I FOR SELECT USING (public.is_client_member(client_id))',t);
  IF t IN ('intel_feature_usage','intel_insights','intel_results','intel_tenant_settings') THEN
   EXECUTE format('CREATE POLICY platform_select ON public.%I FOR SELECT TO authenticated USING (public.is_platform_admin())',t);
  END IF;
 END LOOP;
END $$;
GRANT INSERT, UPDATE, DELETE ON public.client_notes TO authenticated,service_role;
CREATE POLICY notes_insert ON public.client_notes FOR INSERT WITH CHECK (public.is_client_member(client_id));
CREATE POLICY notes_update ON public.client_notes FOR UPDATE USING (public.is_client_member(client_id)) WITH CHECK (public.is_client_member(client_id));
\ir ../../../supabase/migrations/20270202002700_000221_operational_direct_guard.sql
DO $$ BEGIN
 ASSERT (SELECT count(*)=25 FROM pg_policies WHERE schemaname='public' AND policyname='commercial_operational_direct_guard' AND permissive='RESTRICTIVE' AND roles='{authenticated}'::name[]);
 ASSERT (SELECT count(*)=24 FROM pg_policies WHERE schemaname='public' AND policyname='commercial_operational_direct_guard' AND cmd='SELECT');
 ASSERT (SELECT count(*)=1 FROM pg_policies WHERE schemaname='public' AND tablename='client_notes' AND policyname='commercial_operational_direct_guard' AND cmd='ALL' AND with_check IS NOT NULL);
END $$;
CREATE FUNCTION public.assert_operational_scope(expected text[], global_admin boolean DEFAULT false) RETURNS void LANGUAGE plpgsql SECURITY INVOKER AS $$
DECLARE t text; actual text[]; wanted text[];
BEGIN
 FOREACH t IN ARRAY ARRAY['client_goals','client_notes','connection_audit_events','creator_client_links','creator_media_kits','creator_shortlist_items','creator_shortlists','cron_job_runs','cron_locks','intel_feature_usage','intel_insights','intel_results','intel_tenant_settings','meta_token_events','shopify_stores','studio_assets','studio_brand_profiles','studio_calendar_item_assets','studio_calendar_items','studio_campaign_learnings','studio_client_contacts','studio_media_plans','studio_media_strategies','studio_messages','sync_checkpoints'] LOOP
  EXECUTE format('SELECT coalesce(array_agg(client_id order by client_id),ARRAY[]::text[]) FROM public.%I',t) INTO actual;
  wanted:=CASE WHEN global_admin AND t IN ('intel_feature_usage','intel_insights','intel_results','intel_tenant_settings') THEN ARRAY['foreign','inactive','independent','legacy','managed'] ELSE expected END;
  IF actual <> wanted THEN RAISE EXCEPTION 'scope mismatch %: % expected %',t,actual,wanted; END IF;
 END LOOP;
END $$;
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','11111111-1111-4111-8111-111111111111',false);
SELECT public.assert_operational_scope(ARRAY['legacy','managed']);
DO $$ BEGIN
 -- Legacy notes may still be inserted/updated; independent ones may not.
 INSERT INTO public.client_notes VALUES (6,'legacy',60);
 UPDATE public.client_notes SET amount=61 WHERE id=6;
 ASSERT (SELECT amount=61 FROM public.client_notes WHERE id=6);
 BEGIN
  INSERT INTO public.client_notes VALUES (7,'independent',70);
  RAISE EXCEPTION 'independent insert allowed';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN
  UPDATE public.client_notes SET client_id='independent' WHERE id=6;
  RAISE EXCEPTION 'independent reassignment allowed';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 UPDATE public.client_notes SET amount=999 WHERE id=2;
 ASSERT NOT FOUND;
 DELETE FROM public.client_notes WHERE id=6;
 ASSERT NOT FOUND; -- no existing permissive DELETE policy
END $$;
RESET ROLE;
DELETE FROM public.client_notes WHERE id=6;
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',false);
SELECT public.assert_operational_scope(ARRAY['independent']);
SELECT set_config('request.jwt.claim.sub','33333333-3333-4333-8333-333333333333',false);
SELECT public.assert_operational_scope(ARRAY['independent']);
SELECT set_config('request.jwt.claim.sub','44444444-4444-4444-8444-444444444444',false);
SELECT public.assert_operational_scope(ARRAY[]::text[],true);
SELECT set_config('request.jwt.claim.sub','55555555-5555-4555-8555-555555555555',false);
SELECT public.assert_operational_scope(ARRAY[]::text[]);
SELECT set_config('request.jwt.claim.sub','',false);
SELECT public.assert_operational_scope(ARRAY[]::text[]);
RESET ROLE;
SET ROLE anon;
SELECT public.assert_operational_scope(ARRAY[]::text[]);
RESET ROLE;
UPDATE public.tenant_commercial_modules SET operation_mode='agency_managed' WHERE client_id='independent';
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','11111111-1111-4111-8111-111111111111',false);
SELECT public.assert_operational_scope(ARRAY['independent','legacy','managed']);
RESET ROLE;
UPDATE public.client_memberships SET status='inactive' WHERE client_id='legacy';
SET ROLE authenticated;
SELECT public.assert_operational_scope(ARRAY['independent','managed']);
RESET ROLE;
SET ROLE service_role;
SELECT public.assert_operational_scope(ARRAY['foreign','inactive','independent','legacy','managed']);
RESET ROLE;
SELECT 'operational_direct_guard_ok';
