// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { beforeEach, afterEach, describe, it, expect, vi } from "vitest";
import OrganizationWorkspace from "./OrganizationWorkspace";
import {readFinance} from "../app/organizationFinance";
const api=vi.hoisted(()=>({
  readOrganizationOverview:vi.fn(),
  grantManagementView:vi.fn(),
  revokeManagementView:vi.fn(),
  readOrganizationExecutive:vi.fn(),
  readOrganizationRoster:vi.fn(),
  readOrganizationOperationalState:vi.fn(),
  saveOrganizationAccess:vi.fn(),
}));
vi.mock("../app/organizations",()=>api);
vi.mock("../components/dashboard/OrganizationOperationsCadastro",()=>({default:()=>null}));
vi.mock("../app/organizationFinance",()=>({readFinance:vi.fn().mockRejectedValue(new Error("denied"))}));
vi.mock("../components/data/PageHeader",()=>({default:({title,controls}:{title:string;controls:React.ReactNode})=><header><h1>{title}</h1>{controls}</header>}));
vi.mock("../components/Drawer",()=>({default:({open,children,onClose}:{open:boolean;children:React.ReactNode;onClose:()=>void})=>open?<div role="dialog"><button onClick={onClose}>Fechar</button>{children}</div>:null}));
(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
const org={organization_id:"org-a",name:"Rede Modelo",role:"organization_admin" as const};
beforeEach(()=>{
  vi.mocked(readFinance).mockRejectedValue(new Error("denied"));
  host=document.createElement("div");document.body.appendChild(host);root=createRoot(host);
  api.readOrganizationOverview.mockResolvedValue({organization_id:"org-a",organization_name:"Rede Modelo",clients:[{client_id:"shop1",name:"Shopping 1",status:"active"}]});
  api.readOrganizationExecutive.mockImplementation((_actor,org,month)=>Promise.resolve({organization_id:org,month,clients:[{client_id:org==="org-a"?"shop1":"other",name:org==="org-a"?"Shopping 1":"Outra empresa",status:"active",metrics:{registered_deliveries:10,registered_client_requests:2,unclassified_completed_tasks:1,media_spend_cents:null,coverage:"partial"}}]}));
  api.readOrganizationRoster.mockResolvedValue({organization_id:"org-a",name:"Rede Modelo",members:[{user_id:"u2",role:"organization_member",status:"active",version:1}],provisioning:[{user_id:"u2",login:"mariana",status:"pending_first_access",request_id:"r1"}]});
  api.readOrganizationOperationalState.mockResolvedValue({organization_id:"org-a",user_id:"u2",member_status:"active",first_access_pending:false,clients:[{client_id:"shop1",name:"Shopping 1",state:"direct_access_protected",access_origin:"existing_direct",membership_status:"active",organization_codes:null}]});
});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.resetAllMocks();});
const show=async(node:React.ReactNode)=>{await act(async()=>root.render(node));await act(async()=>{});};
const click=async(label:string,scope:ParentNode=host)=>{const btn=[...scope.querySelectorAll("button")].find(b=>b.textContent===label||b.querySelector(".orgExecutiveCompanyName")?.textContent===label);expect(btn).toBeTruthy();await act(async()=>btn!.click());};
describe("Organization workspace",()=>{
  it("manager sees portfolio only, without fetching the roster or operational state",async()=>{
    await show(<OrganizationWorkspace organization={{...org,role:"organization_manager"}} userId="manager"/>);
    expect(host.textContent).toContain("Shopping 1");
    expect(host.querySelector('[aria-label="Cadastro operacional"]')).toBeNull();
    expect([...host.querySelectorAll("button")].some(b=>b.textContent==="Empresas")).toBe(false);
    expect(api.readOrganizationRoster).not.toHaveBeenCalled();
    expect(api.readOrganizationOperationalState).not.toHaveBeenCalled();
    expect(host.querySelector("a")).toBeNull();
    expect(host.textContent).toContain("Indicadores operacionais");
    expect(host.textContent).toContain("Cartões concluídos sem classificação");
    expect(host.querySelector('[data-measure="unclassified"]')).not.toBeNull();
    expect(host.querySelector('[data-measure="adjustment-intensity"]')?.textContent).toContain('Aguardando validação');
    expect(host.querySelector('option[value="unit-cost"]')).toBeNull();
    expect(host.textContent).toContain("Refações solicitadas pelo cliente");
    expect(host.textContent).not.toContain("Aprovados × alterações");
    expect(host.textContent).not.toContain("Fee mensal");
    expect(host.textContent).not.toContain("Simular cenário");
    await click("Shopping 1");
    expect(host.textContent).toContain("Detalhe gerencial · somente leitura");
    expect(api.readOrganizationOperationalState).not.toHaveBeenCalled();
    expect(readFinance).not.toHaveBeenCalled();
  });
  it("administrator reads Cadastro and protects preexisting direct access",async()=>{
    await show(<OrganizationWorkspace organization={org} userId="admin" section="users"/>);
    expect(host.textContent).toContain("mariana");
    await click("Acessos");
    expect(host.textContent).toContain("Vínculo direto protegido");
    expect(api.readOrganizationOperationalState).toHaveBeenCalledWith("admin","org-a","u2",expect.any(AbortSignal));
    expect(host.textContent).not.toContain("Salvar");
  });
  it("does not present prior organization after switching scope",async()=>{
    let resolveOld: (value:unknown)=>void=()=>{};
    api.readOrganizationOverview.mockImplementationOnce(()=>new Promise(resolve=>{resolveOld=resolve;}));
    await show(<OrganizationWorkspace key="org-a" organization={org} userId="admin"/>);
    api.readOrganizationOverview.mockResolvedValueOnce({organization_id:"org-b",organization_name:"Outra",clients:[{client_id:"other",name:"Outra empresa",status:"active"}]});
    await show(<OrganizationWorkspace key="org-b" organization={{organization_id:"org-b",name:"Outra",role:"organization_manager"}} userId="admin"/>);
    await act(async()=>{resolveOld({organization_id:"org-a",organization_name:"Rede Modelo",clients:[{client_id:"secret",name:"Empresa antiga",status:"active"}]});});
    expect(host.textContent).toContain("Outra empresa");
    expect(host.textContent).not.toContain("Empresa antiga");
  });
});

it("selects only the server-projected permissions and reloads after saving",async()=>{
  const company={client_id:"shop1",name:"Shopping 1",state:"unassigned",access_origin:"none",membership_status:null,organization_codes:null,association_version:1,contract_version:2,editable_permissions:[{code:"meta.view",module:"meta",label:"Ver Meta"}],can_revoke:false};
  const state={organization_id:"org-a",user_id:"u2",member_status:"active",member_version:1,first_access_pending:false,clients:[company]};
  api.readOrganizationOperationalState.mockResolvedValue(state);
  api.saveOrganizationAccess.mockResolvedValue({status:"active"});
  const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
  try {
    await show(<OrganizationWorkspace organization={org} userId="admin" section="users"/>);
    await click("Acessos");await click("Permissões");
    expect(host.textContent).toContain("Ver Meta");
    expect(host.textContent).not.toContain("Gerar relatórios com IA");
    const checkbox=host.querySelector('input[type="checkbox"]') as HTMLInputElement;
    expect(checkbox.checked).toBe(false);
    await act(async()=>checkbox.click());
    await click("Salvar permissões");
    expect(api.saveOrganizationAccess).toHaveBeenCalledWith("admin",state,company,["meta.view"]);
    expect(api.readOrganizationOperationalState).toHaveBeenCalledTimes(2);
  } finally {confirm.mockRestore();}
});
it("does not retry an unconfirmed change without refreshing the snapshot",async()=>{
  const company={client_id:"shop1",name:"Shopping 1",state:"organization_managed",access_origin:"organization",organization_link_id:"link",organization_codes:["meta.view"],editable_permissions:[{code:"meta.view",module:"meta",label:"Ver Meta"}],can_revoke:true};
  api.readOrganizationOperationalState.mockResolvedValue({organization_id:"org-a",user_id:"u2",member_status:"active",member_version:1,first_access_pending:false,clients:[company]});
  api.saveOrganizationAccess.mockRejectedValue(new Error("uncertain"));
  const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
  try {
    await show(<OrganizationWorkspace organization={org} userId="admin" section="users"/>);
    await click("Acessos");await click("Permissões");await click("Revogar acesso");
    expect(host.textContent).toContain("Alteração não confirmada");
    expect([...host.querySelectorAll("button")].find(b=>b.textContent==="Revogar acesso")?.disabled).toBe(true);
    expect(api.saveOrganizationAccess).toHaveBeenCalledTimes(1);
    await click("Atualizar acessos");
    expect(api.readOrganizationOperationalState).toHaveBeenCalledTimes(2);
  } finally {confirm.mockRestore();}
});

it("opens a company only with a separately authorized operational membership",async()=>{
  const openCompany=vi.fn();
  await show(<OrganizationWorkspace organization={org} userId="admin" operationalClientIds={["other"]} onOpenCompany={openCompany}/>);
  await click("Shopping 1");
  expect(host.textContent).not.toContain("Acessar Dashboard da empresa");
  expect(api.readOrganizationRoster).not.toHaveBeenCalled();
  await show(<OrganizationWorkspace organization={org} userId="admin" operationalClientIds={["shop1"]} onOpenCompany={openCompany}/>);
  await click("Acessar Dashboard da empresa");
  expect(openCompany).toHaveBeenCalledWith("shop1");
});

it("shows a clearly labelled synthetic portfolio without consulting private finance",async()=>{
  const demoOrg="9e5a0000-0000-4000-8000-000000000001";
  const ids=["demo-rede-shopping-1","demo-rede-shopping-2"];
  api.readOrganizationExecutive.mockImplementationOnce((_actor,org,month)=>Promise.resolve({organization_id:org,month,
    clients:ids.map((id,i)=>({client_id:id,name:"Shopping "+(i+1),status:"active",metrics:{registered_deliveries:i?70:45,registered_client_requests:i?21:4,unclassified_completed_tasks:0,media_spend_cents:i?4000000:5000000,coverage:"demo"}})),
    demo_finance:{management_model:"network",portfolio_direct_cost_cents:3100000,companies:ids.map((id,i)=>({client_id:id,fee_cents:i?2000000:2500000,margin_bps:i?-500:6000,direct_cost_cents:i?2100000:1000000,planned_work_count:i?45:50,team_size:i?8:5,fte_bps:i?55000:25000})),external_revenue_cents:4500000,external_direct_cost_cents:3100000,external_contribution_cents:1400000,external_margin_bps:3111,unique_allocated_workers:8}}));
  await show(<OrganizationWorkspace organization={{organization_id:demoOrg,name:"Rede Shopping",role:"organization_admin"}} userId="demo-viewer"/>);
  expect(host.textContent).toContain("Ambiente demonstrativo · dados fictícios");
  expect(host.textContent).not.toContain("Indicadores financeiros");
  expect(host.textContent).not.toContain("Evolução financeira");
  expect(host.querySelector('[aria-label="Carteira financeira"]')).toBeNull();
  expect(host.querySelectorAll("[data-measure]")).toHaveLength(5);
  expect(host.querySelector('[data-measure="scope"] h3')?.textContent).toBe("Escopo contratado x Entrega realizada");
  await click("Simular cenário ↗");
  expect(host.querySelector('[role="dialog"]')?.textContent).toContain("Impacto na carteira");
  await click("Fechar");
  const op=host.querySelector('[aria-label="Carteira operacional"]')!;
  const intensity=op.querySelector('[data-measure="adjustment-intensity"]')!;
  expect(intensity.textContent).toContain("Não é percentual de peças refeitas");
  expect(intensity.querySelector(".orgExecutiveCompany")?.getAttribute("aria-label")).toBe("Shopping 2: 30");
  await click("Shopping 2",intensity);
  expect(host.textContent).toContain("25 acima do planejamento");
  for(const panel of op.querySelectorAll("[data-measure]")){
   expect(panel.querySelectorAll(".orgExecutiveCompany")).toHaveLength(1);
   expect(panel.querySelector(".orgExecutiveCompanyName")?.textContent).toBe("Shopping 2");
  }
  await click("Ver todas");
  expect(op.querySelectorAll("[data-measure] .orgExecutiveCompany")).toHaveLength(10);
  await click("Analisar ↗");
  expect(op.querySelectorAll("[data-measure] .orgExecutiveCompany")).toHaveLength(5);
  await click("Ver todas");
  expect(readFinance).not.toHaveBeenCalled();
  expect(host.textContent).not.toContain("Margem");
  expect(host.textContent).not.toContain("Acessar Dashboard da empresa");
});

it("shows all portfolio metrics with independent ranking, common search and selection, without requesting private finance",async()=>{
 const ids=Array.from({length:10},(_,i)=>"client-"+i);
 api.readOrganizationExecutive.mockImplementationOnce((_actor,org,month)=>Promise.resolve({organization_id:org,month,
 clients:ids.map((id,i)=>({client_id:id,name:"Cliente "+i,status:"active",metrics:{registered_deliveries:i+1,registered_client_requests:10-i,unclassified_completed_tasks:0,media_spend_cents:null,coverage:"partial"}}))}));
 await show(<OrganizationWorkspace organization={org} userId="admin"/>);
 const op=host.querySelector('[aria-label="Carteira operacional"]')!;
 const done=op.querySelector('[data-measure="done"]')!;
 const redo=op.querySelector('[data-measure="redo"]')!;
 expect(op.querySelectorAll("[data-measure]")).toHaveLength(6);
 expect(done.querySelector(".orgExecutiveCompanyName")?.textContent).toBe("Cliente 9");
 expect(redo.querySelector(".orgExecutiveCompanyName")?.textContent).toBe("Cliente 0");
 expect(op.querySelectorAll(".orgExecutiveComparison.is-limited")).toHaveLength(6);
 await click("Expandir",op);
 expect(op.querySelector(".orgExecutiveComparison.is-limited")).toBeNull();
 await click("Recolher",op);
 const order=op.querySelector("select")!;
 await act(async()=>{order.value="asc";order.dispatchEvent(new Event("change",{bubbles:true}));});
 expect(done.querySelector(".orgExecutiveCompanyName")?.textContent).toBe("Cliente 0");
 expect(redo.querySelector(".orgExecutiveCompanyName")?.textContent).toBe("Cliente 9");
 await click("Cliente 8",done);
 expect(op.querySelectorAll("[data-measure] .orgExecutiveCompany")).toHaveLength(6);
 expect(op.querySelector('[data-measure="fte"] .orgExecutiveValue')?.textContent).toBe("—");
 expect(op.querySelector('[data-measure="scope"] .orgExecutiveValue')?.textContent).toBe("—");
 await click("Ver todas",op);
 const search=op.querySelector("input")!;
 await act(async()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value")!.set!.call(search,"Cliente 3");search.dispatchEvent(new Event("input",{bubbles:true}));});
 expect(done.querySelectorAll(".orgExecutiveCompany")).toHaveLength(1);
 expect(done.querySelector(".orgExecutiveCompanyName")?.textContent).toBe("Cliente 3");
 expect(redo.querySelector(".orgExecutiveCompanyName")?.textContent).toBe("Cliente 3");
 expect(readFinance).not.toHaveBeenCalled();
 expect(host.textContent).not.toContain("Indicadores financeiros");
 expect(host.textContent).not.toContain("Simular cenário");
});

it("uses reviewed operational dedication without reading finance",async()=>{
 api.readOrganizationExecutive.mockImplementationOnce((_actor,org,month)=>Promise.resolve({organization_id:org,month,
 clients:[{client_id:"shop1",name:"Shopping 1",status:"active",metrics:{registered_deliveries:10,registered_client_requests:2,unclassified_completed_tasks:1,media_spend_cents:null,coverage:"partial"}}],
 operations:{reviewed:true,model:"agency",companies:[{client_id:"shop1",planned_work_count:20,dedication_bps:15000,weekly_capacity_by_department:{"Redação":1200}}]}}));
 await show(<OrganizationWorkspace organization={org} userId="admin"/>);
 expect(host.querySelector('[data-measure="fte"] .orgExecutiveValue')?.textContent).toBe("1,5");
 expect(host.querySelector('[data-measure="scope"] .orgExecutiveValue')?.textContent).toBe("—");
 await click("Shopping 1",host.querySelector('[data-measure="fte"]')!);
 expect(host.textContent).toContain("Escopo informado");
 expect(readFinance).not.toHaveBeenCalled();
});

it("does not read finance for any real viewer",async()=>{
 await show(<OrganizationWorkspace organization={org} userId="commercial"/>);
 expect(readFinance).not.toHaveBeenCalled();
 expect(host.textContent).not.toContain("Fee mensal");
 expect(host.textContent).not.toContain("Custo da equipe");
 expect(host.textContent).not.toContain("Evolução financeira");
 expect(host.querySelector('[aria-label="Carteira financeira"]')).toBeNull();
});

it("explicit-management Cadastro grants only overview to existing accounts and revokes manager access",async()=>{
 api.readOrganizationOverview.mockResolvedValue({organization_id:"org-a",organization_name:"Rede Modelo",explicit_management:true,clients:[]});
 api.readOrganizationRoster.mockResolvedValue({organization_id:"org-a",name:"Rede Modelo",members:[{user_id:"u2",role:"organization_manager",status:"active",version:4}],provisioning:[]});
 api.grantManagementView.mockResolvedValue({status:"active"});
 api.revokeManagementView.mockResolvedValue({status:"inactive"});
 const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
 try{
   await show(<OrganizationWorkspace organization={org} userId="admin" section="users"/>);
   expect(host.textContent).not.toContain("Novo funcionário");
   expect(host.textContent).not.toContain("Acessos por empresa");
   const email=host.querySelector('input[type="email"]') as HTMLInputElement;
   await act(async()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value")!.set!.call(email,"staff@example.test");email.dispatchEvent(new Event("input",{bubbles:true}));});
   await click("Conceder Visão Geral");
   expect(api.grantManagementView).toHaveBeenCalledWith("admin","org-a","staff@example.test");
   await click("Revogar Visão Geral");
   expect(api.revokeManagementView).toHaveBeenCalledWith("admin","org-a","u2",4);
   expect(api.saveOrganizationAccess).not.toHaveBeenCalled();
 }finally{confirm.mockRestore();}
});
