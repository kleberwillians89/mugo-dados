// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { beforeEach, afterEach, describe, it, expect, vi } from "vitest";
import OrganizationMemberCreate from "./OrganizationMemberCreate";
import { OrganizationFirstAccess } from "../../pages/OrganizationAccountActions";
const api=vi.hoisted(()=>({readProvisioningOptions:vi.fn(),createOrganizationMember:vi.fn(),completeFirstAccess:vi.fn(),acceptOrganizationInvitation:vi.fn()}));
vi.mock("../../app/organizations",()=>api);
(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
beforeEach(()=>{host=document.createElement("div");document.body.appendChild(host);root=createRoot(host);
  api.readProvisioningOptions.mockResolvedValue({organization_id:"org-a",waiver_available:false,clients:[
    {client_id:"a1",name:"Unidade 1",editable_permissions:[{code:"meta.view",module:"meta",label:"Meta: ver"}],department_options:["Mídia"]},
    {client_id:"a2",name:"Unidade 2",editable_permissions:[],department_options:[]}]});});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.resetAllMocks();});
const show=async(node:React.ReactNode)=>{await act(async()=>root.render(node));await act(async()=>{});};
const type=async(label:string,value:string)=>{const input=[...host.querySelectorAll("label")].find(l=>l.textContent?.startsWith(label))!.querySelector("input")!;
  await act(async()=>{const set=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value")!.set!;set.call(input,value);input.dispatchEvent(new Event("input",{bubbles:true}));});};
const submit=async()=>act(async()=>{host.querySelector("form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));});
describe("Organization direct creation",()=>{
  it("keeps the same reference across an uncertain retry and never shows the password",async()=>{
    await show(<OrganizationMemberCreate actor="admin" org="org-a" onClose={()=>{}} onCreated={()=>{}}/>);
    expect(host.textContent).toContain("Empresa ainda não habilitada");
    await type("Nome completo","Funcionária");await type("Login","func");await type("Senha temporária","Temp#1234");await type("Confirmar senha","Temp#1234");
    const box=[...host.querySelectorAll("label")].find(l=>l.textContent==="Meta: ver")!.querySelector("input")!;
    await act(async()=>box.click());
    api.createOrganizationMember.mockRejectedValueOnce(new Error("Criação não confirmada."));
    await submit();
    expect(host.textContent).toContain("Criação não confirmada");
    api.createOrganizationMember.mockResolvedValueOnce({request_id:"x",login:"mgi-func-0123456789ab",user_id:"u",status:"pending_first_access",account_created:true,replayed:false});
    await submit();
    const [first,second]=api.createOrganizationMember.mock.calls;
    expect(first[2].request_id).toBe(second[2].request_id);
    expect(first[2].companies).toEqual([{client_id:"a1",codes:["meta.view"],departments:[]}]);
    expect(first[2].waive_first_access).toBe(false);
    expect(host.textContent).toContain("mgi-func-0123456789ab");
    expect(host.innerHTML).not.toContain("Temp#1234");
  });
  it("first access requires a different new password and signs out after success",async()=>{
    const logout=vi.fn();
    await show(<OrganizationFirstAccess userId="u" state={{pending:true,organization_name:"Rede"}} onLogout={logout}/>);
    await type("Senha temporária","Temp#1234");await type("Nova senha","Temp#1234");await type("Confirmar nova senha","Temp#1234");
    await submit();
    expect(api.completeFirstAccess).not.toHaveBeenCalled();
    await type("Senha temporária","Temp#1234");await type("Nova senha","Nova#5678");await type("Confirmar nova senha","Nova#5678");
    api.completeFirstAccess.mockResolvedValueOnce({status:"completed",reauthenticate:true});
    await submit();
    expect(api.completeFirstAccess).toHaveBeenCalledWith("u",{current_password:"Temp#1234",new_password:"Nova#5678",new_password_confirmation:"Nova#5678"});
    expect(host.textContent).toContain("Entre novamente");
  });
});
