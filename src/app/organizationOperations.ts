import {readOrganizationSession,patchOrganizationSession} from "./api";
import type {DemandDepartment} from "./organizationDemand";

export type OperationWorker={user_id:string;department:DemandDepartment;weekly_minutes:number|null;allocations:{client_id:string;basis_points:number}[]};
export type OperationCompany={client_id:string;kind:"external"|"internal";planned_work_count:number|null};
export type OperationSnapshot={model:"agency"|"network"|null;reviewed:boolean;workers:OperationWorker[];companies:OperationCompany[]};
export type OperationConfig={organization_id:string;month:string;version:number;scope_token:string;scope_changed:boolean;workers:{user_id:string;name:string}[];companies:{client_id:string;name:string}[];snapshot:OperationSnapshot};
const path=(org:string,month:string)=>"/"+encodeURIComponent(org)+"/operation-config?month="+encodeURIComponent(month);
export async function readOperationConfig(userId:string,org:string,month:string,signal?:AbortSignal){
 const r=await readOrganizationSession<OperationConfig>(userId,path(org,month),signal);
 if(r.organization_id!==org||r.month!==month||!Number.isSafeInteger(r.version)||r.version<0||! /^[a-f0-9]{32}$/.test(r.scope_token)||!Array.isArray(r.workers)||!Array.isArray(r.companies)||!Array.isArray(r.snapshot?.workers)||!Array.isArray(r.snapshot?.companies))throw new Error("Cadastro divergente.");
 return r;
}
export async function saveOperationConfig(userId:string,org:string,month:string,base:OperationConfig,snapshot:OperationSnapshot){
 const r=await patchOrganizationSession<{organization_id:string;month:string;version:number}>(userId,path(org,month),{expected_version:base.version,scope_token:base.scope_token,snapshot});
 if(r.organization_id!==org||r.month!==month||r.version!==base.version+1)throw new Error("Gravação não confirmada.");
 return r;
}
