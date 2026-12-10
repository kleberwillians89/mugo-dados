-- Disposable homologation database. Synthetic data only; never production.
create role anon nologin;
create role authenticated nologin;
create role service_role nologin bypassrls;
create role authenticator login password 'homolog-authenticator' noinherit;
grant anon,authenticated,service_role to authenticator;
create role supabase_auth_admin login password 'homolog-auth' createrole noinherit;
create role migrator login password 'homolog-migrator' nosuperuser;
create schema auth authorization supabase_auth_admin;
grant create on database postgres to supabase_auth_admin,migrator;
grant usage on schema public to anon,authenticated,service_role,migrator;
grant create on schema public to migrator;
alter role supabase_auth_admin set search_path=auth;
