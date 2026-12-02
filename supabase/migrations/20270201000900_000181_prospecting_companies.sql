BEGIN;

CREATE TABLE public.prospecting_companies (
  client_id text NOT NULL REFERENCES public.clients(id) ON DELETE CASCADE,
  external_key text NOT NULL,
  name text NOT NULL,
  category text NOT NULL,
  location text NOT NULL,
  website text NOT NULL DEFAULT '',
  email text NOT NULL DEFAULT '',
  phone text NOT NULL DEFAULT '',
  source text NOT NULL DEFAULT 'apify',
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (client_id, external_key)
);

CREATE INDEX prospecting_companies_recent_idx
  ON public.prospecting_companies (client_id, created_at DESC);

ALTER TABLE public.prospecting_companies ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.prospecting_companies FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.prospecting_companies TO service_role;
NOTIFY pgrst, 'reload schema';

COMMIT;
