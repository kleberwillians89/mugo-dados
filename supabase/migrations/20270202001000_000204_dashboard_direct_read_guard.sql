-- Defense in depth for direct dashboard Data API access.
-- Keep existing permissive RLS and grants. This restrictive policy can only
-- narrow access. Current active legacy members keep their existing reads.
BEGIN;

CREATE SCHEMA mugo_private;
REVOKE ALL ON SCHEMA mugo_private FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA mugo_private TO authenticated;

-- Private policy helper: needs to inspect protected commercial configuration
-- and memberships, but returns only the current caller's own authorization.
-- No caller-supplied identity, dynamic SQL, or data-returning privileged RPC.
CREATE FUNCTION mugo_private.can_read_dashboard_direct(p_client_id text)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
  SELECT CASE
    WHEN auth.uid() IS NULL OR p_client_id IS NULL THEN false
    WHEN EXISTS (
      SELECT 1 FROM public.platform_admins p
      WHERE p.user_id = auth.uid() AND p.role = 'platform_admin'
    ) THEN true
    WHEN NOT EXISTS (
      SELECT 1 FROM public.client_memberships m
      WHERE m.client_id = p_client_id AND m.user_id = auth.uid()
        AND coalesce(m.status, 'active') = 'active'
    ) THEN false
    WHEN EXISTS (
      SELECT 1 FROM public.client_memberships m
      WHERE m.client_id = p_client_id AND m.user_id = auth.uid()
        AND coalesce(m.status, 'active') = 'active'
        AND m.role IN ('agency_admin', 'account_manager')
    ) THEN true
    WHEN EXISTS (
      SELECT 1 FROM public.tenant_commercial_modules t
      WHERE t.client_id = p_client_id AND t.operation_mode = 'independent'
    ) THEN false
    ELSE true
  END;
$$;

REVOKE ALL ON FUNCTION mugo_private.can_read_dashboard_direct(text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION mugo_private.can_read_dashboard_direct(text) TO authenticated;

CREATE POLICY dashboard_daily_direct_guard ON public.dashboard_daily_metrics
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY dashboard_campaign_direct_guard ON public.dashboard_campaign_metrics
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY dashboard_product_direct_guard ON public.dashboard_product_metrics
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));
CREATE POLICY dashboard_sources_direct_guard ON public.dashboard_source_snapshots
  AS RESTRICTIVE FOR SELECT TO authenticated
  USING (mugo_private.can_read_dashboard_direct(client_id));

NOTIFY pgrst, 'reload schema';
COMMIT;
