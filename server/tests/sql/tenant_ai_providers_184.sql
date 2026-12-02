\set ON_ERROR_STOP on
-- Execute apenas em banco descartável: nunca em banco de cliente.
SELECT current_database() LIKE 'byok_provider_test%' AS isolated \gset
\if :isolated
\else
  \echo 'Banco descartável byok_provider_test* obrigatório'
  \quit 3
\endif
DO $$ BEGIN
  IF current_setting('server_version_num')::int NOT BETWEEN 170000 AND 179999 THEN
    RAISE EXCEPTION 'PostgreSQL 17 required';
  END IF;
END $$;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role') THEN CREATE ROLE service_role; END IF;
END $$;
CREATE TABLE public.clients(id text PRIMARY KEY);
CREATE TABLE public.ai_usage_events(id bigint);
\ir ../../../supabase/migrations/20270113_000122_client_ai_settings.sql
INSERT INTO clients VALUES ('legacy'),('a'),('b');
INSERT INTO client_ai_settings(client_id) VALUES ('legacy');
CREATE TEMP TABLE original_privs AS SELECT relrowsecurity, relforcerowsecurity, relacl::text FROM pg_class WHERE oid='public.client_ai_settings'::regclass;
\ir ../../../supabase/migrations/20270201001200_000184_client_ai_providers.sql
INSERT INTO client_ai_settings(client_id,mode,provider,model,encrypted_api_key) VALUES
('a','byok','anthropic','claude-haiku-5-5','fixture-a'),('b','byok','google','gemini-3.5-flash-lite','fixture-b');
DO $$ BEGIN
  IF (SELECT provider FROM client_ai_settings WHERE client_id='legacy') <> 'openai' THEN RAISE EXCEPTION 'legacy changed'; END IF;
  IF (SELECT model FROM client_ai_settings WHERE client_id='legacy') <> 'gpt-4.1-mini' THEN RAISE EXCEPTION 'legacy model changed'; END IF;
  IF EXISTS ((SELECT relrowsecurity,relforcerowsecurity,relacl::text FROM pg_class WHERE oid='public.client_ai_settings'::regclass) EXCEPT SELECT * FROM original_privs) THEN RAISE EXCEPTION 'privileges changed'; END IF;
  BEGIN UPDATE client_ai_settings SET provider='google' WHERE client_id='a'; RAISE EXCEPTION 'cross-provider model accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
  BEGIN UPDATE client_ai_settings SET mode='platform_managed' WHERE client_id='b'; RAISE EXCEPTION 'managed google accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
  BEGIN UPDATE client_ai_settings SET model='unimplemented' WHERE client_id='a'; RAISE EXCEPTION 'unknown model accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
  BEGIN UPDATE client_ai_settings SET provider='unimplemented' WHERE client_id='a'; RAISE EXCEPTION 'unknown provider accepted'; EXCEPTION WHEN check_violation THEN NULL; END;
END $$;
-- A revogação da #642 continua sem fallback e sem alterar outro tenant.
UPDATE client_ai_settings SET encrypted_api_key='',credential_status='missing' WHERE client_id='a';
DO $$ BEGIN
  IF (SELECT mode FROM client_ai_settings WHERE client_id='a') <> 'byok' THEN RAISE EXCEPTION 'revocation enabled fallback'; END IF;
  IF (SELECT encrypted_api_key FROM client_ai_settings WHERE client_id='b') <> 'fixture-b' THEN RAISE EXCEPTION 'other tenant changed'; END IF;
  IF has_table_privilege('authenticated','public.client_ai_settings','SELECT') OR has_table_privilege('authenticated','public.client_ai_settings','UPDATE') THEN RAISE EXCEPTION 'browser secret access'; END IF;
END $$;
