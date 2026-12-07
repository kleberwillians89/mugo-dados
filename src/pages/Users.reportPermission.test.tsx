// @vitest-environment jsdom
import {act} from "react";
import {createRoot,type Root} from "react-dom/client";
import {afterEach,beforeEach,expect,it,vi} from "vitest";
import type {TeamCatalog,TeamMember} from "../app/team";
const api=vi.hoisted(()=>({getTeamCatalog:vi.fn(),listTeamMembers:vi.fn(),getTeamDepartments:vi.fn(),updateTeamMember:vi.fn()}));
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
beforeEach(()=>{host=document.createElement("div");document.body.append(host);root=createRoot(host);api.getTeamCatalog.mockResolvedValue(catalog);api.listTeamMembers.mockResolvedValue({items:[member]});api.getTeamDepartments.mockResolvedValue({catalog:[],by_user:{}});api.updateTeamMember.mockResolvedValue({codes:[view,edit,gen]});});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.clearAllMocks();});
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
