-- Additive, default-off. No grants to users or changes to existing grants.
begin;
alter table mugo_finance_private.authorities
 drop constraint authorities_access_level_check,
 add constraint authorities_access_level_check check(access_level in ('aggregate','read','write'));

-- Keep the existing scope, history and eligibility checks in the private
-- implementation. It is no longer callable by the service role directly.
alter function mugo_finance_private.read_month(uuid,uuid,date) rename to read_month_full;
revoke all on function mugo_finance_private.read_month_full(uuid,uuid,date) from public,anon,authenticated,service_role;

create function mugo_finance_private.read_month(p_org uuid,p_actor uuid,p_month date)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare r jsonb; level text; commercial jsonb;
begin
 if not mugo_finance_private.has_authority(p_org,p_actor,false) then
  raise exception 'finance_denied' using errcode='42501';
 end if;
 select access_level into level from mugo_finance_private.authorities
 where organization_id=p_org and user_id=p_actor and status='active';
 if level is null or level not in ('aggregate','read','write') then
  raise exception 'finance_denied' using errcode='42501';
 end if;
 r:=mugo_finance_private.read_month_full(p_org,p_actor,p_month);
 if level in ('read','write') then
  return r||jsonb_build_object('access_level',level);
 end if;
 -- Allowlist, not a blacklist. No worker names, IDs, remuneration, allocation,
 -- expense descriptions, scope hash or team-derived figures cross this boundary.
 -- Exact payroll totals/margins also permit inference across periods and units.
 select coalesce(jsonb_agg(jsonb_build_object(
  'client_id',c->'client_id','kind',coalesce(c->'kind','"external"'::jsonb),
  'fee_cents',c->'fee_cents','other_direct_cost_cents',c->'other_direct_cost_cents',
  'target_margin_bps',c->'target_margin_bps','contracted_work_count',c->'contracted_work_count',
  'planned_work_count',c->'planned_work_count','media_spend_cents',c->'media_spend_cents',
  'media_remuneration',c->'media_remuneration','media_rate_bps',c->'media_rate_bps','media_base_cents',c->'media_base_cents'
 ) order by c->>'client_id'),'[]'::jsonb) into commercial
 from jsonb_array_elements(r->'snapshot'->'companies') c;
 return jsonb_build_object('organization_id',p_org,'month',p_month,'version',r->'version',
  'access_level','aggregate','writable',false,'scope_token',repeat('0',32),'scope_changed',false,
  'companies',r->'companies','workers','[]'::jsonb,
  'snapshot',jsonb_build_object('month',p_month,'roster_reviewed',false,
    'management_model',r->'snapshot'->'management_model','workers','[]'::jsonb,'companies',commercial));
end $$;
revoke all on function mugo_finance_private.read_month(uuid,uuid,date) from public,anon,authenticated,service_role;
grant execute on function mugo_finance_private.read_month(uuid,uuid,date) to service_role;
create or replace function public.read_organization_finance(p_organization_id uuid,p_actor_id uuid,p_month date)
returns jsonb language sql stable security invoker set search_path='' as $$
 select mugo_finance_private.read_month(p_organization_id,p_actor_id,p_month)
$$;
revoke all on function public.read_organization_finance(uuid,uuid,date) from public,anon,authenticated,service_role;
grant execute on function public.read_organization_finance(uuid,uuid,date) to service_role;
notify pgrst,'reload schema';
commit;
