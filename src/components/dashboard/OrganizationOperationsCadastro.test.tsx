// @vitest-environment jsdom
import {act} from "react";
import {createRoot,type Root} from "react-dom/client";
import {beforeEach,afterEach,it,expect,vi} from "vitest";
import OrganizationOperationsCadastro from "./OrganizationOperationsCadastro";
const api=vi.hoisted(()=>({readOperationConfig:vi.fn(),saveOperationConfig:vi.fn()}));
vi.mock("../../app/organizationOperations",()=>api);
(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
beforeEach(()=>{host=document.createElement("div");document.body.appendChild(host);root=createRoot(host);api.readOperationConfig.mockImplementation((_actor,org,month)=>Promise.resolve({organization_id:org,month,version:0,scope_token:"a".repeat(32),scope_changed:false,workers:[{user_id:"u1",name:"Pessoa Demo"}],companies:[{client_id:"a",name:"Cliente Demo"}],snapshot:{model:null,reviewed:false,workers:[],companies:[]}}));});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.resetAllMocks();});
async function click(text:string){const b=[...host.querySelectorAll("button")].find(b=>b.textContent===text);expect(b).toBeTruthy();await act(async()=>b!.click());}
async function select(label:string,value:string){const el=[...host.querySelectorAll("label")].find(l=>l.textContent?.startsWith(label))?.querySelector("select")!;expect(el).toBeTruthy();await act(async()=>{el.value=value;el.dispatchEvent(new Event("change",{bubbles:true}));});}
it("saves operational fields only and preserves eligible workforce",async()=>{
 await act(async()=>root.render(<OrganizationOperationsCadastro org="org" userId="actor" revision={0}/>));
 await click("Editar cadastro operacional");
 await select("Modelo","agency");
 await select("Profissional","u1");
 await select("Departamento inicial","Redação");
 await click("Incluir na equipe");
 await select("Departamento gerencial","Redação");
 expect(host.textContent).toContain("Disponibilidade produtiva semanal");
 expect(host.textContent).toContain("Dedicação (%) · Cliente Demo");
 await select("Empresa","a");await click("Configurar empresa");
 expect(host.textContent).toContain("Trabalhos contratados no mês");
 expect(host.textContent).not.toContain("Remuneração");
 expect(host.textContent).not.toContain("Fee");
 api.saveOperationConfig.mockResolvedValue({});
 await click("Salvar revisão operacional");
 const snapshot=api.saveOperationConfig.mock.calls[0][4];
 expect(snapshot).toEqual({model:"agency",reviewed:false,workers:[{user_id:"u1",department:"Redação",weekly_minutes:null,allocations:[]}],companies:[{client_id:"a",kind:"external",planned_work_count:null}]});
 expect(api.readOperationConfig).toHaveBeenCalledTimes(2);
});
