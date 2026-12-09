import { describe,it,expect,vi,beforeEach } from "vitest";
import { saveOrganizationAccess, type OrganizationOperationalState, type OperationalCompany } from "./organizations";
const api=vi.hoisted(()=>({patchOrganizationSession:vi.fn(),readOrganizationSession:vi.fn()}));
vi.mock("./api",()=>api);
const company:OperationalCompany={client_id:"shop1",name:"Shopping",state:"organization_managed",access_origin:"organization",membership_status:"active",organization_codes:["meta.view","google.view"],organization_link_id:"link",association_version:4,contract_version:7,editable_permissions:[{code:"meta.view",module:"meta",label:"Ver Meta"}],can_revoke:true};
const state:OrganizationOperationalState={organization_id:"org",user_id:"target",member_status:"active",member_version:3,first_access_pending:false,clients:[company]};
beforeEach(()=>vi.resetAllMocks());
describe("organization write snapshots",()=>{
  it("sends exact prior versions and explicit permissions, never adds rights",async()=>{
    api.patchOrganizationSession.mockResolvedValue({client_id:"shop1",user_id:"target",membership_id:"link",status:"active"});
    await saveOrganizationAccess("actor",state,company,["meta.view"]);
    expect(api.patchOrganizationSession).toHaveBeenCalledWith("actor","/org/members/target/companies/shop1/access",{
      action:"edit",expected_member_version:3,expected_association_version:4,expected_contract_version:7,expected_link:"link",codes:["meta.view"],expected_codes:["meta.view","google.view"]});
  });
  it("rejects a foreign object, self edit, uncontracted codes and a mismatched confirmation",async()=>{
    await expect(saveOrganizationAccess("actor",state,{...company},["meta.view"])).rejects.toThrow();
    await expect(saveOrganizationAccess("target",state,company,["meta.view"])).rejects.toThrow();
    await expect(saveOrganizationAccess("actor",state,company,["team.edit"])).rejects.toThrow();
    expect(api.patchOrganizationSession).not.toHaveBeenCalled();
    api.patchOrganizationSession.mockResolvedValue({client_id:"foreign",user_id:"target",membership_id:"link",status:"active"});
    await expect(saveOrganizationAccess("actor",state,company,["meta.view"])).rejects.toThrow();
  });
});

it("saves departments only for the selected company with the exact previous snapshot",async()=>{
  const scoped={...company,organization_departments:["Social Media"],department_options:["Social Media","Mídia"]};
  const snapshot={...state,clients:[scoped]};
  api.patchOrganizationSession.mockResolvedValue({client_id:"shop1",user_id:"target",membership_id:"link",status:"active"});
  await saveOrganizationAccess("actor",snapshot,scoped,["meta.view"],["Mídia"]);
  expect(api.patchOrganizationSession.mock.calls[0][2]).toMatchObject({departments:["Mídia"],expected_departments:["Social Media"]});
  await expect(saveOrganizationAccess("actor",snapshot,scoped,["meta.view"],["Outra"])).rejects.toThrow();
});
