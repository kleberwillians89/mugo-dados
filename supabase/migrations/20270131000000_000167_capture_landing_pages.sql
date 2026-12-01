BEGIN;
ALTER TABLE public.lead_capture_sources
  ADD COLUMN landing_page jsonb;

CREATE TABLE public.capture_landing_daily (
  source_id uuid NOT NULL REFERENCES public.lead_capture_sources(id) ON DELETE CASCADE,
  day date NOT NULL DEFAULT (now() AT TIME ZONE 'UTC')::date,
  metric text NOT NULL CHECK (metric IN ('visits', 'whatsapp', 'pix')),
  total bigint NOT NULL DEFAULT 1,
  PRIMARY KEY (source_id, day, metric)
);

ALTER TABLE public.capture_landing_daily ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.capture_landing_daily FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.capture_landing_daily TO service_role;

CREATE FUNCTION public.increment_capture_landing_metric(p_source uuid, p_metric text)
RETURNS void LANGUAGE sql SET search_path = public AS $$
  INSERT INTO capture_landing_daily (source_id, metric) VALUES (p_source, p_metric)
  ON CONFLICT (source_id, day, metric) DO UPDATE
  SET total = capture_landing_daily.total + 1;
$$;
REVOKE ALL ON FUNCTION public.increment_capture_landing_metric(uuid, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.increment_capture_landing_metric(uuid, text) TO service_role;
NOTIFY pgrst, 'reload schema';
COMMIT;
