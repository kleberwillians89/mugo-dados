\set ON_ERROR_STOP on
\ir ../../../supabase/migrations/20270202004000_000234_organization_explicit_management.sql
begin;
insert into public.organizations(id,name,explicit_management) values ('f9000000-0000-4000-8000-000000000001','Explicit fixture',true);
insert into auth.users(id,email,email_confirmed_at) values
 ('f9000000-0000-4000-8000-000000000011','explicit-admin@example.test',now()),
 ('f9000000-0000-4000-8000-000000000012','explicit-manager@example.test',now()),
 ('f9000000-0000-4000-8000-000000000013','explicit-global@example.test',now());
insert into public.platform_admins values ('f9000000-0000-4000-8000-000000000011','platform_admin'),('f9000000-0000-4000-8000-000000000013','platform_admin');
insert into public.clients(id,name,status) values ('explicit-pending','Pending fixture','invitation_pending'),('explicit-inactive','Inactive fixture','inactive');
insert into public.organization_clients(organization_id,client_id) values ('f9000000-0000-4000-8000-000000000001','explicit-pending'),('f9000000-0000-4000-8000-000000000001','explicit-inactive');
insert into public.organization_memberships(organization_id,user_id,role) values
 ('f9000000-0000-4000-8000-000000000001','f9000000-0000-4000-8000-000000000011','organization_admin'),
 ('f9000000-0000-4000-8000-000000000001','f9000000-0000-4000-8000-000000000012','organization_manager');
insert into mugo_finance_private.authorities(organization_id,user_id,access_level,authorized_by) values
 ('f9000000-0000-4000-8000-000000000001','f9000000-0000-4000-8000-000000000013','write','f9000000-0000-4000-8000-000000000011');
do $$ begin
 assert not has_function_privilege('anon','public.organization_pilot_gate(uuid,uuid)','execute');
 assert not has_function_privilege('authenticated','public.organization_management_allowed(uuid,uuid)','execute');
 assert (select status='invitation_pending' from public.clients where id='explicit-pending');
 assert not exists(select 1 from public.client_memberships where client_id in ('explicit-pending','explicit-inactive'));
end $$;
set local role service_role;
do $$
declare org uuid:='f9000000-0000-4000-8000-000000000001'; admin uuid:='f9000000-0000-4000-8000-000000000011'; mgr uuid:='f9000000-0000-4000-8000-000000000012'; outsider uuid:='f9000000-0000-4000-8000-000000000013'; r jsonb;
begin
 assert public.organization_management_allowed(org,admin);
 assert public.organization_management_allowed(org,mgr);
 assert not public.organization_management_allowed(org,outsider);
 assert public.organization_pilot_gate(org,outsider)->>'allowed'='false';
 assert public.organization_pilot_gate(org,admin)->>'role'='organization_admin';
 assert jsonb_array_length(public.list_organization_management_contexts(outsider,array[org])->'organizations')=0;
 assert public.list_organization_management_contexts(admin,array[org])->'organizations'->0->>'role'='organization_admin';
 r:=public.read_organization_executive(org,mgr,'2026-12-01',false);
 assert (select x->'metrics' is not null and x->'metrics'<>'null'::jsonb from jsonb_array_elements(r->'clients') x where x->>'client_id'='explicit-pending');
 assert (select x->'metrics'='null'::jsonb from jsonb_array_elements(r->'clients') x where x->>'client_id'='explicit-inactive');
 assert jsonb_array_length(public.read_organization_roster(org,admin)->'members')=2;
 begin perform public.read_organization_roster(org,outsider); raise exception 'global roster bypass'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_executive(org,outsider,'2026-12-01'); raise exception 'global overview bypass'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_finance(org,outsider,'2026-12-01'); raise exception 'global finance bypass'; exception when insufficient_privilege then null; end;
 begin perform public.read_organization_finance(org,mgr,'2026-12-01'); raise exception 'missing finance grant'; exception when insufficient_privilege then null; end;
end $$;
reset role;
set local role service_role;
do $$
declare org uuid:='f9000000-0000-4000-8000-000000000001'; admin uuid:='f9000000-0000-4000-8000-000000000011'; mgr uuid:='f9000000-0000-4000-8000-000000000012'; outsider uuid:='f9000000-0000-4000-8000-000000000013'; r jsonb;
begin
 begin perform public.set_organization_management_view(org,mgr,'explicit-global@example.test',null,null,true); raise exception 'manager write'; exception when insufficient_privilege then null; end;
 begin perform public.set_organization_management_view(org,outsider,'explicit-global@example.test',null,null,true); raise exception 'global write'; exception when insufficient_privilege then null; end;
 r:=public.set_organization_management_view(org,admin,'explicit-global@example.test',null,null,true);
 assert r->>'role'='organization_manager' and r->>'status'='active' and r->>'version'='1';
 assert public.organization_management_allowed(org,outsider);
 begin perform public.read_organization_finance(org,outsider,'2026-12-01'); raise exception 'latent finance revived'; exception when insufficient_privilege then null; end;
 begin perform public.set_organization_management_view(org,admin,null,outsider,2,false); raise exception 'stale revocation'; exception when serialization_failure then null; end;
 r:=public.set_organization_management_view(org,admin,null,outsider,1,false);
 assert r->>'status'='inactive' and r->>'version'='2';
 assert not public.organization_management_allowed(org,outsider);
 begin perform public.set_organization_management_view(org,admin,null,admin,1,false); raise exception 'self revoke'; exception when invalid_parameter_value then null; end;
end $$;
reset role;
do $$ begin
 assert (select count(*) from public.organization_audit_events where organization_id='f9000000-0000-4000-8000-000000000001' and event_type='member_changed')=2;
 assert not exists(select 1 from public.client_memberships where user_id='f9000000-0000-4000-8000-000000000013');
 assert not exists(select 1 from mugo_finance_private.authorities where organization_id='f9000000-0000-4000-8000-000000000001' and status='active');
end $$;
update public.organization_memberships set status='inactive' where organization_id='f9000000-0000-4000-8000-000000000001' and user_id='f9000000-0000-4000-8000-000000000012';
set local role service_role;
do $$ begin
 assert not public.organization_management_allowed('f9000000-0000-4000-8000-000000000001','f9000000-0000-4000-8000-000000000012');
end $$;
rollback;
select 'explicit management assertions passed' as result;
