// @vitest-environment jsdom
import {act} from "react";
import {createRoot,type Root} from "react-dom/client";
import {afterEach,beforeEach,describe,expect,it,vi} from "vitest";
import OrganizationFinance from "./OrganizationFinance";
const api=vi.hoisted(()=>({readFinance:vi.fn(),saveFinance:vi.fn()}));
vi.mock("../../app/organizationFinance",()=>api);
(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
const month="2026-12-01";
const snapshot={month,roster_reviewed:false,workers:[],companies:[]};
const result={organization_id:"org-a",month,version:0,access_level:"write" as const,writable:true,scope_token:"a".repeat(32),scope_changed:false,companies:[{client_id:"shop",name:"Shopping Demo"}],workers:[{user_id:"u1",name:"Pessoa Demo"}],snapshot,calculated:{companies:[],external_revenue_cents:null,external_direct_cost_cents:null,external_contribution_cents:null,external_margin_bps:null,internal_direct_cost_cents:null,unallocated_cost_cents:null,unique_allocated_workers:0}};
beforeEach(()=>{host=document.createElement("div");document.body.appendChild(host);root=createRoot(host);api.readFinance.mockResolvedValue(result);});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.resetAllMocks();});
async function show(writable=true){api.readFinance.mockResolvedValueOnce({...result,writable});await act(async()=>root.render(<OrganizationFinance org="org-a" userId="actor" month={month}/>));}
async function click(name:string){const b=[...host.querySelectorAll("button")].find(b=>b.textContent===name);expect(b).toBeTruthy();await act(async()=>b!.click());}
describe("financial panel",()=>{
 it("renders only after a successful authorized read",async()=>{
   api.readFinance.mockRejectedValueOnce(new Error("403"));
   await act(async()=>root.render(<OrganizationFinance org="org-a" userId="actor" month={month}/>));
   expect(host.textContent).toBe("");
 });
 it("read-only authority sees summary but no edit controls",async()=>{
   await show(false);expect(host.textContent).toContain("Rentabilidade da carteira");
   expect(host.textContent).toContain("Não informado");
   expect(host.textContent).not.toContain("Editar cadastro financeiro");
 });
 it("opens editor and saves a versioned snapshot, then reloads",async()=>{
   await show();
   await click("Editar cadastro financeiro");
   expect(host.textContent).toContain("Profissional");
   expect(host.textContent).toContain("Shopping Demo");
   api.saveFinance.mockResolvedValue({organization_id:"org-a",month,version:1});
   await click("Salvar revisão mensal");
   expect(api.saveFinance).toHaveBeenCalledWith("actor","org-a",month,0,"a".repeat(32),snapshot);
   expect(api.readFinance).toHaveBeenCalledTimes(2);
 });
 it("warns about changed monthly composition and identifies historical units",async()=>{
   api.readFinance.mockResolvedValueOnce({...result,scope_changed:true,companies:[{client_id:"shop",name:"Shopping Demo",active:false}]});
   await act(async()=>root.render(<OrganizationFinance org="org-a" userId="actor" month={month}/>));
   expect(host.textContent).toContain("A equipe ou carteira mudou");
   await click("Editar cadastro financeiro");
   expect(host.textContent).toContain("histórico do mês");
 });
 it("removes private data after an unconfirmed save and requires refresh",async()=>{
   await show();await click("Editar cadastro financeiro");
   api.saveFinance.mockRejectedValue(new Error("conflict"));
   await click("Salvar revisão mensal");
   expect(host.textContent).toContain("Gravação não confirmada");
   expect(host.textContent).not.toContain("Shopping Demo");
   await click("Atualizar dados financeiros");
   expect(api.readFinance).toHaveBeenCalledTimes(2);
 });
});
