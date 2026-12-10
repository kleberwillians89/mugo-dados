\set ON_ERROR_STOP on
create role anon;
create role authenticated;
create role service_role bypassrls;
create role migrator nosuperuser;
create schema auth;
grant usage on schema auth,public to migrator,service_role,authenticated,anon;
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('fixture.user_id',true),'')::uuid $$;
grant create on schema public to migrator;
grant create on database postgres to migrator;
create table auth.users(id uuid primary key,email text,email_confirmed_at timestamptz,banned_until timestamptz,last_sign_in_at timestamptz,created_at timestamptz default clock_timestamp(),raw_user_meta_data jsonb);
grant select,update,trigger on auth.users to migrator;
create table public.clients(id text primary key,name text not null,status text not null default 'active');
grant select on public.clients to service_role,migrator;
grant update on public.clients to migrator;
create table public.client_memberships(user_id uuid,client_id text,role text,status text,id uuid primary key default gen_random_uuid(),permission_preset text,view_all boolean not null default false,access_total boolean not null default false,updated_at timestamptz default now(),username text,unique(user_id,client_id));
create table public.platform_admins(user_id uuid primary key,role text not null);
create table public.client_member_permissions(user_id uuid,client_id text,permission_code text,granted boolean not null default true,primary key(client_id,user_id,permission_code));
create table public.tenant_commercial_modules(client_id text primary key,operation_mode text,version bigint,module_keys jsonb not null default '[]'::jsonb);
create table public.user_invitations(email text,client_id text,accepted_at timestamptz,revoked_at timestamptz,expires_at timestamptz);
grant select on public.tenant_commercial_modules,public.client_member_permissions to service_role;
grant select,update on public.client_member_permissions to migrator;
grant select,update on public.platform_admins,public.client_memberships to migrator;
grant select on public.platform_admins,public.client_memberships to service_role;
grant references on auth.users,public.clients to migrator;
insert into auth.users(id) values ('11111111-1111-4111-8111-111111111111'),('22222222-2222-4222-8222-222222222222'),('33333333-3333-4333-8333-333333333333'),('44444444-4444-4444-8444-444444444444'),('55555555-5555-4555-8555-555555555555');
insert into public.clients(id,name) select x,x from unnest(array['shop1','shop2','shop3','shop4','foreign','legacy']) x;
insert into public.client_memberships values ('11111111-1111-4111-8111-111111111111','legacy','viewer','active'),('44444444-4444-4444-8444-444444444444','shop1','client_admin','active'),('33333333-3333-4333-8333-333333333333','shop2','viewer','active');
insert into auth.users(id) values ('66666666-6666-4666-8666-666666666666'),('77777777-7777-4777-8777-777777777777'),('88888888-8888-4888-8888-888888888888');
insert into public.platform_admins values ('66666666-6666-4666-8666-666666666666','platform_admin');
create table public.member_departments(user_id uuid,department text,updated_by uuid,updated_at timestamptz default now(),primary key(user_id,department));
alter table public.member_departments owner to migrator;
alter table public.platform_admins owner to migrator;
alter table public.client_memberships owner to migrator;
alter table public.client_member_permissions owner to migrator;
alter table public.tenant_commercial_modules owner to migrator;
alter table public.user_invitations owner to migrator;
grant select,insert,update,delete on public.client_memberships,public.client_member_permissions,public.tenant_commercial_modules,public.user_invitations,public.platform_admins to service_role;
set role migrator;
create function public.is_client_member(p_client_id text)
returns boolean language sql stable security definer set search_path=public as $$
 select exists(select 1 from public.client_memberships m where m.client_id=p_client_id and m.user_id=auth.uid());
$$;
create function public.is_client_member(p_client_id uuid)
returns boolean language sql stable security definer set search_path=public as $$
 select exists(select 1 from public.client_memberships m where m.client_id=p_client_id::text and m.user_id=auth.uid());
$$;
\ir ../../../supabase/migrations/20270202001100_000205_tenant_member_departments.sql
\ir ../../../supabase/migrations/20270202001200_000206_independent_delegation_atomic.sql
\ir ../../../supabase/migrations/20270202001300_000207_independent_member_lifecycle.sql
\ir ../../../supabase/migrations/20270202001400_000208_independent_member_create.sql
\ir ../../../supabase/migrations/20270202001500_000209_independent_local_admin.sql
\ir ../../../supabase/migrations/20270202001600_000210_independent_admin_permissions.sql
\ir ../../../supabase/migrations/20270202001700_000211_independent_legacy_fence.sql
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
 assert (select count(*)=3 from public.client_memberships);
 assert (select client_id='legacy' and role='viewer' from public.client_memberships where user_id='11111111-1111-4111-8111-111111111111');
end $$;
do $$
declare t text; r text; p text;
begin
 foreach t in array array['organizations','organization_clients','organization_memberships','organization_audit_events'] loop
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
insert into public.organization_memberships(organization_id,user_id,role) values
 ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','22222222-2222-4222-8222-222222222222','organization_manager'),
 ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','33333333-3333-4333-8333-333333333333','organization_member'),
 ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','55555555-5555-4555-8555-555555555555','organization_manager');
do $$ begin
 assert not has_function_privilege('authenticated','public.read_organization_overview_scope(uuid,uuid)','EXECUTE');
 assert not has_function_privilege('anon','public.read_organization_overview_scope(uuid,uuid)','EXECUTE');
end $$;
set role service_role;
do $$
declare org uuid:='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'; actor uuid; payload jsonb;
begin
 foreach actor in array array['11111111-1111-4111-8111-111111111111','22222222-2222-4222-8222-222222222222']::uuid[] loop
  payload:=public.read_organization_overview_scope(org,actor);
  assert jsonb_array_length(payload->'clients')=4;
  assert (select array_agg(x->>'client_id' order by x->>'client_id')=array['shop1','shop2','shop3','shop4'] from jsonb_array_elements(payload->'clients') x);
 end loop;
 foreach actor in array array['33333333-3333-4333-8333-333333333333','44444444-4444-4444-8444-444444444444','55555555-5555-4555-8555-555555555555']::uuid[] loop
  begin perform public.read_organization_overview_scope(org,actor); raise exception 'unapproved overview'; exception when insufficient_privilege then null; end;
 end loop;
 assert jsonb_array_length(public.read_organization_overview_scope('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','55555555-5555-4555-8555-555555555555')->'clients')=1;
end $$;
reset role;
update public.organization_memberships set status='inactive' where user_id='22222222-2222-4222-8222-222222222222';
update public.organization_clients set status='inactive' where client_id='shop4';
set role service_role;
do $$ begin
 begin perform public.read_organization_overview_scope('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','22222222-2222-4222-8222-222222222222'); raise exception 'revoked manager allowed'; exception when insufficient_privilege then null; end;
 assert jsonb_array_length(public.read_organization_overview_scope('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','11111111-1111-4111-8111-111111111111')->'clients')=3;
end $$;
reset role;
update public.organizations set status='inactive' where id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
set role service_role;
do $$ begin
 begin perform public.read_organization_overview_scope('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','11111111-1111-4111-8111-111111111111'); raise exception 'inactive organization allowed'; exception when insufficient_privilege then null; end;
end $$;
reset role;
do $$ begin assert (select count(*)=3 from public.client_memberships); end $$;
select 'organization foundation assertions passed' as result;

-- Administrative commands: no direct writes, no privilege inheritance, no
-- arbitrary external directory, transactional audit and optimistic version.
set role service_role;
do $$
declare
 root uuid:='66666666-6666-4666-8666-666666666666';
 admin uuid:='77777777-7777-4777-8777-777777777777';
 colleague uuid:='88888888-8888-4888-8888-888888888888';
 external_user uuid:='55555555-5555-4555-8555-555555555555';
 org uuid;
 result jsonb;
 n integer;
begin
 begin perform public.create_organization(admin,'Unauthorized',colleague); raise exception 'non-global provision allowed'; exception when insufficient_privilege then null; end;
 begin perform public.create_organization(root,'Internal target',root); raise exception 'internal enrollment allowed'; exception when insufficient_privilege then null; end;
 org:=(public.create_organization(root,'Carteira sintética',admin)->>'organization_id')::uuid;
 assert (select count(*)=1 from public.organization_memberships where organization_id=org and role='organization_admin');
 assert (select count(*)=1 from public.organization_audit_events where organization_id=org and event_type='created');
 begin perform public.change_organization_member(org,admin,colleague,0,'organization_member','active'); raise exception 'local directory enrollment allowed'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_member(org,root,admin,1,'organization_member','active'); raise exception 'last admin demoted'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_member(org,root,admin,1,'organization_admin','inactive'); raise exception 'last admin revoked'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_member(org,root,colleague,0,'agency_admin','active'); raise exception 'global role accepted'; exception when invalid_parameter_value then null; end;
 begin perform public.change_organization_member(org,root,root,0,'organization_admin','active'); raise exception 'self mutation allowed'; exception when invalid_parameter_value then null; end;
 result:=public.change_organization_member(org,root,colleague,0,'organization_member','active');
 assert (result->>'version')::integer=1;
 begin perform public.change_organization_member(org,colleague,admin,1,'organization_member','active'); raise exception 'employee admin allowed'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_member(org,external_user,admin,1,'organization_member','active'); raise exception 'foreign manager write allowed'; exception when insufficient_privilege then null; end;
 result:=public.change_organization_member(org,admin,colleague,1,'organization_manager','active');
 assert (result->>'version')::integer=2;
 begin perform public.change_organization_member(org,colleague,admin,1,'organization_admin','inactive'); raise exception 'manager write allowed'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_member(org,admin,colleague,1,'organization_admin','active'); raise exception 'stale member write allowed'; exception when serialization_failure then null; end;
 result:=public.change_organization_member(org,admin,colleague,2,'organization_admin','active');
 assert (result->>'version')::integer=3;
 result:=public.change_organization_member(org,colleague,admin,1,'organization_admin','inactive');
 assert result->>'status'='inactive';
 begin perform public.change_organization_member(org,admin,colleague,3,'organization_member','active'); raise exception 'revoked admin write allowed'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_member(org,colleague,admin,2,'organization_admin','active'); raise exception 'local re-enrollment allowed'; exception when insufficient_privilege then null; end;
 result:=public.change_organization_member(org,root,admin,2,'organization_member','active');
 assert (result->>'version')::integer=3;
 begin perform public.change_organization_client(org,colleague,'legacy',0,'active'); raise exception 'local portfolio transfer allowed'; exception when insufficient_privilege then null; end;
 result:=public.change_organization_client(org,root,'legacy',0,'active');
 assert (result->>'version')::integer=1;
 begin perform public.change_organization_client(org,root,'foreign',0,'active'); raise exception 'cross portfolio transfer allowed'; exception when unique_violation then null; end;
 begin perform public.change_organization_client(org,root,'missing',0,'active'); raise exception 'missing client allowed'; exception when foreign_key_violation then null; end;
 begin perform public.change_organization_client(org,root,'legacy',0,'inactive'); raise exception 'stale client write allowed'; exception when serialization_failure then null; end;
 result:=public.change_organization_client(org,root,'legacy',1,'inactive');
 assert (result->>'version')::integer=2;
 assert (select count(*)=8 from public.organization_audit_events where organization_id=org);
 assert (select count(*)=1 from public.organization_memberships where organization_id=org and status='active' and role='organization_admin');
 begin update public.organization_memberships set role='organization_admin' where organization_id=org; raise exception 'direct write allowed'; exception when insufficient_privilege then null; end;
 begin delete from public.organization_audit_events where organization_id=org; raise exception 'audit delete allowed'; exception when insufficient_privilege then null; end;
 begin perform mugo_organization_private.is_global(root); raise exception 'helper execution allowed'; exception when insufficient_privilege then null; end;
end $$;
reset role;
do $$ begin
 assert (select count(*)=3 from public.client_memberships);
 assert not has_function_privilege('authenticated','public.create_organization(uuid,text,uuid)','EXECUTE');
 assert not has_function_privilege('anon','public.change_organization_member(uuid,uuid,uuid,bigint,text,text)','EXECUTE');
 assert not has_schema_privilege('authenticated','mugo_organization_private','USAGE');
 begin delete from auth.users where id='88888888-8888-4888-8888-888888888888'; raise exception 'last admin auth cascade allowed'; exception when foreign_key_violation then null; end;
end $$;
select 'organization administrative assertions passed' as result;

-- A real failure in the audit writer must roll back the administrative change.
create function public.fixture_reject_org_audit() returns trigger language plpgsql as $$
begin raise exception 'fixture audit failure' using errcode='P0001'; end;
$$;
create trigger fixture_reject_org_audit before insert on public.organization_audit_events
 for each row execute function public.fixture_reject_org_audit();
set role service_role;
do $$
declare
 org uuid;
begin
 select id into org from public.organizations where name='Carteira sintética';
 begin
  perform public.change_organization_member(org,'66666666-6666-4666-8666-666666666666','77777777-7777-4777-8777-777777777777',3,'organization_manager','active');
  raise exception 'audit failure did not roll back' using errcode='XX000';
 exception when raise_exception then assert sqlerrm='fixture audit failure'; end;
 assert (select version=3 and role='organization_member' from public.organization_memberships
   where organization_id=org and user_id='77777777-7777-4777-8777-777777777777');
 assert (select count(*)=8 from public.organization_audit_events where organization_id=org);
 begin
  perform public.create_organization('66666666-6666-4666-8666-666666666666','Orphan fixture','99999999-9999-4999-8999-999999999999');
  raise exception 'unknown identity accepted';
 exception when foreign_key_violation then null; end;
 assert not exists(select 1 from public.organizations where name='Orphan fixture');
end $$;
reset role;
drop trigger fixture_reject_org_audit on public.organization_audit_events;
drop function public.fixture_reject_org_audit();
select 'organization audit rollback assertions passed' as result;

set role service_role;
do $$
declare org uuid; payload jsonb; actor uuid;
begin
 select id into org from public.organizations where name='Carteira sintética';
 payload:=public.read_organization_roster(org,'66666666-6666-4666-8666-666666666666');
 assert jsonb_array_length(payload->'members')=2;
 assert jsonb_array_length(payload->'clients')=1;
 assert payload->'clients'->0->>'client_id'='legacy';
 assert jsonb_array_length(public.read_organization_roster(org,'88888888-8888-4888-8888-888888888888')->'clients')=0;
 assert jsonb_array_length(public.read_organization_roster(org,'88888888-8888-4888-8888-888888888888')->'members')=2;
 assert jsonb_array_length(public.read_organization_overview_scope(org,'66666666-6666-4666-8666-666666666666')->'clients')=0;
 foreach actor in array array['77777777-7777-4777-8777-777777777777','55555555-5555-4555-8555-555555555555','44444444-4444-4444-8444-444444444444']::uuid[] loop
  begin perform public.read_organization_roster(org,actor); raise exception 'unauthorized roster'; exception when insufficient_privilege then null; end;
 end loop;
end $$;
reset role;
do $$ begin
 assert not has_function_privilege('authenticated','public.read_organization_roster(uuid,uuid)','EXECUTE');
end $$;
select 'organization roster assertions passed' as result;

-- Invites are deliberately a separate fixture; existing concurrency assertions
-- depend on the earlier org's member and audit versions.
insert into auth.users(id,email,email_confirmed_at) values
 ('10101010-1010-4010-8010-101010101010','invite-admin@example.test',now()),
 ('12121212-1212-4212-8212-121212121212','invitee@example.test',now()),
 ('13131313-1313-4313-8313-131313131313','other@example.test',now()),
 ('14141414-1414-4414-8414-141414141414','unconfirmed@example.test',null),
 ('15151515-1515-4515-8515-151515151515','second-admin@example.test',now()),
 ('16161616-1616-4616-8616-161616161616','banned@example.test',now()),
 ('17171717-1717-4717-8717-171717171717','internal@example.test',now());
update auth.users set banned_until=now()+interval '1 day' where email='banned@example.test';
insert into public.client_memberships values ('17171717-1717-4717-8717-171717171717','legacy','agency_admin','inactive');
set role service_role;
do $$
declare
 root uuid:='66666666-6666-4666-8666-666666666666';
 admin uuid:='10101010-1010-4010-8010-101010101010';
 invitee uuid:='12121212-1212-4212-8212-121212121212';
 other uuid:='13131313-1313-4313-8313-131313131313';
 unconfirmed uuid:='14141414-1414-4414-8414-141414141414';
 second_admin uuid:='15151515-1515-4515-8515-151515151515';
 banned uuid:='16161616-1616-4616-8616-161616161616';
 internal_user uuid:='17171717-1717-4717-8717-171717171717';
 org uuid; another_org uuid; invitation uuid; pending uuid; result jsonb;
begin
 org:=(public.create_organization(root,'Invite fixture',admin)->>'organization_id')::uuid;
 another_org:=(public.create_organization(root,'Other invite fixture',second_admin)->>'organization_id')::uuid;
 begin perform public.create_organization_invitation(org,other,'someone@example.test',repeat('a',64)); raise exception 'unauthorized invite allowed'; exception when insufficient_privilege then null; end;
 result:=public.create_organization_invitation(org,admin,'INVITEE@example.test',repeat('a',64));
 invitation:=(result->>'invitation_id')::uuid;
 assert result->>'status'='pending' and not result ? 'token_hash';
 assert (select count(*)=1 from public.organization_memberships where organization_id=org);
 assert public.read_organization_roster(org,admin)->'invitations'->0->>'email'='invitee@example.test';
 assert not (public.read_organization_roster(org,admin)->'invitations'->0 ? 'token_hash');
 assert jsonb_array_length(public.read_organization_roster(another_org,second_admin)->'invitations')=0;
 begin perform public.create_organization_invitation(org,admin,'invitee@example.test',repeat('b',64)); raise exception 'duplicate invite allowed'; exception when unique_violation then null; end;
 begin perform public.accept_organization_invitation(org,invitee,invitation,repeat('b',64)); raise exception 'wrong secret allowed'; exception when insufficient_privilege then null; end;
 begin perform public.accept_organization_invitation(org,other,invitation,repeat('a',64)); raise exception 'wrong email allowed'; exception when insufficient_privilege then null; end;
 begin perform public.accept_organization_invitation(another_org,invitee,invitation,repeat('a',64)); raise exception 'wrong org allowed'; exception when insufficient_privilege then null; end;
 begin perform public.revoke_organization_invitation(another_org,second_admin,invitation); raise exception 'cross org revocation allowed'; exception when insufficient_privilege then null; end;
 result:=public.accept_organization_invitation(org,invitee,invitation,repeat('a',64));
 assert result->>'role'='organization_member';
 assert result->>'user_id'=invitee::text;
 assert jsonb_array_length(public.read_organization_roster(org,admin)->'invitations')=0;
 begin perform public.accept_organization_invitation(org,invitee,invitation,repeat('a',64)); raise exception 'replay allowed'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_overview_scope(org,invitee); raise exception 'invite granted overview'; exception when insufficient_privilege then null; end;
 pending:=(public.create_organization_invitation(org,admin,'other@example.test',repeat('b',64))->>'invitation_id')::uuid;
 perform public.revoke_organization_invitation(org,admin,pending);
 begin perform public.accept_organization_invitation(org,other,pending,repeat('b',64)); raise exception 'revoked invite allowed'; exception when insufficient_privilege then null; end;
 pending:=(public.create_organization_invitation(org,admin,'unconfirmed@example.test',repeat('c',64))->>'invitation_id')::uuid;
 begin perform public.accept_organization_invitation(org,unconfirmed,pending,repeat('c',64)); raise exception 'unconfirmed email allowed'; exception when insufficient_privilege then null; end;
 pending:=(public.create_organization_invitation(org,admin,'banned@example.test',repeat('d',64))->>'invitation_id')::uuid;
 begin perform public.accept_organization_invitation(org,banned,pending,repeat('d',64)); raise exception 'banned identity allowed'; exception when insufficient_privilege then null; end;
 pending:=(public.create_organization_invitation(org,admin,'internal@example.test',repeat('e',64))->>'invitation_id')::uuid;
 begin perform public.accept_organization_invitation(org,internal_user,pending,repeat('e',64)); raise exception 'internal identity allowed'; exception when insufficient_privilege then null; end;
 perform public.change_organization_member(org,admin,invitee,1,'organization_member','inactive');
 pending:=(public.create_organization_invitation(org,admin,'invitee@example.test',repeat('f',64))->>'invitation_id')::uuid;
 begin perform public.accept_organization_invitation(org,invitee,pending,repeat('f',64)); raise exception 'revoked member resurrected'; exception when insufficient_privilege then null; end;
 pending:=(public.create_organization_invitation(org,admin,'other@example.test',repeat('1',64))->>'invitation_id')::uuid;
 perform public.change_organization_member(org,root,second_admin,0,'organization_admin','active');
 perform public.change_organization_member(org,second_admin,admin,1,'organization_member','active');
 begin perform public.accept_organization_invitation(org,other,pending,repeat('1',64)); raise exception 'old inviter authority allowed'; exception when insufficient_privilege then null; end;
 assert (select count(*)=3 from public.organization_memberships where organization_id=org);
 begin perform token_hash from public.organization_invitations; raise exception 'token hashes readable'; exception when insufficient_privilege then null; end;
 begin update public.organization_invitations set status='revoked'; raise exception 'direct invitation write allowed'; exception when insufficient_privilege then null; end;
end $$;
reset role;
do $$ begin
 assert (select count(*)=4 from public.client_memberships);
 assert not has_function_privilege('authenticated','public.accept_organization_invitation(uuid,uuid,uuid,text)','EXECUTE');
 assert not has_function_privilege('anon','public.create_organization_invitation(uuid,uuid,text,text)','EXECUTE');
 assert not exists(select 1 from public.organization_audit_events where after_state::text like '%token_hash%' or after_state::text like '%@example.test%');
end $$;
select 'organization invitation assertions passed' as result;

-- Expired pending tokens are rejected and may be revoked for replacement.
set role service_role;
select public.create_organization_invitation(
 (select id from public.organizations where name='Other invite fixture'),
 '15151515-1515-4515-8515-151515151515','other@example.test',repeat('2',64));
reset role;
update public.organization_invitations set expires_at=clock_timestamp()-interval '1 second'
 where organization_id=(select id from public.organizations where name='Other invite fixture');
set role service_role;
do $$
declare org uuid; invite_id uuid;
begin
 select id into org from public.organizations where name='Other invite fixture';
 select id into invite_id from public.organization_invitations where organization_id=org and status='pending';
 begin perform public.accept_organization_invitation(org,'13131313-1313-4313-8313-131313131313',invite_id,repeat('2',64)); raise exception 'expired invitation allowed'; exception when insufficient_privilege then null; end;
 perform public.revoke_organization_invitation(org,'15151515-1515-4515-8515-151515151515',invite_id);
 perform public.create_organization_invitation(org,'15151515-1515-4515-8515-151515151515','other@example.test',repeat('3',64));
end $$;
reset role;
select 'organization invitation expiry assertions passed' as result;

-- Direct provisioning is inert until a verified first-access flow exists.
set role service_role;
do $$
declare
 admin uuid:='15151515-1515-4515-8515-151515151515';
 org uuid; req uuid:='aaaaaaaa-2222-4222-8222-aaaaaaaaaaaa';
 l text:='mgi-demo-abcdef123456'; result jsonb;
begin
 select id into org from public.organizations where name='Other invite fixture';
 begin perform public.provision_organization_member(org,'13131313-1313-4313-8313-131313131313',req,l,null); raise exception 'unauthorized reserve'; exception when insufficient_privilege then null; end;
 result:=public.provision_organization_member(org,admin,req,l,null);
 assert (result->>'new_reservation')::boolean;
 result:=public.provision_organization_member(org,admin,req,'mgi-demo-abcdef123457',null);
 assert not (result->>'new_reservation')::boolean and result->>'login'=l;
 begin perform public.provision_organization_member(org,admin,req,l,'13131313-1313-4313-8313-131313131313'); raise exception 'existing account claimed'; exception when insufficient_privilege then null; end;
 begin perform public.create_organization_invitation(org,admin,l||'@acesso.mugo.ag',repeat('8',64)); raise exception 'reserved login invited'; exception when invalid_parameter_value then null; end;
end $$;
reset role;
insert into auth.users(id,email,email_confirmed_at) values ('18181818-1818-4818-8818-181818181818','mgi-demo-abcdef123456@acesso.mugo.ag',now());
set role service_role;
do $$
declare
 org uuid; root uuid:='66666666-6666-4666-8666-666666666666';
 admin uuid:='15151515-1515-4515-8515-151515151515';
 target uuid:='18181818-1818-4818-8818-181818181818';
 req uuid:='aaaaaaaa-2222-4222-8222-aaaaaaaaaaaa'; l text:='mgi-demo-abcdef123456'; result jsonb;
begin
 select id into org from public.organizations where name='Other invite fixture';
 result:=public.provision_organization_member(org,admin,req,l,target);
 assert result->>'status'='pending_first_access';
 assert (select status='inactive' and role='organization_member' from public.organization_memberships where organization_id=org and user_id=target);
 assert public.read_organization_roster(org,admin)->'provisioning'->0->>'login'=l;
 begin perform public.change_organization_member(org,root,target,1,'organization_admin','active'); raise exception 'pending account activated'; exception when insufficient_privilege then null; end;
 begin perform public.create_organization(root,'Pending admin',target); raise exception 'pending account became initial admin'; exception when insufficient_privilege then null; end;
 begin perform public.provision_organization_member(org,admin,req,l,target); raise exception 'replayed finish'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_overview_scope(org,target); raise exception 'pending overview access'; exception when insufficient_privilege then null; end;
 assert (select count(*)=4 from public.client_memberships);
end $$;
reset role;
do $$ begin
 assert not has_function_privilege('authenticated','public.provision_organization_member(uuid,uuid,uuid,text,uuid,jsonb,boolean)','EXECUTE');
 assert not has_table_privilege('service_role','public.organization_provisioning','INSERT');
end $$;
select 'organization direct provisioning assertions passed' as result;

-- Cadastro reads only the selected member in the actor's own active portfolio.
-- Existing local memberships (even inactive) and orphan overrides are protected.
insert into public.organization_clients(organization_id,client_id)
 select id,'legacy' from public.organizations where name='Other invite fixture';
insert into public.organization_clients(organization_id,client_id)
 select id,'shop4' from public.organizations where name='Other invite fixture';
insert into public.clients(id,name,status) values
 ('org-unit-a','Unit A','active'),('org-unit-b','Unit B','active'),
 ('org-unit-c','Unit C','inactive'),('org-unit-d','Unit D','active'),('org-unit-e','Unit E','active');
insert into public.organization_clients(organization_id,client_id)
 select o.id,c.id from public.organizations o cross join public.clients c
 where o.name='Other invite fixture' and c.id in ('org-unit-a','org-unit-b','org-unit-c','org-unit-d','org-unit-e');
insert into public.tenant_commercial_modules values
 ('legacy','independent',1),('org-unit-a','independent',2),
 ('org-unit-b','agency_managed',3),('org-unit-c','independent',1),('org-unit-e','independent',4);
insert into public.client_memberships values
 ('13131313-1313-4313-8313-131313131313','legacy','viewer','active'),
 ('13131313-1313-4313-8313-131313131313','org-unit-a','viewer','inactive'),
 ('13131313-1313-4313-8313-131313131313','foreign','viewer','active');
insert into public.client_member_permissions values
 ('13131313-1313-4313-8313-131313131313','org-unit-b','meta.view');
insert into public.organization_memberships(organization_id,user_id,role,status)
 select id,'13131313-1313-4313-8313-131313131313','organization_member','active' from public.organizations where name='Other invite fixture';
set role service_role;
do $$
declare
 org uuid; admin uuid:='15151515-1515-4515-8515-151515151515';
 target uuid:='13131313-1313-4313-8313-131313131313';
 pending uuid:='18181818-1818-4818-8818-181818181818';
 root uuid:='66666666-6666-4666-8666-666666666666';
 result jsonb; item jsonb;
begin
 select id into org from public.organizations where name='Other invite fixture';
 result:=public.read_organization_operational_state(org,admin,target);
 assert result->>'member_status'='active';
 assert jsonb_array_length(result->'clients')=7;
 assert not exists(select 1 from jsonb_array_elements(result->'clients') x where x->>'client_id'='foreign');
 assert (select x->>'state'='direct_access_protected' and x->>'membership_status'='active'
   from jsonb_array_elements(result->'clients') x where x->>'client_id'='legacy');
 assert (select x->>'state'='direct_access_protected' and x->>'membership_status'='inactive'
   from jsonb_array_elements(result->'clients') x where x->>'client_id'='org-unit-a');
 assert (select x->>'state'='latent_permissions_protected'
   from jsonb_array_elements(result->'clients') x where x->>'client_id'='org-unit-b');
 assert (select x->>'state'='company_not_active'
   from jsonb_array_elements(result->'clients') x where x->>'client_id'='org-unit-c');
 assert (select x->>'state'='contract_review_required'
   from jsonb_array_elements(result->'clients') x where x->>'client_id'='org-unit-d');
 assert (select x->>'state'='contract_review_required'
   from jsonb_array_elements(result->'clients') x where x->>'client_id'='shop4');
 assert (select x->>'state'='unassigned' and x->>'access_origin'='none' and x->>'contract_version'='4'
   from jsonb_array_elements(result->'clients') x where x->>'client_id'='org-unit-e');
 assert public.read_organization_operational_state(org,root,target)=result;
 result:=public.read_organization_operational_state(org,admin,pending);
 assert (result->>'first_access_pending')::boolean;
 assert not exists(select 1 from jsonb_array_elements(result->'clients') x where x->>'state'<>'member_not_ready');
 result:=public.read_organization_operational_state(org,admin,admin);
 assert not exists(select 1 from jsonb_array_elements(result->'clients') x where x->>'state'<>'self_protected');
 begin perform public.read_organization_operational_state(org,target,target); raise exception 'employee read allowed'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_operational_state(org,admin,'55555555-5555-4555-8555-555555555555'); raise exception 'foreign target read allowed'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_operational_state(org,'55555555-5555-4555-8555-555555555555',target); raise exception 'foreign actor read allowed'; exception when insufficient_privilege then null; end;
end $$;
reset role;
-- Removing the organization membership or client link must not mutate direct
-- operational rights. The read model stops exposing detached units.
update public.organization_memberships set status='inactive' where organization_id=(select id from public.organizations where name='Other invite fixture') and user_id='13131313-1313-4313-8313-131313131313';
update public.organization_clients set status='inactive' where organization_id=(select id from public.organizations where name='Other invite fixture') and client_id='legacy';
set role service_role;
do $$
declare org uuid; payload jsonb;
begin
 select id into org from public.organizations where name='Other invite fixture';
 payload:=public.read_organization_operational_state(org,'15151515-1515-4515-8515-151515151515','13131313-1313-4313-8313-131313131313');
 assert jsonb_array_length(payload->'clients')=6;
 assert not exists(select 1 from jsonb_array_elements(payload->'clients') x where x->>'state'<>'member_not_ready');
 assert (select count(*)=2 from public.client_memberships where user_id='13131313-1313-4313-8313-131313131313' and status='active');
end $$;
reset role;
do $$ begin
 assert not has_function_privilege('authenticated','public.read_organization_operational_state(uuid,uuid,uuid)','EXECUTE');
 assert not has_function_privilege('anon','public.read_organization_operational_state(uuid,uuid,uuid)','EXECUTE');
end $$;
select 'organization operational-state assertions passed' as result;

-- Real canonical writer with the actual 000211 independent write fence.
-- The organization owns only the newly created membership UUID, never an
-- existing direct membership or existing overrides.
insert into auth.users(id,email,email_confirmed_at) values
 ('19191919-1919-4919-8919-191919191919','operational@example.test',now()),
 ('20202020-2020-4020-8020-202020202020','operational2@example.test',now()),
 ('21212121-2121-4121-8121-212121212121','latent@example.test',now());
insert into public.organization_memberships(organization_id,user_id,role)
 select id,u,'organization_member' from public.organizations cross join
 (values ('19191919-1919-4919-8919-191919191919'::uuid),('20202020-2020-4020-8020-202020202020'::uuid),('21212121-2121-4121-8121-212121212121'::uuid),('44444444-4444-4444-8444-444444444444'::uuid)) as users(u)
 where name='Other invite fixture';
-- The existing fence requires a real local admin before activation.
insert into public.client_memberships(user_id,client_id,role,status,permission_preset,view_all,access_total)
 values('44444444-4444-4444-8444-444444444444','org-unit-e','client_admin','active','administrador',true,true);
update public.tenant_commercial_modules set module_keys='["meta","social_media","reports"]' where client_id='org-unit-e';
insert into public.client_member_permissions(user_id,client_id,permission_code,granted) values('21212121-2121-4121-8121-212121212121','org-unit-e','meta.view',true);
update public.tenant_commercial_modules set membership_guard_enabled=true where client_id='org-unit-e';
insert into public.client_memberships(user_id,client_id,role,status)
 values('19191919-1919-4919-8919-191919191919','foreign','viewer','active');
set role service_role;
do $$
declare
 org uuid; admin uuid:='15151515-1515-4515-8515-151515151515';
 target uuid:='19191919-1919-4919-8919-191919191919';
 target2 uuid:='20202020-2020-4020-8020-202020202020';
 local_admin uuid:='44444444-4444-4444-8444-444444444444';
 root uuid:='66666666-6666-4666-8666-666666666666';
 link uuid; link2 uuid; result jsonb; snapshot jsonb;
begin
 select id into org from public.organizations where name='Other invite fixture';
 begin perform public.change_organization_operational_access(org,target,target2,'org-unit-e',1,1,4,null,array['meta.view']); raise exception 'employee grant accepted'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_operational_access(org,admin,target,'foreign',1,1,1,null,array['meta.view']); raise exception 'foreign grant accepted'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_operational_access(org,admin,target,'org-unit-d',1,1,1,null,array['meta.view']); raise exception 'unfenced grant accepted'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_operational_access(org,admin,target,'org-unit-e',1,1,3,null,array['meta.view']); raise exception 'stale contract accepted'; exception when serialization_failure then null; end;
 begin perform public.change_organization_operational_access(org,admin,target,'org-unit-e',1,1,4,null,array['google.view']); raise exception 'uncontracted grant accepted'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_operational_access(org,admin,target,'org-unit-e',1,1,4,null,array['team.edit']); raise exception 'admin grant accepted'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_operational_access(org,admin,target,'org-unit-e',1,1,4,null,array['social_report.generate']); raise exception 'paid grant accepted'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_operational_access(org,admin,target,'org-unit-e',1,1,4,null,array['calendar.view']); raise exception 'implicit approval grant accepted'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_operational_access(org,admin,'18181818-1818-4818-8818-181818181818','org-unit-e',1,1,4,null,array['meta.view']); raise exception 'pending account granted'; exception when insufficient_privilege then null; end;
 result:=public.change_organization_operational_access(org,admin,target,'org-unit-e',1,1,4,null,array['meta.view','social_media.view','social_media.edit'],null,array['Social Media'],array[]::text[]);
 link:=(result->>'membership_id')::uuid;
 assert result->>'status'='active';
 assert (select status='active' and role='viewer' and organization_origin=org and not view_all and not access_total and permission_preset='personalizado'
  from public.client_memberships where id=link);
 assert (select count(*)=3 from public.client_member_permissions where client_id='org-unit-e' and user_id=target and granted);
 assert (select membership_id=link from public.organization_operational_links where client_id='org-unit-e' and user_id=target);
 assert (select department='Social Media' from public.tenant_member_departments where client_id='org-unit-e' and user_id=target);
 begin perform public.save_scoped_member_departments('org-unit-e',target,array['Mídia'],local_admin);
 raise exception 'legacy department overwrite allowed'; exception when insufficient_privilege then null; end;
 perform set_config('fixture.user_id',target::text,true);
 assert not public.is_client_member('org-unit-e'::text);
 assert public.is_client_member('foreign'::text);
 perform set_config('fixture.user_id',local_admin::text,true);
 assert public.is_client_member('org-unit-e'::text);
 begin update public.client_memberships set organization_origin=org where client_id='foreign' and user_id=target;
  raise exception 'forged provenance allowed'; exception when insufficient_privilege then null; end;
 begin update public.client_memberships set organization_origin=null where id=link;
  raise exception 'removed provenance allowed'; exception when insufficient_privilege then null; end;
 assert (select x->>'access_origin'='organization' and x->>'state'='organization_managed'
  from jsonb_array_elements(public.read_organization_operational_state(org,admin,target)->'clients') x where x->>'client_id'='org-unit-e');
 begin perform public.change_organization_operational_access(org,admin,target,'org-unit-e',1,1,4,null,array['meta.view']); raise exception 'duplicate grant accepted'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_operational_access(org,admin,local_admin,'org-unit-e',1,1,4,null,array['meta.view']); raise exception 'direct membership adopted'; exception when insufficient_privilege then null; end;
 begin update public.client_memberships set role='client_admin' where id=link; raise exception 'legacy role elevation allowed'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_operational_access(org,admin,'21212121-2121-4121-8121-212121212121','org-unit-e',1,1,4,null,array['meta.view']); raise exception 'latent override adopted'; exception when insufficient_privilege then null; end;
 -- Even a previously approved independent writer may not alter this grant.
 snapshot:=public.read_independent_delegation_state('org-unit-e',local_admin,target);
 begin perform public.save_independent_delegation('org-unit-e',local_admin,target,snapshot,array['meta.view']); raise exception 'independent writer overwrote owned grant'; exception when insufficient_privilege then null; end;
 begin update public.tenant_commercial_modules set membership_guard_enabled=false where client_id='org-unit-e'; raise exception 'fence disabled with active grant'; exception when insufficient_privilege then null; end;
 begin perform public.change_organization_operational_access(org,admin,target,'org-unit-e',null,null,null,gen_random_uuid(),null); raise exception 'wrong membership revoked'; exception when insufficient_privilege then null; end;
 -- Editing retains the same canonical ID and rejects stale selections.
 result:=public.change_organization_operational_access(org,admin,target,'org-unit-e',1,1,4,link,array['meta.view'],array['meta.view','social_media.view','social_media.edit'],array['Mídia'],array['Social Media']);
 assert (result->>'membership_id')::uuid=link;
 assert (select department='Mídia' from public.tenant_member_departments where client_id='org-unit-e' and user_id=target);
 begin perform public.change_organization_operational_access(org,admin,target,'org-unit-e',1,1,4,link,array['meta.view'],array['meta.view'],array['CRM'],array['Social Media']);
 raise exception 'stale departments accepted'; exception when serialization_failure then null; end;
 assert (select count(*)=1 from public.client_member_permissions where client_id='org-unit-e' and user_id=target and granted);
 assert (select x->'organization_codes'='["meta.view"]'::jsonb from jsonb_array_elements(public.read_organization_operational_state(org,admin,target)->'clients') x where x->>'client_id'='org-unit-e');
 begin perform public.change_organization_operational_access(org,admin,target,'org-unit-e',1,1,4,link,array['meta.view'],array['meta.view','social_media.view']); raise exception 'stale rights edit accepted'; exception when serialization_failure then null; end;
 assert (select count(*)=1 from public.organization_audit_events where organization_id=org and event_type='operational_changed');
 -- Member deactivation revokes exactly the organization-owned canonical row.
 perform public.change_organization_member(org,admin,target,1,'organization_member','inactive');
 assert not exists(select 1 from public.client_memberships where id=link);
 assert not exists(select 1 from public.client_member_permissions where client_id='org-unit-e' and user_id=target);
 assert not exists(select 1 from public.tenant_member_departments where client_id='org-unit-e' and user_id=target);
 assert not exists(select 1 from public.organization_operational_links where client_id='org-unit-e' and user_id=target);
 assert exists(select 1 from public.client_memberships where client_id='foreign' and user_id=target and status='active');
 result:=public.change_organization_operational_access(org,admin,target2,'org-unit-e',1,1,4,null,array['meta.view']);
 link2:=(result->>'membership_id')::uuid;
 -- Explicit revocation, then grant again with a new immutable UUID.
 perform public.change_organization_operational_access(org,admin,target2,'org-unit-e',null,null,null,link2,null);
 assert not exists(select 1 from public.client_memberships where id=link2);
 result:=public.change_organization_operational_access(org,admin,target2,'org-unit-e',1,1,4,null,array['meta.view']);
 assert (result->>'membership_id')::uuid<>link2;
 -- Detaching the client revokes only organization-origin grants.
 perform public.change_organization_client(org,root,'org-unit-e',1,'inactive');
 assert not exists(select 1 from public.organization_operational_links where client_id='org-unit-e');
 assert not exists(select 1 from public.client_memberships where client_id='org-unit-e' and user_id=target2);
 assert exists(select 1 from public.client_memberships where client_id='org-unit-e' and user_id=local_admin and access_total);
 assert (select count(*)=3 from public.organization_audit_events where organization_id=org and event_type='operational_granted');
 assert (select count(*)=3 from public.organization_audit_events where organization_id=org and event_type='operational_revoked');
 assert not exists(select 1 from mugo_admin_private.membership_writer_scope);
end $$;
reset role;
do $$ begin
 assert not exists(select 1 from mugo_organization_private.operational_writer_scope);
 assert not has_function_privilege('authenticated','public.change_organization_operational_access(uuid,uuid,uuid,text,bigint,bigint,bigint,uuid,text[],text[],text[],text[])','EXECUTE');
 assert not has_table_privilege('service_role','public.organization_operational_links','INSERT');
end $$;
select 'organization canonical grant/revoke assertions passed' as result;

-- Late failure must roll back the canonical membership, overrides, markers and
-- provenance, and failed bulk revocation must keep both member and access.
update public.organization_clients set status='active',version=version+1
 where organization_id=(select id from public.organizations where name='Other invite fixture') and client_id='org-unit-e';
create function public.fixture_reject_owned_audit() returns trigger language plpgsql as $$
begin
 if new.event_type in ('operational_granted','operational_revoked') then
  raise exception 'fixture owned audit failure' using errcode='P0001';
 end if;
 return new;
end;
$$;
create trigger fixture_reject_owned_audit before insert on public.organization_audit_events
 for each row execute function public.fixture_reject_owned_audit();
set role service_role;
do $$
declare org uuid; admin uuid:='15151515-1515-4515-8515-151515151515'; target uuid:='20202020-2020-4020-8020-202020202020';
begin
 select id into org from public.organizations where name='Other invite fixture';
 begin
  perform public.change_organization_operational_access(org,admin,target,'org-unit-e',1,3,4,null,array['meta.view']);
  raise exception 'audit failure did not block grant' using errcode='XX000';
 exception when raise_exception then assert sqlerrm='fixture owned audit failure'; end;
 assert not exists(select 1 from public.organization_operational_links where user_id=target);
 assert not exists(select 1 from public.client_memberships where client_id='org-unit-e' and user_id=target);
 assert not exists(select 1 from public.client_member_permissions where client_id='org-unit-e' and user_id=target);
end $$;
reset role;
drop trigger fixture_reject_owned_audit on public.organization_audit_events;
set role service_role;
select public.change_organization_operational_access(
 (select id from public.organizations where name='Other invite fixture'),
 '15151515-1515-4515-8515-151515151515','20202020-2020-4020-8020-202020202020',
 'org-unit-e',1,3,4,null,array['meta.view']);
reset role;
-- Exercise the actual RLS execution context (not just a service-role helper call).
create table public.fixture_tenant_resource(client_id text not null, value text);
insert into public.fixture_tenant_resource values ('org-unit-e','managed resource'),('foreign','direct resource');
alter table public.fixture_tenant_resource enable row level security;
revoke all on public.fixture_tenant_resource from public, anon, authenticated, service_role;
grant select on public.fixture_tenant_resource to authenticated;
create policy fixture_member_select on public.fixture_tenant_resource for select to authenticated
 using(public.is_client_member(client_id));
set role authenticated;
select set_config('fixture.user_id','20202020-2020-4020-8020-202020202020',false);
do $$ begin
 assert (select count(*)=0 from public.fixture_tenant_resource);
end $$;
select set_config('fixture.user_id','19191919-1919-4919-8919-191919191919',false);
do $$ begin
 assert (select array_agg(value) from public.fixture_tenant_resource)=array['direct resource'];
end $$;
select set_config('fixture.user_id','44444444-4444-4444-8444-444444444444',false);
do $$ begin
 assert (select array_agg(value) from public.fixture_tenant_resource)=array['managed resource'];
end $$;
reset role;
drop table public.fixture_tenant_resource;
create trigger fixture_reject_owned_audit before insert on public.organization_audit_events
 for each row execute function public.fixture_reject_owned_audit();
set role service_role;
do $$
declare org uuid; admin uuid:='15151515-1515-4515-8515-151515151515'; target uuid:='20202020-2020-4020-8020-202020202020';
begin
 select id into org from public.organizations where name='Other invite fixture';
 begin
  perform public.change_organization_member(org,admin,target,1,'organization_member','inactive');
  raise exception 'audit failure did not block deactivation' using errcode='XX000';
 exception when raise_exception then assert sqlerrm='fixture owned audit failure'; end;
 assert (select status='active' and version=1 from public.organization_memberships where organization_id=org and user_id=target);
 assert exists(select 1 from public.organization_operational_links where organization_id=org and user_id=target);
 assert exists(select 1 from public.client_memberships where client_id='org-unit-e' and user_id=target and status='active');
 assert exists(select 1 from public.client_member_permissions where client_id='org-unit-e' and user_id=target and permission_code='meta.view');
end $$;
reset role;
drop trigger fixture_reject_owned_audit on public.organization_audit_events;
drop function public.fixture_reject_owned_audit();
-- Direct lifecycle writes cannot commit with orphaned managed access.
do $$
begin
 begin
  update public.organizations set status='inactive' where name='Other invite fixture';
  set constraints all immediate;
  raise exception 'orphan grant survived org deactivation';
 exception when insufficient_privilege then null; end;
 assert (select status='active' from public.organizations where name='Other invite fixture');
end $$;
set role service_role;
select public.change_organization_member(
 (select id from public.organizations where name='Other invite fixture'),
 '15151515-1515-4515-8515-151515151515','20202020-2020-4020-8020-202020202020',1,'organization_member','inactive');
reset role;
do $$ begin
 assert not exists(select 1 from public.organization_operational_links);
 assert not exists(select 1 from mugo_organization_private.operational_writer_scope);
 assert exists(select 1 from public.organization_audit_events where event_type='operational_revoked' and before_state->'codes'='["meta.view"]'::jsonb);
end $$;
select 'organization operational rollback and lifecycle assertions passed' as result;

-- An Auth create may succeed even if its response never arrives. Until the
-- linking/first-access flow is complete, no legacy writer may grant authority.
set role service_role;
do $$
declare org uuid;
begin
 select id into org from public.organizations where name='Other invite fixture';
 perform public.provision_organization_member(org,'15151515-1515-4515-8515-151515151515',
   'cccccccc-3333-4333-8333-cccccccccccc','mgi-pending-abcdef123456',null);
 begin
  perform public.provision_organization_member(org,'15151515-1515-4515-8515-151515151515',
   'cccccccc-4444-4444-8444-cccccccccccc','mgi-demo-abcdef123456',null);
  raise exception 'existing reserved login reused';
 exception when serialization_failure or unique_violation then null; end;
end $$;
reset role;
insert into auth.users(id,email,email_confirmed_at) values
 ('23232323-2323-4323-8323-232323232323','mgi-pending-abcdef123456@acesso.mugo.ag',now());
set role service_role;
do $$
declare pending uuid:='23232323-2323-4323-8323-232323232323'; linked uuid:='18181818-1818-4818-8818-181818181818'; org uuid; u uuid;
begin
 select id into org from public.organizations where name='Other invite fixture';
 foreach u in array array[pending,linked] loop
  begin insert into public.client_memberships(user_id,client_id,role,status) values(u,'foreign','agency_admin','active');
   raise exception 'pending legacy membership accepted'; exception when insufficient_privilege then null; end;
  begin insert into public.client_member_permissions(user_id,client_id,permission_code,granted) values(u,'foreign','team.edit',true);
   raise exception 'pending legacy permission accepted'; exception when insufficient_privilege then null; end;
  begin insert into public.platform_admins(user_id,role) values(u,'platform_admin');
   raise exception 'pending platform role accepted'; exception when insufficient_privilege then null; end;
  begin perform public.create_organization('66666666-6666-4666-8666-666666666666','Pending authority',u);
   raise exception 'pending initial administrator accepted'; exception when insufficient_privilege then null; end;
  begin perform public.change_organization_member(org,'66666666-6666-4666-8666-666666666666',u,
   case when u=linked then 1 else 0 end,'organization_member','active');
   raise exception 'pending membership activated'; exception when insufficient_privilege then null; end;
 end loop;
 -- An unrelated direct identity remains unaffected.
 update public.client_memberships set status='active' where client_id='foreign' and user_id='19191919-1919-4919-8919-191919191919';
 assert found;
end $$;
reset role;
do $$
begin
 begin update auth.users set email='escape@example.test' where id='23232323-2323-4323-8323-232323232323';
  raise exception 'pending identity email changed'; exception when insufficient_privilege then null; end;
 update auth.users set email='normal-change@example.test' where id='19191919-1919-4919-8919-191919191919';
 assert found;
 assert not exists(select 1 from public.client_memberships where user_id in ('23232323-2323-4323-8323-232323232323','18181818-1818-4818-8818-181818181818'));
end $$;
select 'organization pending identity quarantine assertions passed' as result;

-- Discovery never creates a membership or lists a foreign organization.
set role service_role;
do $$
declare org uuid; other uuid; result jsonb;
begin
 select id into org from public.organizations where name='Other invite fixture';
 select id into other from public.organizations where name='Outra organização';
 result:=public.list_organization_management_contexts('15151515-1515-4515-8515-151515151515',array[org,other]);
 assert jsonb_array_length(result->'organizations')=1;
 assert result->'organizations'->0->>'organization_id'=org::text;
 assert result->'organizations'->0->>'role'='organization_admin';
 result:=public.list_organization_management_contexts('15151515-1515-4515-8515-151515151515',array[other]);
 assert result->'organizations'='[]'::jsonb;
 result:=public.list_organization_management_contexts('18181818-1818-4818-8818-181818181818',array[org,other]);
 assert result->'organizations'='[]'::jsonb;
 result:=public.list_organization_management_contexts('66666666-6666-4666-8666-666666666666',array[org]);
 assert jsonb_array_length(result->'organizations')=1;
 assert result->'organizations'->0->>'role'='platform_admin';
end $$;
reset role;
do $$ begin
 assert not has_function_privilege('authenticated','public.list_organization_management_contexts(uuid,uuid[])','EXECUTE');
end $$;
select 'organization management context discovery assertions passed' as result;

-- Roster exposes only the selected organization's member display names.
update auth.users set raw_user_meta_data='{"full_name":"Mariana Fixture","unrelated":"fixture-private"}' where id='15151515-1515-4515-8515-151515151515';
update auth.users set raw_user_meta_data='{"full_name":"Foreign Fixture"}' where id='55555555-5555-4555-8555-555555555555';
set role service_role;
do $$
declare result jsonb; org uuid;
begin
 select id into org from public.organizations where name='Other invite fixture';
 result:=public.read_organization_roster(org,'15151515-1515-4515-8515-151515151515');
 assert (select x->>'name'='Mariana Fixture' from jsonb_array_elements(result->'members') x where x->>'user_id'='15151515-1515-4515-8515-151515151515');
 assert result::text not like '%fixture-private%' and result::text not like '%Foreign Fixture%';
end $$;
reset role;
select 'organization display-name projection assertions passed' as result;

-- Direct creation with planned company access, server-verified first access,
-- platform test-account waiver, cancellation and in-app invitation delivery.
set role service_role;
do $$
declare
 org uuid; admin uuid:='15151515-1515-4515-8515-151515151515'; root uuid:='66666666-6666-4666-8666-666666666666';
 result jsonb;
begin
 select id into org from public.organizations where name='Other invite fixture';
 begin perform public.provision_organization_member(org,admin,'cccccccc-0000-4000-8000-000000000001','mgi-bad-000000000001',null,'[{"client_id":"org-unit-b","codes":["meta.view"]}]'); raise exception 'non-independent planned'; exception when insufficient_privilege then null; end;
 begin perform public.provision_organization_member(org,admin,'cccccccc-0000-4000-8000-000000000001','mgi-bad-000000000001',null,'[{"client_id":"foreign","codes":["meta.view"]}]'); raise exception 'foreign planned'; exception when insufficient_privilege then null; end;
 begin perform public.provision_organization_member(org,admin,'cccccccc-0000-4000-8000-000000000001','mgi-bad-000000000001',null,'[{"client_id":"org-unit-e","codes":["team.edit"]}]'); raise exception 'team.edit planned'; exception when insufficient_privilege then null; end;
 begin perform public.provision_organization_member(org,admin,'cccccccc-0000-4000-8000-000000000001','mgi-bad-000000000001',null,'[{"client_id":"org-unit-e","codes":["meta.view"],"role":"client_admin"}]'); raise exception 'extra planned key'; exception when invalid_parameter_value then null; end;
 begin perform public.provision_organization_member(org,admin,'cccccccc-0000-4000-8000-000000000001','mgi-bad-000000000001',null,'[{"client_id":"org-unit-e","codes":["meta.view"],"departments":["Diretoria"]}]'); raise exception 'unknown department'; exception when invalid_parameter_value then null; end;
 begin perform public.provision_organization_member(org,admin,'cccccccc-0000-4000-8000-000000000001','mgi-bad-000000000001',null,null,true); raise exception 'local waiver'; exception when insufficient_privilege then null; end;
 assert not exists(select 1 from public.organization_provisioning where request_id='cccccccc-0000-4000-8000-000000000001');
 result:=public.provision_organization_member(org,admin,'cccccccc-0000-4000-8000-000000000002','mgi-func-0000000000a2',null,
   '[{"client_id":"org-unit-e","codes":["meta.view"],"departments":["Mídia"]}]');
 assert (result->>'new_reservation')::boolean and result->>'first_access'='required';
 assert (select planned_access->0->>'client_id'='org-unit-e' from public.organization_provisioning where request_id='cccccccc-0000-4000-8000-000000000002');
 result:=public.provision_organization_member(org,root,'cccccccc-0000-4000-8000-000000000003','mgi-demo-0000000000a3',null,null,true);
 assert result->>'first_access'='waived_for_test';
 result:=public.provision_organization_member(org,admin,'cccccccc-0000-4000-8000-000000000004','mgi-skip-0000000000a4',null,'[{"client_id":"org-unit-e","codes":["meta.view"]}]');
 result:=public.provision_organization_member(org,admin,'cccccccc-0000-4000-8000-000000000005','mgi-cancel-0000000000a5',null,null);
end $$;
reset role;
insert into auth.users(id,email,email_confirmed_at) values
 ('a2a2a2a2-a2a2-4a2a-8a2a-a2a2a2a2a2a2','mgi-func-0000000000a2@acesso.mugo.ag',now()),
 ('a3a3a3a3-a3a3-4a3a-8a3a-a3a3a3a3a3a3','mgi-demo-0000000000a3@acesso.mugo.ag',now()),
 ('a4a4a4a4-a4a4-4a4a-8a4a-a4a4a4a4a4a4','mgi-skip-0000000000a4@acesso.mugo.ag',now()),
 ('a5a5a5a5-a5a5-4a5a-8a5a-a5a5a5a5a5a5','mgi-cancel-0000000000a5@acesso.mugo.ag',now());
set role service_role;
do $$
declare
 org uuid; other uuid; admin uuid:='15151515-1515-4515-8515-151515151515'; root uuid:='66666666-6666-4666-8666-666666666666';
 func uuid:='a2a2a2a2-a2a2-4a2a-8a2a-a2a2a2a2a2a2'; demo uuid:='a3a3a3a3-a3a3-4a3a-8a3a-a3a3a3a3a3a3';
 skip uuid:='a4a4a4a4-a4a4-4a4a-8a4a-a4a4a4a4a4a4'; cancel uuid:='a5a5a5a5-a5a5-4a5a-8a5a-a5a5a5a5a5a5';
 result jsonb;
begin
 select id into org from public.organizations where name='Other invite fixture';
 select id into other from public.organizations where name='Outra organização';
 perform public.provision_organization_member(org,admin,'cccccccc-0000-4000-8000-000000000002','mgi-func-0000000000a2',func);
 perform public.provision_organization_member(org,root,'cccccccc-0000-4000-8000-000000000003','mgi-demo-0000000000a3',demo);
 perform public.provision_organization_member(org,admin,'cccccccc-0000-4000-8000-000000000004','mgi-skip-0000000000a4',skip);
 perform public.provision_organization_member(org,admin,'cccccccc-0000-4000-8000-000000000005','mgi-cancel-0000000000a5',cancel);
 -- Pending: no rights, and the identity is quarantined from every writer.
 assert not exists(select 1 from public.client_memberships where user_id in (func,demo,skip,cancel));
 result:=public.read_organization_first_access(func,array[org]);
 assert (result->>'pending')::boolean and result->>'login'='mgi-func-0000000000a2' and result::text not like '%planned%';
 assert not (public.read_organization_first_access(func,array[other])->>'pending')::boolean;
 -- No login yet: the server cannot have verified a password change.
 begin perform public.complete_organization_first_access(func,array[org],array['org-unit-e'],'password_changed'); raise exception 'completed without sign-in'; exception when insufficient_privilege then null; end;
end $$;
reset role;
update auth.users set last_sign_in_at=now() where id in ('a2a2a2a2-a2a2-4a2a-8a2a-a2a2a2a2a2a2','a4a4a4a4-a4a4-4a4a-8a4a-a4a4a4a4a4a4','a5a5a5a5-a5a5-4a5a-8a5a-a5a5a5a5a5a5');
set role service_role;
do $$
declare
 org uuid; other uuid; admin uuid:='15151515-1515-4515-8515-151515151515';
 func uuid:='a2a2a2a2-a2a2-4a2a-8a2a-a2a2a2a2a2a2'; demo uuid:='a3a3a3a3-a3a3-4a3a-8a3a-a3a3a3a3a3a3';
 skip uuid:='a4a4a4a4-a4a4-4a4a-8a4a-a4a4a4a4a4a4'; cancel uuid:='a5a5a5a5-a5a5-4a5a-8a5a-a5a5a5a5a5a5';
 result jsonb; audits int;
begin
 select id into org from public.organizations where name='Other invite fixture';
 select id into other from public.organizations where name='Outra organização';
 begin perform public.complete_organization_first_access(func,array[other],array['org-unit-e'],'password_changed'); raise exception 'org outside pilot'; exception when insufficient_privilege then null; end;
 begin perform public.complete_organization_first_access(func,array[org],array['org-unit-e'],'waived_for_test'); raise exception 'waiver forged'; exception when insufficient_privilege then null; end;
 begin perform public.complete_organization_first_access(demo,array[org],array[]::text[],'password_changed'); raise exception 'waived mode mismatch'; exception when insufficient_privilege then null; end;
 begin perform public.complete_organization_first_access(admin,array[org],array[]::text[],'password_changed'); raise exception 'non-provisioned completed'; exception when insufficient_privilege then null; end;
 select count(*) into audits from public.organization_audit_events where organization_id=org;
 result:=public.complete_organization_first_access(func,array[org],array['org-unit-e'],'password_changed');
 assert result->'applied'='["org-unit-e"]'::jsonb and result->'skipped'='[]'::jsonb, result::text;
 assert (select status='active' and version=2 from public.organization_memberships where organization_id=org and user_id=func);
 assert (select organization_origin=org and role='viewer' and not access_total from public.client_memberships where user_id=func and client_id='org-unit-e');
 assert (select array_agg(permission_code)=array['meta.view'] from public.client_member_permissions where user_id=func);
 assert (select array_agg(department)=array['Mídia'] from public.tenant_member_departments where user_id=func and client_id='org-unit-e');
 assert not exists(select 1 from public.client_memberships where user_id=func and client_id<>'org-unit-e');
 assert exists(select 1 from public.organization_audit_events where organization_id=org and event_type='first_access_completed' and target_id=func::text and after_state->>'mode'='password_changed');
 assert (select count(*) from public.organization_audit_events where organization_id=org)=audits+3;
 assert (public.complete_organization_first_access(func,array[org],array['org-unit-e'],'password_changed')->>'already_completed')::boolean;
 assert not (public.read_organization_first_access(func,array[org])->>'pending')::boolean;
 -- Commercial allowlist not enabled: account active, grant skipped and reported.
 result:=public.complete_organization_first_access(skip,array[org],array[]::text[],'password_changed');
 assert result->'applied'='[]'::jsonb and result->'skipped'->0->>'reason'='not_enabled';
 assert not exists(select 1 from public.client_memberships where user_id=skip);
 -- Platform test account: explicit waiver, no sign-in required.
 result:=public.complete_organization_first_access(demo,array[org],array[]::text[],'waived_for_test');
 assert result->>'status'='completed';
 assert exists(select 1 from public.organization_audit_events where event_type='first_access_completed' and target_id=demo::text and after_state->>'mode'='waived_for_test');
 -- Cancelled: stays quarantined forever; cannot be completed or receive rights.
 begin perform public.cancel_organization_provisioning(org,'13131313-1313-4313-8313-131313131313','cccccccc-0000-4000-8000-000000000005'); raise exception 'employee cancelled'; exception when insufficient_privilege then null; end;
 begin perform public.cancel_organization_provisioning(other,admin,'cccccccc-0000-4000-8000-000000000005'); raise exception 'foreign cancel'; exception when insufficient_privilege then null; end;
 assert public.cancel_organization_provisioning(org,admin,'cccccccc-0000-4000-8000-000000000005')->>'status'='cancelled';
 begin perform public.cancel_organization_provisioning(org,admin,'cccccccc-0000-4000-8000-000000000002'); raise exception 'completed cancelled'; exception when insufficient_privilege then null; end;
 begin perform public.complete_organization_first_access(cancel,array[org],array[]::text[],'password_changed'); raise exception 'cancelled completed'; exception when insufficient_privilege then null; end;
end $$;
reset role;
do $$ begin
 begin
  insert into public.client_memberships(user_id,client_id,role,status) values('a5a5a5a5-a5a5-4a5a-8a5a-a5a5a5a5a5a5','legacy','viewer','active');
  raise exception 'cancelled identity granted by legacy writer';
 exception when insufficient_privilege then null; end;
 begin
  update auth.users set email='other@example.test' where id='a5a5a5a5-a5a5-4a5a-8a5a-a5a5a5a5a5a5';
  raise exception 'cancelled identity e-mail changed';
 exception when insufficient_privilege then null; end;
end $$;
-- In-app invitation delivery to the verified e-mail, without the secret.
insert into auth.users(id,email,email_confirmed_at) values
 ('b1b1b1b1-b1b1-4b1b-8b1b-b1b1b1b1b1b1','convidado@example.test',now()),
 ('b2b2b2b2-b2b2-4b2b-8b2b-b2b2b2b2b2b2','naoconfirmado@example.test',null);
set role service_role;
do $$
declare org uuid; other uuid; admin uuid:='15151515-1515-4515-8515-151515151515'; result jsonb;
begin
 select id into org from public.organizations where name='Other invite fixture';
 select id into other from public.organizations where name='Outra organização';
 perform public.create_organization_invitation(org,admin,'Convidado@Example.test',repeat('0',63)||'1');
 perform public.create_organization_invitation(org,admin,'naoconfirmado@example.test',repeat('0',63)||'2');
 result:=public.list_my_organization_invitations('b1b1b1b1-b1b1-4b1b-8b1b-b1b1b1b1b1b1',array[org]);
 assert jsonb_array_length(result->'invitations')=1 and result->'invitations'->0->>'organization_id'=org::text;
 assert result::text not like '%cccc%' and result::text not like '%token%' and result::text not like '%example.test%';
 assert public.list_my_organization_invitations('b1b1b1b1-b1b1-4b1b-8b1b-b1b1b1b1b1b1',array[other])->'invitations'='[]'::jsonb;
 assert public.list_my_organization_invitations('b2b2b2b2-b2b2-4b2b-8b2b-b2b2b2b2b2b2',array[org])->'invitations'='[]'::jsonb;
 assert public.list_my_organization_invitations(admin,array[org])->'invitations'='[]'::jsonb;
end $$;
reset role;
do $$ begin
 assert not has_function_privilege('authenticated','public.complete_organization_first_access(uuid,uuid[],text[],text)','EXECUTE');
 assert not has_function_privilege('anon','public.complete_organization_first_access(uuid,uuid[],text[],text)','EXECUTE');
 assert not has_function_privilege('authenticated','public.read_organization_first_access(uuid,uuid[])','EXECUTE');
 assert not has_function_privilege('authenticated','public.cancel_organization_provisioning(uuid,uuid,uuid)','EXECUTE');
 assert not has_function_privilege('authenticated','public.list_my_organization_invitations(uuid,uuid[])','EXECUTE');
 assert not has_function_privilege('service_role','mugo_organization_private.normalize_planned_access(uuid,jsonb)','EXECUTE');
 assert not has_table_privilege('service_role','public.organization_provisioning','UPDATE');
end $$;
select 'organization direct creation and first access assertions passed' as result;
