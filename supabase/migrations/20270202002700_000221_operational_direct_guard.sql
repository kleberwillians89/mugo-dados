-- Defense in depth for operational datasets with direct member policies.
-- No grants or permissive policies are changed. Reuse the existing private guard.
BEGIN;
CREATE POLICY commercial_operational_direct_guard ON public.client_goals
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.client_notes
  AS RESTRICTIVE FOR ALL TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id))
  WITH CHECK (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.connection_audit_events
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.creator_client_links
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.creator_media_kits
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.creator_shortlist_items
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.creator_shortlists
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.cron_job_runs
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.cron_locks
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.intel_feature_usage
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.intel_insights
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.intel_results
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.intel_tenant_settings
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.meta_token_events
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.shopify_stores
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.studio_assets
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.studio_brand_profiles
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.studio_calendar_item_assets
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.studio_calendar_items
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.studio_campaign_learnings
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.studio_client_contacts
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.studio_media_plans
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.studio_media_strategies
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.studio_messages
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_operational_direct_guard ON public.sync_checkpoints
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
NOTIFY pgrst, 'reload schema';
COMMIT;
