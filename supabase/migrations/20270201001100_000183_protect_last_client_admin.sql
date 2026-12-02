-- Valida o estado final da transação, inclusive operações concorrentes.
BEGIN;
CREATE OR REPLACE FUNCTION public.guard_last_client_admin()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
BEGIN
  IF OLD.role NOT IN ('client_admin', 'owner', 'admin') OR OLD.status <> 'active' THEN
    RETURN NULL;
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.client_id = OLD.client_id
     AND NEW.role IN ('client_admin', 'owner', 'admin') AND NEW.status = 'active' THEN
    RETURN NULL;
  END IF;
  -- Em snapshots antigos a espera por lock não renova a visão; falhar fechado.
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION USING ERRCODE = '40001', MESSAGE = 'LAST_CLIENT_ADMIN_REQUIRES_READ_COMMITTED';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('last-client-admin:' || OLD.client_id, 0));
  -- Exclusão integral da empresa é um fluxo administrativo distinto e atômico.
  IF EXISTS (SELECT 1 FROM public.clients c WHERE c.id = OLD.client_id)
     AND NOT EXISTS (
       SELECT 1 FROM public.client_memberships m
       WHERE m.client_id = OLD.client_id
         AND m.role IN ('client_admin', 'owner', 'admin') AND m.status = 'active'
     ) THEN
    RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'LAST_CLIENT_ADMIN';
  END IF;
  RETURN NULL;
END;
$$;
REVOKE ALL ON FUNCTION public.guard_last_client_admin() FROM PUBLIC;
CREATE CONSTRAINT TRIGGER guard_last_client_admin
AFTER DELETE OR UPDATE ON public.client_memberships
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
EXECUTE FUNCTION public.guard_last_client_admin();
COMMIT;
