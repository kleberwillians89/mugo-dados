-- Explicit management membership for internal agency portfolios.
-- Existing organization semantics are unchanged by default. No real grants or seed.
begin;
alter table public.organizations add column explicit_management boolean not null default false;

create function public.organization_management_allowed(p_org uuid,p_actor uuid)
returns boolean language sql stable security invoker set search_path='' as $$
 select exists(select 1 from public.organizations o where o.id=p_org and o.status='active' and (
   (o.explicit_management and exists(select 1 from public.organization_memberships m
      where m.organization_id=o.id and m.user_id=p_actor and m.status='active'
        and m.role in ('organization_admin','organization_manager')))
   or (not o.explicit_management and (
     exists(select 1 from public.platform_admins a where a.user_id=p_actor and a.role='platform_admin')
     or (exists(select 1 from public.organization_memberships m where m.organization_id=o.id and m.user_id=p_actor
         and m.status='active' and m.role in ('organization_admin','organization_manager'))
       and not exists(select 1 from public.client_memberships a where a.user_id=p_actor
         and a.role in ('agency_admin','platform_admin','account_manager')))))))
$$;
revoke all on function public.organization_management_allowed(uuid,uuid) from public,anon,authenticated,service_role;
grant execute on function public.organization_management_allowed(uuid,uuid) to service_role;

create or replace function public.read_organization_overview_scope(p_organization_id uuid,p_actor_id uuid)
returns jsonb language plpgsql stable security invoker set search_path='' as $$
declare result jsonb;
begin
  -- A single SQL snapshot checks authority and projects the minimum data.
  select jsonb_build_object('organization_id',o.id,'organization_name',o.name,'explicit_management',o.explicit_management,
    'clients',coalesce((
      select jsonb_agg(jsonb_build_object('client_id',c.id,'name',c.name,'status',case when o.explicit_management and c.status='invitation_pending' then 'active' else c.status end) order by c.name,c.id)
      from public.organization_clients oc join public.clients c on c.id=oc.client_id
      where oc.organization_id=o.id and oc.status='active'
    ),'[]'::jsonb))
  into result
  from public.organizations o
  where o.id=p_organization_id and o.status='active' and public.organization_management_allowed(o.id,p_actor_id);
  if result is null then
    raise exception 'organization_overview_denied' using errcode='42501';
  end if;
  return result;
end;
$$;
create or replace function public.list_organization_management_contexts(p_actor_id uuid,p_allowed_ids uuid[])
returns jsonb language sql stable security invoker set search_path='' as $$
 select jsonb_build_object('organizations',coalesce(jsonb_agg(
   jsonb_build_object('organization_id',o.id,'name',o.name,'role',
    case when o.explicit_management then m.role when g.is_global then 'platform_admin' else m.role end)
   order by o.name,o.id),'[]'::jsonb))
 from public.organizations o
 cross join lateral (select exists(select 1 from public.platform_admins a where a.user_id=p_actor_id and a.role='platform_admin') as is_global) g
 left join public.organization_memberships m on m.organization_id=o.id and m.user_id=p_actor_id
 where o.status='active' and o.id=any(p_allowed_ids)
  and public.organization_management_allowed(o.id,p_actor_id)
$$;
create or replace function mugo_finance_private.has_authority(p_org uuid,p_actor uuid,p_write boolean)
returns boolean language sql stable security definer set search_path='' as $$
 select exists(
  select 1 from mugo_finance_private.authorities f
  join public.organizations o on o.id=f.organization_id
  where f.organization_id=p_org and f.user_id=p_actor and f.status='active'
  and o.status='active' and p_write is not null and (not p_write or f.access_level='write')
  and public.organization_management_allowed(p_org,p_actor)
 )
$$;
create or replace function mugo_finance_private.current_scope(p_org uuid)
returns jsonb language sql stable security invoker set search_path='' as $$
 select jsonb_build_object(
 'companies',coalesce((select jsonb_agg(jsonb_build_object('client_id',c.id,'name',c.name) order by c.id)
   from public.organization_clients oc join public.clients c on c.id=oc.client_id
   where oc.organization_id=p_org and oc.status='active' and (c.status='active' or (c.status='invitation_pending' and exists(select 1 from public.organizations o where o.id=p_org and o.explicit_management)))),'[]'::jsonb),
 'workers',coalesce((select jsonb_agg(jsonb_build_object('user_id',u.id,'name',left(coalesce(nullif(u.raw_user_meta_data->>'full_name',''),nullif(u.raw_user_meta_data->>'name',''),u.id::text),120)) order by u.id)
   from auth.users u join (
     select m.user_id from public.organization_memberships m where m.organization_id=p_org and m.status='active'
     union select w.user_id from mugo_finance_private.additional_workforce w where w.organization_id=p_org and w.active
   ) eligible on eligible.user_id=u.id),'[]'::jsonb))
$$;

create function public.organization_pilot_gate(p_org uuid,p_actor uuid)
returns jsonb language sql stable security invoker set search_path='' as $$
 select coalesce((select jsonb_build_object('explicit',o.explicit_management,
    'allowed',case when o.explicit_management then public.organization_management_allowed(o.id,p_actor) else true end,
    'role',case when o.explicit_management then m.role else null end)
  from public.organizations o left join public.organization_memberships m on m.organization_id=o.id and m.user_id=p_actor
  where o.id=p_org and o.status='active'),jsonb_build_object('explicit',false,'allowed',false,'role',null))
$$;
revoke all on function public.organization_pilot_gate(uuid,uuid) from public,anon,authenticated,service_role;
grant execute on function public.organization_pilot_gate(uuid,uuid) to service_role;
create or replace function mugo_organization_private.read_roster(p_org uuid,p_actor_id uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare payload jsonb;
begin
 select jsonb_build_object('organization_id',o.id,'name',o.name,
   'invitations',coalesce((select jsonb_agg(jsonb_build_object('invitation_id',i.id,'email',i.email,
     'status',i.status,'expires_at',i.expires_at) order by i.created_at desc)
     from public.organization_invitations i where i.organization_id=o.id and i.status='pending'),'[]'::jsonb),
   'provisioning',coalesce((select jsonb_agg(jsonb_build_object('request_id',p.request_id,'login',p.login,
     'status',p.status,'user_id',p.target_user_id,'first_access',p.first_access) order by p.created_at desc)
     from public.organization_provisioning p where p.organization_id=o.id),'[]'::jsonb),
   'members',coalesce((select jsonb_agg(jsonb_build_object(
     'user_id',m.user_id,'role',m.role,'status',m.status,'version',m.version,
       'name',case when jsonb_typeof(u.raw_user_meta_data->'full_name')='string' then nullif(left(btrim(u.raw_user_meta_data->>'full_name'),120),'')
                   when jsonb_typeof(u.raw_user_meta_data->'name')='string' then nullif(left(btrim(u.raw_user_meta_data->>'name'),120),'') else case when o.explicit_management then left(split_part(u.email,'@',1),120) else null end end) order by m.user_id)
     from public.organization_memberships m join auth.users u on u.id=m.user_id where m.organization_id=o.id),'[]'::jsonb),
   'clients',coalesce((select jsonb_agg(jsonb_build_object(
     'client_id',c.id,'name',c.name,'status',oc.status,'version',oc.version) order by c.name,c.id)
     from public.organization_clients oc join public.clients c on c.id=oc.client_id
     where oc.organization_id=o.id and (oc.status='active'
       or exists(select 1 from public.platform_admins a where a.user_id=p_actor_id and a.role='platform_admin'))),'[]'::jsonb))
 into payload from public.organizations o
 where o.id=p_org and o.status='active' and ((o.explicit_management and exists(select 1 from public.organization_memberships a where a.organization_id=o.id and a.user_id=p_actor_id and a.role='organization_admin' and a.status='active')) or (not o.explicit_management and (
   exists(select 1 from public.platform_admins a where a.user_id=p_actor_id and a.role='platform_admin')
   or (exists(select 1 from public.organization_memberships a where a.organization_id=o.id and a.user_id=p_actor_id and a.role='organization_admin' and a.status='active')
      and not exists(select 1 from public.client_memberships a where a.user_id=p_actor_id and a.role in ('agency_admin','platform_admin','account_manager'))))));
 if payload is null then raise exception 'organization_denied' using errcode='42501'; end if;
 return payload;
end;
$$;

-- A narrow Cadastro writer: existing verified identities, manager role only.
-- Neither operational membership nor financial authority is inherited.
create function mugo_organization_private.set_explicit_view(p_org uuid,p_actor uuid,p_email text,p_target uuid,p_version bigint,p_grant boolean)
returns jsonb language plpgsql security definer set search_path='' as $$
declare uid uuid; matches integer; old_row public.organization_memberships%rowtype; new_row public.organization_memberships%rowtype;
begin
 perform 1 from public.organizations where id=p_org and status='active' and explicit_management for update;
 if not found or not exists(select 1 from public.organization_memberships where organization_id=p_org and user_id=p_actor and status='active' and role='organization_admin') then
  raise exception 'organization_denied' using errcode='42501';
 end if;
 if p_grant is true then
  if p_target is not null or p_version is not null or p_email is null or char_length(btrim(p_email)) not between 3 and 254 then raise exception 'invalid' using errcode='22023'; end if;
  select count(*),min(id::text)::uuid into matches,uid from auth.users where lower(email)=lower(btrim(p_email)) and email_confirmed_at is not null and (banned_until is null or banned_until<=now());
  if matches<>1 or uid=p_actor or mugo_organization_private.is_pending_identity(uid) then raise exception 'organization_denied' using errcode='42501'; end if;
 elsif p_grant is false then
  if p_target is null or p_target=p_actor or p_email is not null or p_version is null or p_version<1 then raise exception 'invalid' using errcode='22023'; end if;
  uid:=p_target;
 else raise exception 'invalid' using errcode='22023';
 end if;
 select * into old_row from public.organization_memberships where organization_id=p_org and user_id=uid;
 if old_row.role='organization_admin' then raise exception 'organization_denied' using errcode='42501'; end if;
 if p_grant then
  if old_row.status='active' and old_row.role='organization_manager' then
   return jsonb_build_object('user_id',uid,'role',old_row.role,'status',old_row.status,'version',old_row.version);
  end if;
  insert into public.organization_memberships(organization_id,user_id,role,status)
   values(p_org,uid,'organization_manager','active')
   on conflict(organization_id,user_id) do update set role='organization_manager',status='active',version=organization_memberships.version+1 returning * into new_row;
 else
  if old_row.user_id is null or old_row.status<>'active' or old_row.role<>'organization_manager' or old_row.version<>p_version then raise exception 'organization_conflict' using errcode='40001'; end if;
  update public.organization_memberships set status='inactive',version=version+1 where organization_id=p_org and user_id=uid returning * into new_row;
 end if;
 -- No latent financial grant may revive on re-enrollment.
 update mugo_finance_private.authorities set status='inactive' where organization_id=p_org and user_id=uid and status='active';
 insert into public.organization_audit_events(organization_id,actor_user_id,event_type,target_id,before_state,after_state)
 values(p_org,p_actor,'member_changed',uid::text,case when old_row.user_id is null then null else jsonb_build_object('role',old_row.role,'status',old_row.status,'version',old_row.version) end,
 jsonb_build_object('role',new_row.role,'status',new_row.status,'version',new_row.version,'management_only',true,'finance_authority_inactive',true));
 return jsonb_build_object('user_id',uid,'role',new_row.role,'status',new_row.status,'version',new_row.version);
end $$;
revoke all on function mugo_organization_private.set_explicit_view(uuid,uuid,text,uuid,bigint,boolean) from public,anon,authenticated,service_role;
grant execute on function mugo_organization_private.set_explicit_view(uuid,uuid,text,uuid,bigint,boolean) to service_role;
create function public.set_organization_management_view(p_org uuid,p_actor uuid,p_email text,p_target uuid,p_version bigint,p_grant boolean)
returns jsonb language sql security invoker set search_path='' as $$
 select mugo_organization_private.set_explicit_view(p_org,p_actor,p_email,p_target,p_version,p_grant)
$$;
revoke all on function public.set_organization_management_view(uuid,uuid,text,uuid,bigint,boolean) from public,anon,authenticated,service_role;
grant execute on function public.set_organization_management_view(uuid,uuid,text,uuid,bigint,boolean) to service_role;

notify pgrst,'reload schema';
commit;
