// @vitest-environment jsdom
import {act} from "react";
import {createRoot,type Root} from "react-dom/client";
import {afterEach,beforeEach,expect,it,vi} from "vitest";
import type {TeamCatalog,TeamMember} from "../app/team";
const api=vi.hoisted(()=>({getIndependentSupportConfig:vi.fn(),readIndependentSupportPermissions:vi.fn(),saveIndependentSupportPermissions:vi.fn(),readIndependentSupportAdmin:vi.fn(),changeIndependentSupportAdmin:vi.fn(),getTeamCatalog:vi.fn(),listTeamMembers:vi.fn(),getTeamDepartments:vi.fn(),updateTeamMember:vi.fn(),changeIndependentMemberLifecycle:vi.fn(),createIndependentMember:vi.fn(),changeIndependentLocalAdmin:vi.fn()}));
vi.mock("../app/team",async original=>({...await original<typeof import("../app/team")>(),...api}));
vi.mock("../app/activeClient",()=>({getActiveClientId:()=>"a",getActiveClientName:()=>"Empresa"}));
vi.mock("../components/Shell",()=>({default:({children}:{children:React.ReactNode})=><div>{children}</div>}));
vi.mock("../components/Drawer",()=>({default:({open,children}:{open:boolean;children:React.ReactNode})=>open?<div>{children}</div>:null}));
import Users from "./Users";

const view="social_report.view",edit="social_report.edit",gen="social_report.generate";
const catalog:TeamCatalog={modules:[{code:"social_report",label:"Relatório"}],
 permissions:[{code:view,module:"social_report",label:"Ver Relatório"},{code:edit,module:"social_report",label:"Comentar análises e registrar decisões"},{code:gen,module:"social_report",label:"Gerar relatórios com IA (consome créditos)"}],
 presets:[{code:"administrador",label:"Administrador",access_total:true,view_all:true,codes:[view,edit]},{code:"gestor",label:"Gestor",access_total:false,view_all:true,codes:[view,edit]},{code:"personalizado",label:"Personalizado",access_total:false,view_all:false,codes:[]}]};
const member:TeamMember={user_id:"admin",name:"Administrador",login:"admin@example.test",role:"client_admin",is_global_role:false,preset:"administrador",preset_label:"Administrador",view_all:true,access_total:true,status:"active",permission_overrides:0,codes:[view,edit],last_sign_in_at:null,created_at:null};
let host:HTMLDivElement,root:Root;
(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
beforeEach(()=>{host=document.createElement("div");document.body.append(host);root=createRoot(host);api.getTeamCatalog.mockResolvedValue(catalog);api.listTeamMembers.mockResolvedValue({items:[member]});api.getTeamDepartments.mockResolvedValue({catalog:[],by_user:{}});api.updateTeamMember.mockResolvedValue({codes:[view,edit,gen]});api.changeIndependentMemberLifecycle.mockResolvedValue({});});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.clearAllMocks();vi.restoreAllMocks();});
const button=(label:string)=>[...host.querySelectorAll("button")].find(b=>b.textContent===label)!;
const input=(label:string)=>[...host.querySelectorAll("label")].find(l=>l.textContent?.includes(label))!.querySelector<HTMLInputElement>("input")!;
it("administrador com acesso total autoriza a geração separadamente no Cadastro",async()=>{
 await act(async()=>root.render(<Users canManage myAccessTotal/>));
 await act(async()=>button("Permissões").click());
 const grant=input("Gerar relatórios com IA");
 expect(grant.checked).toBe(false);
 expect(grant.disabled).toBe(false);
 expect(input("Ver Relatório").checked).toBe(true);
 expect(input("Comentar análises").disabled).toBe(true);
 await act(async()=>grant.click());
 await act(async()=>host.querySelector("form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true})));
 expect(api.updateTeamMember).toHaveBeenCalledWith("admin",expect.objectContaining({access_total:true,preset:"administrador",codes:expect.arrayContaining([view,edit,gen])}));
});
it("gestor delegado não pode distribuir a autorização de geração",async()=>{
 api.listTeamMembers.mockResolvedValue({items:[{...member,user_id:"gestor",access_total:false,preset:"gestor",role:"viewer"}]});
 await act(async()=>root.render(<Users canManage myCodes={[view,edit,gen,"team.edit"]}/>));
 await act(async()=>button("Permissões").click());
 expect(input("Gerar relatórios com IA").checked).toBe(false);
 expect(input("Gerar relatórios com IA").disabled).toBe(true);
});

it("administrador independente gerencia somente vínculos comuns da empresa",async()=>{
 const ordinary={...member,user_id:"ordinary",name:"Pessoa",role:"viewer",access_total:false,preset:"personalizado" as const};
 api.listTeamMembers.mockResolvedValue({items:[member,ordinary,{...ordinary,user_id:"staff",is_global_role:true}]});
 vi.spyOn(window,"confirm").mockReturnValue(true);
 await act(async()=>root.render(<Users canManage independentPilot myAccessTotal myUserId="admin"/>));
 expect(host.querySelectorAll(".usersActions")).toHaveLength(2);
 expect(button("Nova senha")).toBeUndefined();
 expect(button("+ Novo usuário")).toBeDefined();
 await act(async()=>button("Desativar").click());
 expect(api.changeIndependentMemberLifecycle).toHaveBeenCalledWith("a","ordinary","deactivate","active");
 await act(async()=>button("Remover").click());
 expect(api.changeIndependentMemberLifecycle).toHaveBeenCalledWith("a","ordinary","remove","active");
});
it("gestor delegado independente não administra ciclo de vida",async()=>{
 api.listTeamMembers.mockResolvedValue({items:[{...member,user_id:"ordinary",role:"viewer",access_total:false}]});
 await act(async()=>root.render(<Users canManage independentPilot myUserId="actor"/>));
 expect(button("Permissões")).toBeDefined();
 expect(button("Desativar")).toBeUndefined();
 expect(button("Remover")).toBeUndefined();
});

it("criação independente usa login interno, sem perfil amplo ou concessão automática",async()=>{
 await act(async()=>root.render(<Users canManage independentPilot myAccessTotal myUserId="admin"/>));
 await act(async()=>button("+ Novo usuário").click());
 expect(host.textContent).toContain("login exclusivo");
 expect(host.textContent).not.toContain("Acesso total (inclusive");
 expect(host.textContent).not.toContain("Ver tudo (todas");
 expect(host.querySelector("select")).toBeNull();
 expect(api.createIndependentMember).not.toHaveBeenCalled();
});

it("só administrador local pleno pode promover ou retirar administração de outro integrante ativo",async()=>{
 const ordinary={...member,user_id:"ordinary",role:"viewer",access_total:false};
 const peer={...member,user_id:"peer"};
 api.listTeamMembers.mockResolvedValue({items:[member,ordinary,peer,{...peer,user_id:"internal",is_global_role:true},{...peer,user_id:"inactive",status:"inactive"}]});
 api.changeIndependentLocalAdmin.mockResolvedValue({});
 vi.spyOn(window,"confirm").mockReturnValue(true);
 await act(async()=>root.render(<Users canManage independentPilot myAccessTotal myUserId="admin"/>));
 expect([...host.querySelectorAll("button")].filter(b=>b.textContent==="Retirar administração")).toHaveLength(1);
 await act(async()=>button("Tornar administrador").click());
 expect(api.changeIndependentLocalAdmin).toHaveBeenCalledWith("a","ordinary","promote");
 await act(async()=>button("Retirar administração").click());
 expect(api.changeIndependentLocalAdmin).toHaveBeenCalledWith("a","peer","demote");
 await act(async()=>root.render(<Users canManage independentPilot myUserId="admin"/>));
 expect(button("Tornar administrador")).toBeUndefined();
 expect(button("Retirar administração")).toBeUndefined();
});

it("suporte global usa fluxo revisado e não oferece mutações antigas no tenant protegido",async()=>{
 api.getIndependentSupportConfig.mockResolvedValue({client_id:"a",independent:true,guarded:true,can_support:true});
 api.readIndependentSupportAdmin.mockResolvedValue({client_id:"a",user_id:"ordinary",revision:"rev",role:"viewer",canonical_admin:false});
 api.changeIndependentSupportAdmin.mockResolvedValue({});
 api.listTeamMembers.mockResolvedValue({items:[{...member,user_id:"ordinary",role:"viewer",access_total:false},{...member,user_id:"internal",is_global_role:true}]});
 vi.spyOn(window,"confirm").mockReturnValue(true);
 await act(async()=>root.render(<Users canManage isTeam myUserId="global"/>));
 expect(button("+ Novo usuário")).toBeDefined();
 expect(button("Adicionar usuário existente")).toBeUndefined();
 expect(button("Nova senha")).toBeUndefined();
 expect(button("Permissões")).toBeDefined();
 expect(button("Tornar administrador local")).toBeDefined();
 await act(async()=>button("Tornar administrador local").click());
 expect(api.changeIndependentSupportAdmin).toHaveBeenCalledWith("a","ordinary","rev","promote");
 expect(api.changeIndependentLocalAdmin).not.toHaveBeenCalled();
});
it("gestora vinculada não recebe ações globais de suporte",async()=>{
 api.getIndependentSupportConfig.mockResolvedValue({client_id:"a",independent:true,guarded:true,can_support:false});
 await act(async()=>root.render(<Users canManage isTeam myUserId="manager"/>));
 expect(button("Regularizar administração")).toBeUndefined();
 expect(button("Retirar administração local")).toBeUndefined();
 expect(button("+ Novo usuário")).toBeUndefined();
});

it.each([false,true])("suporte global autoriza IA explicitamente no editor existente (guarded=%s)",async guarded=>{
 api.getIndependentSupportConfig.mockResolvedValue({client_id:"a",independent:true,guarded,can_support:true});
 api.listTeamMembers.mockResolvedValue({items:[member]});
 api.readIndependentSupportPermissions.mockResolvedValue({client_id:"a",user_id:"admin",revision:"rev",codes:[],eligible_codes:[gen],editable_codes:[gen],admin_special:true,full_admin:true,requires_admin_cleanup:false});
 api.saveIndependentSupportPermissions.mockResolvedValue({codes:[gen]});
 const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
 await act(async()=>root.render(<Users canManage isTeam myUserId="global"/>));
 expect([...host.querySelectorAll("button")].filter(b=>b.textContent==="Permissões")).toHaveLength(1);
 await act(async()=>button("Permissões").click());
 expect(api.readIndependentSupportPermissions).toHaveBeenCalledWith("a","admin");
 expect(input("Gerar relatórios com IA").checked).toBe(false);
 await act(async()=>input("Gerar relatórios com IA").click());
 await act(async()=>host.querySelector("form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true})));
 expect(confirm).toHaveBeenCalledWith(expect.stringContaining("créditos"));
 expect(api.saveIndependentSupportPermissions).toHaveBeenCalledWith("a","admin","rev",[gen]);
 expect(api.updateTeamMember).not.toHaveBeenCalled();
});
