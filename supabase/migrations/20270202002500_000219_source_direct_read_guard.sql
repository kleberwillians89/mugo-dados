-- Extend the existing 000204 direct-read containment to reviewed source tables.
-- No new privilege, no data change, no activation.
BEGIN;
CREATE POLICY commercial_source_direct_guard ON public.ad_account_daily_stats
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.ad_daily_stats
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.campaign_daily_stats
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.fbits_order_daily_stats
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.ga4_campaign_stats
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.ga4_channel_stats
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.ga4_daily_stats
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.ga4_event_stats
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.ga4_landing_page_stats
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.ig_comments
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.ig_media
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.ig_online_followers
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.ig_profile_snapshots
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY commercial_source_direct_guard ON public.promoted_post_daily_stats
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
NOTIFY pgrst, 'reload schema';
COMMIT;
