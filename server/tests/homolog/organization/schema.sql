\set ON_ERROR_STOP on
-- Minimal canonical tables used by 000205-000211 and 000228, on top of the
-- real GoTrue auth schema. Mirrors server/tests/sql/organization_foundation.sql
-- with Supabase-like permissive default grants (the realistic worst case).
grant usage on schema auth to migrator,anon,authenticated,service_role;
grant execute on function auth.uid() to migrator,anon,authenticated,service_role;
grant select,update,trigger,references on auth.users to migrator;
create table public.clients(id text primary key,name text not null,trade_name text,status text not null default 'active',created_at timestamptz not null default now(),task_archive_days int);
create table public.client_memberships(user_id uuid,client_id text,role text,status text,id uuid primary key default gen_random_uuid(),permission_preset text,view_all boolean not null default false,access_total boolean not null default false,updated_at timestamptz default now(),username text,created_at timestamptz not null default now(),unique(user_id,client_id));
create table public.platform_admins(user_id uuid primary key,role text not null,granted_at timestamptz not null default now());
create table public.client_member_permissions(user_id uuid,client_id text,permission_code text,granted boolean not null default true,primary key(client_id,user_id,permission_code));
create table public.tenant_commercial_modules(client_id text primary key,operation_mode text,version bigint,module_keys jsonb not null default '[]'::jsonb,updated_at timestamptz not null default now());
create table public.user_invitations(email text,client_id text,accepted_at timestamptz,revoked_at timestamptz,expires_at timestamptz);
create table public.member_departments(user_id uuid,department text,updated_by uuid,updated_at timestamptz default now(),primary key(user_id,department));
-- Representative tenant data protected by the existing RLS helper.
create table public.homolog_tenant_notes(id bigserial primary key,client_id text not null references public.clients(id),body text not null);
alter table public.homolog_tenant_notes enable row level security;
alter table public.client_memberships enable row level security;
do $$ declare t text; begin
 foreach t in array array['clients','client_memberships','platform_admins','client_member_permissions','tenant_commercial_modules','user_invitations','member_departments','homolog_tenant_notes'] loop
  execute format('alter table public.%I owner to migrator',t);
  execute format('grant all on public.%I to anon,authenticated,service_role',t);
 end loop;
end $$;
grant usage,select on sequence public.homolog_tenant_notes_id_seq to authenticated,service_role;
set role migrator;
create function public.is_client_member(p_client_id text)
returns boolean language sql stable security definer set search_path=public as $$
 select exists(select 1 from public.client_memberships m where m.client_id=p_client_id and m.user_id=auth.uid());
$$;
create function public.is_client_member(p_client_id uuid)
returns boolean language sql stable security definer set search_path=public as $$
 select exists(select 1 from public.client_memberships m where m.client_id=p_client_id::text and m.user_id=auth.uid());
$$;
create policy homolog_notes_member_read on public.homolog_tenant_notes for select to authenticated using (public.is_client_member(client_id));
create policy memberships_self_read on public.client_memberships for select to authenticated using (user_id=auth.uid());
\ir ../../../../supabase/migrations/20270202001100_000205_tenant_member_departments.sql
\ir ../../../../supabase/migrations/20270202001200_000206_independent_delegation_atomic.sql
\ir ../../../../supabase/migrations/20270202001300_000207_independent_member_lifecycle.sql
\ir ../../../../supabase/migrations/20270202001400_000208_independent_member_create.sql
\ir ../../../../supabase/migrations/20270202001500_000209_independent_local_admin.sql
\ir ../../../../supabase/migrations/20270202001600_000210_independent_admin_permissions.sql
\ir ../../../../supabase/migrations/20270202001700_000211_independent_legacy_fence.sql
alter default privileges in schema public grant all on tables to anon,authenticated,service_role;
\ir ../../../../supabase/migrations/20270202003400_000228_organization_foundation.sql
