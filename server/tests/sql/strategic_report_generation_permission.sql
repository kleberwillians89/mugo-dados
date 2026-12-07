\set ON_ERROR_STOP on
-- Minimal isolated fixture of the existing constraint, then the exact migration.
CREATE TABLE public.client_member_permissions (
    client_id text NOT NULL, user_id uuid NOT NULL, permission_code text NOT NULL, granted boolean NOT NULL,
    PRIMARY KEY (client_id,user_id,permission_code),
    CONSTRAINT client_member_permissions_permission_code_check
    CHECK (permission_code ~ '^[a-z_]+[.](view|edit)$' OR permission_code IN ('tasks.all','tasks.approve'))
);
ALTER TABLE public.client_member_permissions ENABLE ROW LEVEL SECURITY;
CREATE ROLE anon;
CREATE ROLE authenticated;
CREATE ROLE service_role BYPASSRLS; -- Same role semantics as Supabase.
GRANT SELECT ON public.client_member_permissions TO authenticated;
GRANT ALL ON public.client_member_permissions TO service_role;
INSERT INTO public.client_member_permissions VALUES ('tenant','00000000-0000-4000-8000-000000000001','social_report.edit',true);
\ir ../../../supabase/migrations/20270202000800_000202_strategic_report_generation_permission.sql
DO $$ BEGIN
    ASSERT (SELECT count(*)=1 FROM public.client_member_permissions);
    ASSERT (SELECT relrowsecurity FROM pg_class WHERE oid='public.client_member_permissions'::regclass);
    ASSERT NOT has_table_privilege('authenticated','public.client_member_permissions','INSERT');
    ASSERT NOT has_table_privilege('anon','public.client_member_permissions','INSERT');
END $$;
SET ROLE service_role;
INSERT INTO public.client_member_permissions VALUES ('tenant','00000000-0000-4000-8000-000000000001','social_report.generate',true);
DO $$ BEGIN
    BEGIN
        INSERT INTO public.client_member_permissions VALUES ('tenant','00000000-0000-4000-8000-000000000001','other.generate',true);
        RAISE EXCEPTION 'unexpected generic generation permission';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
END $$;
RESET ROLE;
SELECT 'strategic_report_generation_permission_ok';
