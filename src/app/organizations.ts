import { patchOrganizationSession, readOrganizationSession, type OrganizationContext } from "./api";

export const organizationPilotEnabled = () => import.meta.env.VITE_ORGANIZATION_PILOT === "true";
export type OrganizationOverview = { organization_id: string; organization_name: string; clients: {client_id:string;name:string;status:string}[] };
export type OrganizationMember = {user_id:string;role:string;status:string;version:number;name?:string|null};
export type OrganizationRoster = {organization_id:string;name:string;members:OrganizationMember[];provisioning:{request_id:string;login:string;status:string;user_id:string|null}[]};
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
