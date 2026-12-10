// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { beforeEach, afterEach, describe, it, expect, vi } from "vitest";
import OrganizationWorkspace from "./OrganizationWorkspace";
import {readFinance} from "../app/organizationFinance";
const api=vi.hoisted(()=>({
  readOrganizationOverview:vi.fn(),
  readOrganizationExecutive:vi.fn(),
  readOrganizationRoster:vi.fn(),
  readOrganizationOperationalState:vi.fn(),
  saveOrganizationAccess:vi.fn(),
}));
vi.mock("../app/organizations",()=>api);
vi.mock("../components/dashboard/OrganizationFinance",()=>({default:()=>null,OrganizationFinanceCadastro:()=>null}));
vi.mock("../app/organizationFinance",()=>({readFinance:vi.fn().mockRejectedValue(new Error("denied"))}));
vi.mock("../components/data/PageHeader",()=>({default:({title,controls}:{title:string;controls:React.ReactNode})=><header><h1>{title}</h1>{controls}</header>}));
vi.mock("../components/Drawer",()=>({default:({open,children}:{open:boolean;children:React.ReactNode})=>open?<div role="dialog">{children}</div>:null}));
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
const click=async(label:string)=>{const btn=[...host.querySelectorAll("button")].find(b=>b.textContent===label);expect(btn).toBeTruthy();await act(async()=>btn!.click());};
describe("Organization workspace",()=>{
  it("manager sees portfolio only, without fetching the roster or operational state",async()=>{
    await show(<OrganizationWorkspace organization={{...org,role:"organization_manager"}} userId="manager"/>);
    expect(host.textContent).toContain("Shopping 1");
    expect(host.textContent).not.toContain("Cadastro");
    expect([...host.querySelectorAll("button")].some(b=>b.textContent==="Empresas")).toBe(false);
    expect(api.readOrganizationRoster).not.toHaveBeenCalled();
    expect(api.readOrganizationOperationalState).not.toHaveBeenCalled();
    expect(host.querySelector("a")).toBeNull();
    expect(host.textContent).toContain("Visão consolidada");
    expect(host.textContent).toContain("Refações solicitadas pelo cliente");
    expect(host.textContent).not.toContain("Aprovados × alterações");
    expect(host.textContent).not.toContain("Fee mensal");
    await click("Shopping 1");
    expect(host.textContent).toContain("Detalhe gerencial · somente leitura");
    expect(api.readOrganizationOperationalState).not.toHaveBeenCalled();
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
