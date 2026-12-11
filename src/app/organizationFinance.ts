import { readOrganizationSession, patchOrganizationSession } from "./api";

export type Allocation={client_id:string;basis_points:number};
export type DirectCostItem={category:string;description:string;amount_cents:number};
export type DepartmentCost={name:string;fte_bps:number;allocated_cost_cents:number|null};
export type Worker={department?:string|null;user_id:string;kind:"employee"|"contractor"|"partner"|"other";remuneration_cents:number|null;total_cost_cents:number|null;allocations:Allocation[]};
export type ManagementModel="agency"|"network";
export type Company={client_id:string;kind:"external"|"internal";fee_cents:number|null;other_direct_cost_cents:number|null;other_direct_cost_items?:DirectCostItem[]|null;target_margin_bps:number|null;contracted_work_count?:number|null;planned_work_count?:number|null;media_spend_cents?:number|null;media_remuneration?:"none"|"included"|"percentage"|null;media_rate_bps?:number|null;media_base_cents?:number|null};
export type FinanceSnapshot={month:string;management_model?:ManagementModel|null;roster_reviewed:boolean;workers:Worker[];companies:Company[]};
export type FinanceRow={client_id:string;kind:string;team_size:number|null;fte_bps:number|null;team_cost_cents:number|null;unknown_cost_workers:number|null;fee_cents:number|null;direct_cost_cents:number|null;contribution_cents:number|null;margin_bps:number|null;other_direct_cost_cents?:number|null;other_direct_cost_items?:DirectCostItem[]|null;departments?:DepartmentCost[];contracted_work_count?:number|null;planned_work_count?:number|null;media_spend_cents?:number|null;media_revenue_cents?:number|null;own_revenue_cents?:number|null;media_rate_bps?:number|null;media_base_cents?:number|null;media_remuneration?:Company["media_remuneration"];team:{user_id:string;name?:string;department?:string;allocation_bps:number;allocated_cost_cents:number|null}[]};
export type FinanceMonth={organization_id:string;month:string;version:number;access_level:"aggregate"|"read"|"write";writable:boolean;scope_token:string;scope_changed:boolean;companies:{client_id:string;name:string;active?:boolean}[];workers:{user_id:string;name:string;active?:boolean}[];snapshot:FinanceSnapshot;calculated:{management_model?:ManagementModel|null;portfolio_direct_cost_cents?:number|null;portfolio_media_spend_cents?:number|null;external_media_revenue_cents?:number|null;companies:FinanceRow[];external_revenue_cents:number|null;external_direct_cost_cents:number|null;external_contribution_cents:number|null;external_margin_bps:number|null;internal_direct_cost_cents:number|null;unallocated_cost_cents:number|null;unique_allocated_workers:number|null}};
const suffix=(org:string,month:string)=>"/"+encodeURIComponent(org)+"/finance?month="+encodeURIComponent(month);
export async function readFinance(user:string,org:string,month:string,signal?:AbortSignal){
  const r=await readOrganizationSession<FinanceMonth>(user,suffix(org,month),signal);
  if(r.organization_id!==org||r.month!==month||r.snapshot?.month!==month||!Number.isSafeInteger(r.version)||r.version<0||!["aggregate","read","write"].includes(r.access_level)||typeof r.writable!=="boolean"||(r.writable&&r.access_level!=="write")||!(/^[a-f0-9]{32}$/).test(r.scope_token)||typeof r.scope_changed!=="boolean"||!Array.isArray(r.companies)||!Array.isArray(r.workers)||!Array.isArray(r.snapshot?.workers)||!Array.isArray(r.snapshot?.companies)||!Array.isArray(r.calculated?.companies))throw new Error("Dados financeiros divergentes.");
  return r;
}
export async function saveFinance(user:string,org:string,month:string,version:number,scopeToken:string,snapshot:FinanceSnapshot){
  const r=await patchOrganizationSession<{organization_id:string;month:string;version:number}>(user,suffix(org,month),{expected_version:version,scope_token:scopeToken,snapshot});
  if(r.organization_id!==org||r.month!==month||r.version!==version+1)throw new Error("Gravação não confirmada.");
  return r;
}
