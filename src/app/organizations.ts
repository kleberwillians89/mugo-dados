import { readOrganizationSession, type OrganizationContext } from "./api";

export const organizationPilotEnabled = () => import.meta.env.VITE_ORGANIZATION_PILOT === "true";
export type OrganizationOverview = { organization_id: string; organization_name: string; clients: {client_id:string;name:string;status:string}[] };
export type OrganizationMember = {user_id:string;role:string;status:string;version:number};
export type OrganizationRoster = {organization_id:string;name:string;members:OrganizationMember[];provisioning:{request_id:string;login:string;status:string;user_id:string|null}[]};
export type OperationalCompany = {client_id:string;name:string;state:string;access_origin:string;membership_status:string|null;organization_codes:string[]|null};
export type OrganizationOperationalState = {organization_id:string;user_id:string;member_status:string;first_access_pending:boolean;clients:OperationalCompany[]};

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
