// @vitest-environment jsdom
import {act} from "react";
import {createRoot,type Root} from "react-dom/client";
import {afterEach,beforeEach,expect,it,vi} from "vitest";
import type {TeamCatalog,TeamMember,IndependentDelegation} from "../../app/team";
const api=vi.hoisted(()=>({readIndependentDelegation:vi.fn(),saveIndependentDelegation:vi.fn(),readIndependentAdminPermissions:vi.fn(),saveIndependentAdminPermissions:vi.fn()}));
vi.mock("../../app/team",()=>api);
vi.mock("../../app/activeClient",()=>({getActiveClientId:()=>"a"}));
vi.mock("../Drawer",()=>({default:({children}:{children:React.ReactNode})=><div>{children}</div>}));
import Editor from "./IndependentPermissionsEditor";
const view="social_report.view",gen="social_report.generate",meta="meta.view";
const catalog:TeamCatalog={modules:[{code:"social_report",label:"Relatório"},{code:"meta",label:"Meta"}],permissions:[
 {code:view,module:"social_report",label:"Ver Relatório"},{code:gen,module:"social_report",label:"Gerar relatórios com IA"},{code:meta,module:"meta",label:"Ver Meta"}],presets:[]};
const member={user_id:"u",name:"Pessoa",login:"p"} as TeamMember;
const data:IndependentDelegation={client_id:"a",user_id:"u",revision:"rev",codes:[view,meta],eligible_codes:[view,gen],editable_codes:[view,gen],full_admin:true,requires_admin_cleanup:false};
let host:HTMLDivElement,root:Root;
const saved=vi.fn();
(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
beforeEach(()=>{host=document.createElement("div");document.body.append(host);root=createRoot(host);api.readIndependentDelegation.mockResolvedValue(data);api.saveIndependentDelegation.mockResolvedValue({codes:[view,gen]});});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.clearAllMocks();});
const render=()=>act(async()=>root.render(<Editor clientId="a" member={member} catalog={catalog} onClose={()=>{}} onSaved={saved}/>));
const input=(label:string)=>[...host.querySelectorAll("label")].find(l=>l.textContent?.includes(label))!.querySelector<HTMLInputElement>("input")!;
const submit=()=>act(async()=>host.querySelector("form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true})));
it("mostra somente direitos contratados e salva seleção explícita com revisão",async()=>{
 await render();
 expect(host.textContent).not.toContain("Ver Meta");
 expect(host.textContent).toContain("permissões antigas fora do contrato");
 expect(input("Ver Relatório").checked).toBe(true);
 expect(input("Gerar relatórios").checked).toBe(false);
 await act(async()=>input("Gerar relatórios").click());
 await submit();
 expect(api.saveIndependentDelegation).toHaveBeenCalledWith("a","u","rev",[view,gen]);
 expect(saved).toHaveBeenCalledOnce();
});
it("gestor delegado não modifica a autorização de IA",async()=>{
 api.readIndependentDelegation.mockResolvedValue({...data,codes:[view,gen],editable_codes:[view],full_admin:false});
 await render();
 expect(input("Gerar relatórios").checked).toBe(true);
 expect(input("Gerar relatórios").disabled).toBe(true);
});
it("impede a edição enquanto administrador precisa revisar direitos antigos",async()=>{
 api.readIndependentDelegation.mockResolvedValue({...data,full_admin:false,requires_admin_cleanup:true});
 await render();
 expect(host.textContent).toContain("precisa revisar");
 await submit();
 expect(api.saveIndependentDelegation).not.toHaveBeenCalled();
});

it("administrador pleno edita somente autorizações especiais, inclusive IA sem checkbox de visualização",async()=>{
 api.readIndependentAdminPermissions.mockResolvedValue({...data,admin_special:true,codes:[gen],eligible_codes:[gen],editable_codes:[gen]});
 api.saveIndependentAdminPermissions.mockResolvedValue({codes:[]});
 await act(async()=>root.render(<Editor clientId="a" member={{...member,access_total:true}} catalog={catalog} onClose={()=>{}} onSaved={saved}/>));
 expect(input("Gerar relatórios").checked).toBe(true);
 expect(host.textContent).not.toContain("Ver Relatório");
 await act(async()=>input("Gerar relatórios").click());
 await submit();
 expect(api.saveIndependentAdminPermissions).toHaveBeenCalledWith("a","u","rev",[]);
 expect(api.saveIndependentDelegation).not.toHaveBeenCalled();
});
