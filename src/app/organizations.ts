import {validKanbanDemand,type KanbanDemand} from "./organizationDemand";
import { deleteOrganizationSession, patchOrganizationSession, postOrganizationSession, readOrganizationSession, type OrganizationContext } from "./api";

export const organizationPilotEnabled = () => import.meta.env.VITE_ORGANIZATION_PILOT === "true";
export type OrganizationOverview = { organization_id: string; organization_name: string; explicit_management?: boolean; clients: {client_id:string;name:string;status:string}[] };
export type OrganizationMember = {user_id:string;role:string;status:string;version:number;name?:string|null};
export type OrganizationProvisioning = {request_id:string;login:string;status:string;user_id:string|null;first_access?:string};
export type OrganizationInvitation = {invitation_id:string;email:string;status:string;expires_at:string};
export type OrganizationRoster = {organization_id:string;name:string;members:OrganizationMember[];provisioning:OrganizationProvisioning[];invitations?:OrganizationInvitation[]};
export type OperationalCompany = {
  client_id:string;name:string;state:string;access_origin:string;membership_status:string|null;organization_codes:string[]|null;
  organization_link_id?:string|null;association_version?:number;contract_version?:number|null;
  organization_departments?:string[]|null;department_options?:string[];
  editable_permissions?:{code:string;module:string;label:string}[];can_revoke?:boolean;
};
export type OrganizationOperationalState = {organization_id:string;user_id:string;member_status:string;member_version:number;first_access_pending:boolean;clients:OperationalCompany[]};

const path = (org: string) => "/" + encodeURIComponent(org);
export async function listOrganizationContexts(userId: string, signal?: AbortSignal): Promise<OrganizationContext[]> {
  const response = await readOrganizationSession<{organizations:OrganizationContext[]}>(userId, "/mine", signal);
  if (!Array.isArray(response.organizations) || response.organizations.some(o => !o || typeof o.organization_id!=="string" || typeof o.name!=="string" || !["platform_admin","organization_admin","organization_manager"].includes(o.role))) throw new Error("Organizações indisponíveis.");
  return response.organizations;
}
export async function readOrganizationOverview(userId:string, org:string, signal?:AbortSignal) {
  const result=await readOrganizationSession<OrganizationOverview>(userId,path(org)+"/overview",signal);
  if(result.organization_id!==org || !Array.isArray(result.clients)) throw new Error("Organização divergente.");
  return result;
}
export type PortfolioMetrics={open:number;progress:number;approval:number;late:number;delivered:number;approved:number;changes:number};
export type OrganizationDashboard={organization_id:string;month:string;as_of:string;clients:{client_id:string;name:string;status:string;metrics:PortfolioMetrics|null}[];history:{month:string;approved:number;internal_changes:number;client_changes:number}[]};
export async function readOrganizationDashboard(userId:string,org:string,month:string,signal?:AbortSignal) {
  if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(month))throw new Error("Período inválido.");
  const result=await readOrganizationSession<OrganizationDashboard>(userId,path(org)+"/dashboard?month="+encodeURIComponent(month+"-01"),signal);
  const count=(v:unknown)=>typeof v==="number"&&Number.isSafeInteger(v)&&v>=0;
  if(result.organization_id!==org||result.month!==month||!/^\d{4}-\d{2}-\d{2}$/.test(result.as_of)||!Array.isArray(result.clients)||!Array.isArray(result.history)||result.history.length!==6
    ||result.clients.some(c=>!c||typeof c.client_id!=="string"||typeof c.name!=="string"||typeof c.status!=="string"||(c.status==="active"?(!c.metrics||!["open","progress","approval","late","delivered","approved","changes"].every(k=>count(c.metrics?.[k as keyof PortfolioMetrics]))):c.metrics!==null))
    ||result.history.some(h=>!h||!/^\d{4}-\d{2}$/.test(h.month)||![h.approved,h.internal_changes,h.client_changes].every(count)))throw new Error("Dashboard divergente.");
  return result;
}
export type ExecutiveMetrics={registered_deliveries:number;unclassified_completed_tasks:number;registered_client_requests:number;media_spend_cents:number|null;coverage:"partial"|"demo";observed_media?:{meta_cents:number|null;google_cents:number|null}};
export type OperationalSummary={reviewed:boolean;model:"agency"|"network"|null;companies:{client_id:string;planned_work_count:number|null;dedication_bps:number;weekly_capacity_by_department:Record<string,number|null>}[]};
export type ExecutiveSnapshot={organization_id:string;month:string;clients:{client_id:string;name:string;status:string;metrics:ExecutiveMetrics|null}[];operations?:OperationalSummary;kanban_demand?:KanbanDemand;scenario_advice_available?:boolean;demo_finance?:import("./organizationFinance").FinanceMonth["calculated"]};
export async function readOrganizationExecutive(userId:string,org:string,month:string,signal?:AbortSignal){
  if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(month))throw new Error("Período inválido.");
  const r=await readOrganizationSession<ExecutiveSnapshot>(userId,path(org)+"/executive?month="+encodeURIComponent(month+"-01"),signal);
  const count=(v:unknown)=>typeof v==="number"&&Number.isSafeInteger(v)&&v>=0;
  const demo=r.demo_finance!==undefined;
  const expectedIds=["demo-rede-shopping-1","demo-rede-shopping-2"];
  if(r.organization_id!==org||r.month!==month||!Array.isArray(r.clients)||r.clients.some(c=>!c||typeof c.client_id!=="string"||typeof c.name!=="string"||typeof c.status!=="string"||
    (c.status==="active"?(!c.metrics||c.metrics.coverage!==(demo?"demo":"partial")||![c.metrics.registered_deliveries,c.metrics.unclassified_completed_tasks,c.metrics.registered_client_requests].every(count)||(demo?!count(c.metrics.media_spend_cents):c.metrics.media_spend_cents!==null)):c.metrics!==null)))throw new Error("Dashboard divergente.");
  if(r.clients.some(c=>c.metrics?.observed_media&&(![c.metrics.observed_media.meta_cents,c.metrics.observed_media.google_cents].every(v=>v===null||count(v)))))throw new Error("Mídia divergente.");
  if(r.kanban_demand!==undefined&&!validKanbanDemand(r.kanban_demand,r.clients))throw new Error("Demanda operacional divergente.");
  if(r.operations&&(!Array.isArray(r.operations.companies)||typeof r.operations.reviewed!=="boolean"||![null,"agency","network"].includes(r.operations.model)||r.operations.companies.some(c=>!r.clients.some(x=>x.client_id===c.client_id&&x.status==="active")||!(c.planned_work_count===null||count(c.planned_work_count))||!count(c.dedication_bps)||!c.weekly_capacity_by_department||Object.values(c.weekly_capacity_by_department).some(v=>v!==null&&(typeof v!=="number"||!Number.isFinite(v)||v<0)))))throw new Error("Cadastro operacional divergente.");
  if(demo&&(org!=="9e5a0000-0000-4000-8000-000000000001"||r.clients.length!==2||expectedIds.some(id=>!r.clients.some(c=>c.client_id===id&&c.status==="active"))||
    !Array.isArray(r.demo_finance?.companies)||r.demo_finance.companies.length!==2||expectedIds.some(id=>!r.demo_finance!.companies.some(c=>c.client_id===id))))throw new Error("Cenário demonstrativo divergente.");
  return r;
}
export async function readOrganizationRoster(userId:string,org:string,signal?:AbortSignal) {
  const result=await readOrganizationSession<OrganizationRoster>(userId,path(org)+"/roster",signal);
  if(result.organization_id!==org || !Array.isArray(result.members) || !Array.isArray(result.provisioning)) throw new Error("Cadastro divergente.");
  return result;
}
export async function readOrganizationOperationalState(userId:string,org:string,target:string,signal?:AbortSignal) {
  const result=await readOrganizationSession<OrganizationOperationalState>(userId,path(org)+"/members/"+encodeURIComponent(target)+"/operational-state",signal);
  if(result.organization_id!==org || result.user_id!==target || !Array.isArray(result.clients)) throw new Error("Vínculo divergente.");
  return result;
}

export async function saveOrganizationAccess(actor:string, state:OrganizationOperationalState, company:OperationalCompany, codes:string[]|null, departments?:string[]) {
  if(actor===state.user_id || !state.clients.includes(company))throw new Error("Vínculo inválido.");
  const owned=company.access_origin==="organization" && Boolean(company.organization_link_id);
  if(codes===null && (!owned || !company.can_revoke))throw new Error("Revogação indisponível.");
  if(codes!==null && (!codes.length || !["unassigned","organization_managed"].includes(company.state)
    || state.first_access_pending || state.member_status!=="active"
    || !codes.every(c=>company.editable_permissions?.some(p=>p.code===c))))throw new Error("Permissões indisponíveis.");
  if(departments!==undefined&&(codes===null||!departments.every(d=>company.department_options?.includes(d))))throw new Error("Áreas indisponíveis.");
  const body=codes===null?{action:"revoke",expected_link:company.organization_link_id}:{
    action:owned?"edit":"grant",expected_member_version:state.member_version,
    expected_association_version:company.association_version,expected_contract_version:company.contract_version,
    expected_link:owned?company.organization_link_id:null,codes,
    expected_codes:owned?company.organization_codes:null,
    ...(departments===undefined?{}:{departments,expected_departments:company.organization_departments||[]}),
  };
  const result=await patchOrganizationSession<{client_id:string;user_id:string;membership_id:string;status:string}>(
    actor,path(state.organization_id)+"/members/"+encodeURIComponent(state.user_id)+"/companies/"+encodeURIComponent(company.client_id)+"/access",body);
  if(result.client_id!==company.client_id||result.user_id!==state.user_id||result.status!==(codes===null?"revoked":"active")||
    typeof result.membership_id!=="string"||(owned&&result.membership_id!==company.organization_link_id))throw new Error("Alteração não confirmada. Atualize o Cadastro.");
  return result;
}

export type ProvisioningCompany = {client_id:string;name:string;editable_permissions:{code:string;module:string;label:string}[];department_options:string[]};
export type ProvisioningOptions = {organization_id:string;clients:ProvisioningCompany[];waiver_available:boolean};
export type PlannedCompany = {client_id:string;codes:string[];departments:string[]};
export type CreatedMember = {request_id:string;login:string;user_id:string|null;status:string;first_access?:string;account_created:boolean;replayed:boolean;applied?:string[];skipped?:{client_id:string;reason:string}[]};

export async function readProvisioningOptions(userId:string,org:string,signal?:AbortSignal) {
  const result=await readOrganizationSession<ProvisioningOptions>(userId,path(org)+"/provisioning-options",signal);
  if(result.organization_id!==org||!Array.isArray(result.clients))throw new Error("Cadastro divergente.");
  return result;
}
/** The request id is the idempotency key: reuse it to retry an uncertain creation. */
export async function createOrganizationMember(userId:string,org:string,input:{request_id:string;name:string;login:string;password:string;password_confirmation:string;companies:PlannedCompany[];waive_first_access:boolean}) {
  const result=await postOrganizationSession<CreatedMember>(userId,path(org)+"/members",input);
  if(result.request_id!==input.request_id||typeof result.login!=="string")throw new Error("Criação não confirmada.");
  return result;
}
export async function cancelOrganizationProvisioning(userId:string,org:string,requestId:string) {
  return postOrganizationSession<{request_id:string;status:string}>(userId,path(org)+"/provisioning/"+encodeURIComponent(requestId)+"/cancel");
}
export async function createOrganizationInvitation(userId:string,org:string,email:string) {
  return postOrganizationSession<{invitation_id:string;expires_at:string;token:string}>(userId,path(org)+"/invitations",{email});
}
export async function revokeOrganizationInvitation(userId:string,org:string,invitationId:string) {
  return deleteOrganizationSession<{invitation_id:string;status:string}>(userId,path(org)+"/invitations/"+encodeURIComponent(invitationId));
}
export type FirstAccessState = {pending:boolean;organization_name?:string;login?:string;first_access?:string};
export type MyOrganizationInvitation = {invitation_id:string;organization_id:string;organization_name:string;expires_at:string};
export async function readFirstAccess(userId:string,signal?:AbortSignal) {
  return readOrganizationSession<FirstAccessState>(userId,"/first-access",signal);
}
export async function completeFirstAccess(userId:string,input:{current_password:string;new_password:string;new_password_confirmation:string}) {
  const result=await postOrganizationSession<{status:string;reauthenticate:boolean}>(userId,"/first-access",input);
  if(result.status!=="completed")throw new Error("Primeiro acesso não confirmado.");
  return result;
}
export async function listMyOrganizationInvitations(userId:string,signal?:AbortSignal) {
  const result=await readOrganizationSession<{invitations:MyOrganizationInvitation[]}>(userId,"/invitations/mine",signal);
  return Array.isArray(result.invitations)?result.invitations:[];
}
export async function acceptOrganizationInvitation(userId:string,invitation:MyOrganizationInvitation,token:string) {
  const result=await postOrganizationSession<{organization_id:string;user_id:string;status:string}>(userId,path(invitation.organization_id)+"/invitations/"+encodeURIComponent(invitation.invitation_id)+"/accept",{token:token.trim()});
  if(result.organization_id!==invitation.organization_id||result.user_id!==userId)throw new Error("Aceite não confirmado.");
  return result;
}

export async function grantManagementView(actor:string,org:string,email:string){
 return postOrganizationSession(actor,path(org)+"/management-access",{email:email.trim()});
}
export async function revokeManagementView(actor:string,org:string,user:string,version:number){
 return patchOrganizationSession(actor,path(org)+"/management-access",{user_id:user,expected_version:version});
}
