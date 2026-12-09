\set ON_ERROR_STOP on
create role anon;
create role authenticated;
create role service_role bypassrls;
create role migrator nosuperuser;
create schema auth;
grant usage on schema auth,public to migrator,service_role,authenticated,anon;
grant create on schema public to migrator;
create table auth.users(id uuid primary key);
create table public.clients(id text primary key);
create table public.client_memberships(user_id uuid,client_id text,role text,status text);
grant references on auth.users,public.clients to migrator;
insert into auth.users values ('11111111-1111-4111-8111-111111111111');
insert into public.clients values ('shop1'),('shop2'),('shop3'),('shop4'),('foreign'),('legacy');
insert into public.client_memberships values ('11111111-1111-4111-8111-111111111111','legacy','viewer','active');
set role migrator;
alter default privileges in schema public grant all on tables to anon,authenticated,service_role;
\ir ../../../supabase/migrations/20270202003400_000228_organization_foundation.sql
do $$ begin
 assert (select count(*)=3 from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relname in ('organizations','organization_clients','organization_memberships') and c.relrowsecurity);
 assert (select count(*)=0 from public.organizations);
 assert (select count(*)=0 from public.organization_clients);
 assert (select count(*)=0 from public.organization_memberships);
end $$;
insert into public.organizations(id,name) values ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','Rede Shopping'),('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','Outra organização');
insert into public.organization_clients(organization_id,client_id)
select 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',id from (values ('shop1'),('shop2'),('shop3'),('shop4')) t(id);
insert into public.organization_clients(organization_id,client_id) values ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','foreign');
insert into public.organization_memberships(organization_id,user_id,role) values ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','11111111-1111-4111-8111-111111111111','organization_admin');
do $$ begin
 begin
  insert into public.organization_clients(organization_id,client_id) values ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','shop1');
  raise exception 'duplicate active owner accepted';
 exception when unique_violation then null; end;
 begin
  insert into public.organization_clients(organization_id,client_id) values ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','missing');
  raise exception 'unknown client accepted';
 exception when foreign_key_violation then null; end;
 begin
  insert into public.organization_memberships(organization_id,user_id,role) values ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','11111111-1111-4111-8111-111111111111','platform_admin');
  raise exception 'global role accepted';
 exception when check_violation then null; end;
 begin
  delete from public.organizations where id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  raise exception 'deleted linked organization';
 exception when foreign_key_violation then null; end;
end $$;
insert into public.organization_clients(organization_id,client_id,status) values ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','shop1','inactive');
do $$ begin
 begin
  update public.organization_clients set status='active' where organization_id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb' and client_id='shop1';
  raise exception 'conflicting reactivation accepted';
 exception when unique_violation then null; end;
end $$;
reset role;
do $$ begin
 assert (select count(*)=1 from public.client_memberships);
 assert (select client_id='legacy' and role='viewer' from public.client_memberships);
end $$;
do $$
declare t text; r text; p text;
begin
 foreach t in array array['organizations','organization_clients','organization_memberships'] loop
  foreach r in array array['anon','authenticated','service_role'] loop
   foreach p in array array['SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER'] loop
    assert has_table_privilege(r,'public.'||t,p) = (r='service_role' and p='SELECT'), 'unexpected grant: '||r||' '||t||' '||p;
   end loop;
  end loop;
 end loop;
end $$;
set role authenticated;
do $$ begin
 begin perform 1 from public.organization_memberships; raise exception 'authenticated read allowed'; exception when insufficient_privilege then null; end;
 begin update public.organization_clients set status='inactive'; raise exception 'authenticated update allowed'; exception when insufficient_privilege then null; end;
end $$;
reset role;
set role anon;
do $$ begin
 begin perform 1 from public.organizations; raise exception 'anon read allowed'; exception when insufficient_privilege then null; end;
end $$;
reset role;
set role service_role;
do $$ begin
 assert (select count(*)=2 from public.organizations);
 assert (select count(*)=4 from public.organization_clients where organization_id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa' and status='active');
 begin delete from public.organization_clients; raise exception 'service write allowed'; exception when insufficient_privilege then null; end;
end $$;
reset role;
select 'organization foundation assertions passed' as result;
