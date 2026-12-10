import { http } from "./api";

/** Usuários da empresa ativa com permissões por módulo (modelo do CRM Ruah). A empresa vai no X-Client-Id. */

export type TeamPreset = "administrador" | "gestor" | "marketing" | "comercial" | "visualizacao" | "cliente_aprovacao" | "personalizado";
export type TeamCatalog = {
  modules: { code: string; label: string }[];
  permissions: { code: string; module: string; label: string; opt_in?: boolean }[];
  presets: { code: TeamPreset; label: string; view_all: boolean; access_total: boolean; codes: string[] }[];
};
export type TeamMember = {
  user_id: string; name: string | null; login: string; role: string; is_global_role: boolean;
  preset: TeamPreset; preset_label: string; view_all: boolean; access_total: boolean;
  status: "active" | "inactive"; permission_overrides: number; codes: string[];
  last_sign_in_at: string | null; created_at: string | null;
};
export type MyAccess = { client_id: string; team: boolean; access_total: boolean; preset?: TeamPreset | null; codes: string[]; commercial?: { enforced: true; module_keys: string[]; reviewed_routes?: string[] } };
export type PermissionInput = { preset: TeamPreset; view_all: boolean; access_total: boolean; codes: string[] };

const json = (method: string, body?: unknown) => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });

export const getTeamCatalog = () => http<TeamCatalog>("/api/team/catalog");
export const getMyAccess = () => http<MyAccess>("/api/team/me");
export const listTeamMembers = () => http<{ items: TeamMember[]; can_rename?: boolean }>("/api/team/members");
export const renameTeamMember = (clientId: string, userId: string, name: string) =>
  http<{ user_id: string; name: string }>(`/api/team/members/${encodeURIComponent(userId)}/display-name`, {
    ...json("PATCH", { name }),
    headers: { "X-Client-Id": clientId },
  });
/** Áreas de cada integrante (Design, Social Media…): a Nova tarefa sugere os responsáveis da área escolhida. */
export const getTeamDepartments = () => http<{ catalog: string[]; by_user: Record<string, string[]>; can_edit_internal?: boolean }>("/api/team/departments");
export const setMemberDepartments = (userId: string, departments: string[]) =>
  http<{ user_id: string; departments: string[] }>(`/api/team/members/${encodeURIComponent(userId)}/departments`, json("PUT", { departments }));
export const createTeamMember = (input: PermissionInput & { name: string; login: string; password: string }) =>
  http<{ user_id: string; login: string; account_created: boolean; password_applied?: boolean; email_confirmed?: boolean }>("/api/team/members", json("POST", input));
/** Contas que já existem (só a equipe Mugô busca). Vincular nunca cria conta nem troca senha. */
export type LinkableAccount = { user_id: string; name: string | null; login: string; team: boolean };
export const searchLinkableAccounts = (q: string) =>
  http<{ items: LinkableAccount[] }>(`/api/team/linkable?q=${encodeURIComponent(q)}`);
export const linkExistingMember = (input: { user_id: string } & Partial<PermissionInput>) =>
  http<{ user_id: string; team_member: boolean; role: string }>("/api/team/members/link", json("POST", input));
export const updateTeamMember = (userId: string, input: PermissionInput) =>
  http<{ codes: string[] }>(`/api/team/members/${encodeURIComponent(userId)}`, json("PUT", input));
export type IndependentDelegation = {client_id:string;user_id:string;revision:string;codes:string[];eligible_codes:string[];editable_codes:string[];full_admin:boolean;requires_admin_cleanup:boolean;admin_special?:boolean};
const delegationPath = (clientId:string,userId:string) => `/api/team/members/${encodeURIComponent(userId)}/delegation?client_id=${encodeURIComponent(clientId)}`;
export const readIndependentDelegation = (clientId:string,userId:string) => http<IndependentDelegation>(delegationPath(clientId,userId),{cache:"no-store"});
export const saveIndependentDelegation = (clientId:string,userId:string,revision:string,codes:string[]) => http<{codes:string[]}>(delegationPath(clientId,userId),json("PUT",{revision,codes}));
const adminPermissionsPath = (clientId:string,userId:string) => `/api/team/members/${encodeURIComponent(userId)}/admin-permissions?client_id=${encodeURIComponent(clientId)}`;
export const readIndependentAdminPermissions = (clientId:string,userId:string) => http<IndependentDelegation>(adminPermissionsPath(clientId,userId),{cache:"no-store"});
export const saveIndependentAdminPermissions = (clientId:string,userId:string,revision:string,codes:string[]) => http<{codes:string[]}>(adminPermissionsPath(clientId,userId),json("PUT",{revision,codes}));
export type IndependentSupportConfig = {client_id:string;independent:boolean;guarded:boolean;can_support:boolean};
export const getIndependentSupportConfig = (clientId:string) => http<IndependentSupportConfig>(`/api/team/independent-support?client_id=${encodeURIComponent(clientId)}`,{cache:"no-store"});
const supportAdminPath = (clientId:string,userId:string) => `/api/team/members/${encodeURIComponent(userId)}/support-admin?client_id=${encodeURIComponent(clientId)}`;
export const readIndependentSupportAdmin = (clientId:string,userId:string) => http<{client_id:string;user_id:string;revision:string;role:string;canonical_admin:boolean}>(supportAdminPath(clientId,userId),{cache:"no-store"});
export const changeIndependentSupportAdmin = (clientId:string,userId:string,revision:string,action:"promote"|"demote") => http(supportAdminPath(clientId,userId),json("POST",{revision,action}));
const responsiblePath=(clientId:string,userId:string)=>`/api/team/members/${encodeURIComponent(userId)}/support-responsible?client_id=${encodeURIComponent(clientId)}`;
export const searchIndependentSupportResponsibles=(clientId:string,q:string)=>http<{client_id:string;items:LinkableAccount[]}>(`/api/team/support-responsibles?client_id=${encodeURIComponent(clientId)}&q=${encodeURIComponent(q)}`,{cache:"no-store"});
export const readIndependentSupportResponsible=(clientId:string,userId:string)=>http<{client_id:string;user_id:string;revision:string;linked:boolean}>(responsiblePath(clientId,userId),{cache:"no-store"});
export const changeIndependentSupportResponsible=(clientId:string,userId:string,revision:string,action:"link"|"unlink")=>http<{client_id:string;user_id:string;action:string;account_preserved:boolean}>(responsiblePath(clientId,userId),json("POST",{revision,action}));
const supportPermissionsPath = (clientId:string,userId:string) => `/api/team/members/${encodeURIComponent(userId)}/support-permissions?client_id=${encodeURIComponent(clientId)}`;
export const readIndependentSupportPermissions = (clientId:string,userId:string) => http<IndependentDelegation>(supportPermissionsPath(clientId,userId),{cache:"no-store"});
export const saveIndependentSupportPermissions = (clientId:string,userId:string,revision:string,codes:string[]) => http<{codes:string[]}>(supportPermissionsPath(clientId,userId),json("PUT",{revision,codes}));
const supportLifecyclePath = (clientId:string,userId:string) => `/api/team/members/${encodeURIComponent(userId)}/support-lifecycle?client_id=${encodeURIComponent(clientId)}`;
export const readIndependentSupportLifecycle = (clientId:string,userId:string) => http<{client_id:string;user_id:string;revision:string;status:"active"|"inactive"}>(supportLifecyclePath(clientId,userId),{cache:"no-store"});
export const changeIndependentSupportLifecycle = (clientId:string,userId:string,revision:string,action:"deactivate"|"reactivate"|"remove") => http<{client_id:string;user_id:string;action:string;status:string|null;account_preserved:boolean;explicit_grants_reset:boolean}>(supportLifecyclePath(clientId,userId),json("POST",{revision,action}));
export const createIndependentMember = (clientId:string,input:{name:string;alias:string;password:string}) =>
  http<{user_id:string;login:string;account_created:boolean;password_applied:boolean;email_confirmed:boolean}>(`/api/team/members/independent?client_id=${encodeURIComponent(clientId)}`,json("POST",input));
export const createIndependentSupportMember = (clientId:string,input:{name:string;alias:string;password:string}) =>
  http<{user_id:string;login:string;account_created:boolean;password_applied:boolean;email_confirmed:boolean}>(`/api/team/members/support-independent?client_id=${encodeURIComponent(clientId)}`,json("POST",input));
export const recoverIndependentSupportMember = (clientId:string,login:string,action:"inspect"|"recover") =>
  http<{client_id:string;login:string;status:"pending"|"identified"|"completed"|"recovered"}>(`/api/team/members/support-recover?client_id=${encodeURIComponent(clientId)}`,json("POST",{login,action}));
export const changeIndependentLocalAdmin = (clientId:string,userId:string,action:"promote"|"demote") =>
  http(`/api/team/members/${encodeURIComponent(userId)}/local-admin?client_id=${encodeURIComponent(clientId)}`,json("POST",{action}));
export const changeIndependentMemberLifecycle = (clientId:string,userId:string,action:"deactivate"|"reactivate"|"remove",expectedStatus:"active"|"inactive") =>
  http(`/api/team/members/${encodeURIComponent(userId)}/lifecycle?client_id=${encodeURIComponent(clientId)}`,json("POST",{action,expected_status:expectedStatus}));
export const setTeamMemberStatus = (userId: string, status: "active" | "inactive") =>
  http(`/api/team/members/${encodeURIComponent(userId)}/status`, json("POST", { status }));
export const resetTeamMemberPassword = (userId: string, password: string) =>
  http(`/api/team/members/${encodeURIComponent(userId)}/password`, json("POST", { password }));
export const removeTeamMember = (userId: string) => http(`/api/team/members/${encodeURIComponent(userId)}`, { method: "DELETE" });

/** Senha legível, sem caracteres ambíguos (0/O, 1/l/I), 14 caracteres. */
export function generatePassword(): string {
  const alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789";
  const bytes = new Uint32Array(14);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (n) => alphabet[n % alphabet.length]).join("");
}

export { INTERNAL_LOGIN_DOMAIN, USERNAME_RE, normalizeLoginIdentifier, ROUTE_MODULE, OPT_IN_CODES } from "./teamRules";
