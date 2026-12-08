// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const team = vi.hoisted(() => ({
  getIndependentSupportConfig: vi.fn(async () => ({client_id:"m2",independent:false,guarded:false,can_support:true})),
  getTeamCatalog: vi.fn(async () => ({ modules: [], permissions: [], presets: [{ code: "visualizacao", label: "Visualização", view_all: true, access_total: false, codes: [] }] })),
  listTeamMembers: vi.fn(async () => ({ items: [] as unknown[] })),
  getTeamDepartments: vi.fn(async () => ({ catalog: [], by_user: {} })),
  searchIndependentSupportResponsibles:vi.fn(),readIndependentSupportResponsible:vi.fn(),changeIndependentSupportResponsible:vi.fn(),searchLinkableAccounts: vi.fn(), linkExistingMember: vi.fn(), createTeamMember: vi.fn(), createIndependentSupportMember: vi.fn(), recoverIndependentSupportMember: vi.fn(), removeTeamMember: vi.fn(), readIndependentSupportLifecycle:vi.fn(),changeIndependentSupportLifecycle:vi.fn(),
}));
vi.mock("../app/team", async (original) => ({ ...(await original<typeof import("../app/team")>()), ...team }));
vi.mock("../app/activeClient", () => ({ getActiveClientId: () => "m2", getActiveClientName: () => "M2" }));
vi.mock("../components/Shell", () => ({ default: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("../components/data/PageHeader", () => ({ default: ({ title }: { title: string }) => <h1>{title}</h1> }));
vi.mock("../components/Drawer", () => ({ default: ({ open, children, title }: { open: boolean; children: React.ReactNode; title: string }) =>
  (open ? <div data-drawer={title}>{children}</div> : null) }));

import Users from "./Users";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement; let root: Root;
beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(() => { act(() => root.unmount()); host.remove(); vi.clearAllMocks(); vi.useRealTimers(); });
const show = async (node: React.ReactNode) => { await act(async () => { root.render(node); }); await act(async () => {}); };
const button = (label: string) => [...host.querySelectorAll("button")].find((b) => b.textContent === label) as HTMLButtonElement | undefined;
const type = async (input: HTMLInputElement, value: string) => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, value);
  await act(async () => { input.dispatchEvent(new Event("input", { bubbles: true })); });
};

describe("Usuários: vincular conta existente (briefing integrado, PR 1)", () => {
  it("recupera a lista de usuários após falha sem criar ou alterar contas", async () => {
    team.listTeamMembers.mockRejectedValueOnce(new Error("Failed to fetch"));
    await show(<Users canManage isTeam />);
    expect(host.textContent).toContain("Não foi possível carregar os usuários.");
    expect(host.textContent).not.toContain("Carregando usuários");
    await act(async () => button("Tentar novamente")!.click());
    expect(host.textContent).toContain("Nenhum usuário ativo");
    expect(host.querySelector('[role="alert"]')).toBeNull();
    expect(team.createTeamMember).not.toHaveBeenCalled();
  });

  it("só a equipe Mugô vê o botão", async () => {
    await show(<Users canManage isTeam={false} />);
    expect(button("Adicionar usuário existente")).toBeUndefined();
    expect(button("+ Novo usuário")).toBeTruthy();
  });

  it("busca a Liliu e vincula sem pedir senha", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    team.searchLinkableAccounts.mockResolvedValue({ items: [{ user_id: "u-liliu", name: "Liliu", login: "liliu@mugo.ag", team: true }] });
    team.linkExistingMember.mockResolvedValue({ user_id: "u-liliu", team_member: true, role: "account_manager" });
    await show(<Users canManage isTeam />);
    await act(async () => { button("Adicionar usuário existente")!.click(); });
    const drawer = host.querySelector('[data-drawer="Adicionar usuário existente"]')!;
    expect(drawer.querySelector('input[type="password"]')).toBeNull();
    await type(drawer.querySelector("input")!, "liliu");
    await act(async () => { vi.advanceTimersByTime(400); }); await act(async () => {});
    expect(team.searchLinkableAccounts).toHaveBeenCalledWith("liliu");
    expect(drawer.textContent).toContain("Equipe Mugô");
    await act(async () => { button("Vincular")!.click(); }); await act(async () => {});
    expect(team.linkExistingMember).toHaveBeenCalledWith({ user_id: "u-liliu" });
    expect(host.textContent).toContain("Liliu agora tem acesso a M2 e já aparece entre os responsáveis");
  });

  it.each([
    [true, "já tinha conta: foi vinculada a M2 sem alterar a senha"],
    [false, "precisa confirmar o e-mail pelo link de ativação"],
    [undefined, "já tinha conta: foi vinculada a M2 sem alterar a senha"],
  ])("conta existente com confirmação %s não exibe a senha digitada", async (email_confirmed, notice) => {
    team.createTeamMember.mockResolvedValue({ user_id: "u1", login: "ana@ruah.com", account_created: false, password_applied: false, email_confirmed });
    await show(<Users canManage isTeam />);
    await act(async () => { button("+ Novo usuário")!.click(); });
    const form = host.querySelector("form")!;
    const [, login] = form.querySelectorAll("input");
    await type(login as HTMLInputElement, "ana@ruah.com");
    await act(async () => { form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }); await act(async () => {});
    expect(host.textContent).toContain(notice);
    expect(host.textContent).not.toContain("esta senha não aparece de novo");
  });
});

describe("Suporte global: criação independente", () => {
  it("reutiliza Novo usuário em empresa protegida sem perfil e sem permissões", async () => {
    team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:true,guarded:true,can_support:true});
    team.createIndependentSupportMember.mockResolvedValue({user_id:"u1",login:"mgi-ana-123456789abc",account_created:true,password_applied:true,email_confirmed:true});
    const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
    try {
      await show(<Users canManage isTeam />);
      expect(button("Adicionar usuário existente")).toBeUndefined();
      await act(async () => button("+ Novo usuário")!.click());
      const form=host.querySelector("form")!;
      expect(form.querySelector("select")).toBeNull();
      expect(form.textContent).toContain("Senha inicial");
      const [,login,password]=form.querySelectorAll("input");
      await type(login,"ana");
      await act(async () => { form.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true})); });
      expect(confirm).toHaveBeenCalled();
      expect(team.createIndependentSupportMember).toHaveBeenCalledWith("m2",{name:"",alias:"ana",password:password.value});
      expect(team.createTeamMember).not.toHaveBeenCalled();
      expect(host.textContent).toContain("mgi-ana-123456789abc");
    } finally {confirm.mockRestore();team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:false,guarded:false,can_support:true});}
  });
  it("gestora vinculada não recebe criação em empresa protegida", async () => {
    team.getIndependentSupportConfig.mockResolvedValueOnce({client_id:"m2",independent:true,guarded:true,can_support:false});
    await show(<Users canManage isTeam />);
    expect(button("+ Novo usuário")).toBeUndefined();
    expect(team.createIndependentSupportMember).not.toHaveBeenCalled();
  });
});

it("consulta e recupera somente a referência explícita", async () => {
  team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:true,guarded:true,can_support:true});
  const login="mgi-ana-123456789abc";
  team.recoverIndependentSupportMember.mockResolvedValueOnce({client_id:"m2",login,status:"identified"}).mockResolvedValueOnce({client_id:"m2",login,status:"recovered"});
  const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
  try {
    await show(<Users canManage isTeam />);
    await act(async()=>button("+ Novo usuário")!.click());
    await act(async()=>button("Recuperar vínculo de uma criação anterior")!.click());
    const form=host.querySelector("form")!;
    expect(form.querySelectorAll("input")).toHaveLength(1);
    await type(form.querySelector("input")!,login);
    await act(async()=>{form.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));});
    expect(team.recoverIndependentSupportMember).toHaveBeenCalledWith("m2",login,"inspect");
    expect(host.textContent).toContain("Identidade registrada");
    await act(async()=>{form.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));});
    expect(team.recoverIndependentSupportMember).toHaveBeenCalledWith("m2",login,"recover");
    expect(host.textContent).toContain("Vínculo recuperado");
    expect(team.createIndependentSupportMember).not.toHaveBeenCalled();
  } finally {confirm.mockRestore();team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:false,guarded:false,can_support:true});}
});


describe("Suporte global: ciclo de vida",()=>{
  const member={user_id:"u1",name:"Pessoa Teste",login:"user.test",role:"viewer",is_global_role:false,preset:"personalizado",preset_label:"Personalizado",view_all:false,access_total:false,status:"active",codes:[],permission_overrides:0,last_sign_in_at:null,created_at:null};
  it.each([false,true])("reutiliza controles de vínculo e não usa o fluxo legado (guarded=%s)",async guarded=>{
    team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:true,guarded,can_support:true});
    team.listTeamMembers.mockResolvedValue({items:[member]});
    team.readIndependentSupportLifecycle.mockResolvedValue({client_id:"m2",user_id:"u1",status:"active",revision:"rev"});
    team.changeIndependentSupportLifecycle.mockResolvedValue({client_id:"m2",user_id:"u1",action:"remove",status:null,account_preserved:true,explicit_grants_reset:false});
    const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
    try{
      await show(<Users canManage isTeam/>);
      expect([...host.querySelectorAll("button")].filter(b=>b.textContent==="Remover")).toHaveLength(1);
      await act(async()=>button("Remover")!.click());
      expect(team.changeIndependentSupportLifecycle).toHaveBeenCalledWith("m2","u1","rev","remove");
      expect(team.removeTeamMember).not.toHaveBeenCalled();
      expect(confirm).toHaveBeenCalledWith(expect.stringContaining("outros vínculos permanecem"));
    }finally{confirm.mockRestore();team.listTeamMembers.mockResolvedValue({items:[]});team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:false,guarded:false,can_support:true});}
  });
  it("não mostra controle para gestora vinculada nem administrador local em empresa protegida",async()=>{
    team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:true,guarded:true,can_support:false});
    team.listTeamMembers.mockResolvedValue({items:[member]});
    try{await show(<Users canManage isTeam/>);expect(button("Remover")).toBeUndefined();
      expect(team.changeIndependentSupportLifecycle).not.toHaveBeenCalled();
      team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:true,guarded:true,can_support:true});
      team.listTeamMembers.mockResolvedValue({items:[{...member,role:"client_admin",access_total:true}]});
      await act(async()=>root.render(<Users key="admin" canManage isTeam/>));
      expect(button("Remover")).toBeUndefined();
    }finally{team.listTeamMembers.mockResolvedValue({items:[]});team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:false,guarded:false,can_support:true});}
  });
});

it("vincula somente responsável Mugô pelo fluxo revisado, na empresa explícita",async()=>{
 team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:true,guarded:true,can_support:true});
 team.searchIndependentSupportResponsibles.mockResolvedValue({client_id:"m2",items:[{user_id:"staff",name:"Pessoa Mugô",login:"staff@example.test",team:true},{user_id:"customer",name:"Cliente",login:"customer@example.test",team:false}]});
 team.readIndependentSupportResponsible.mockResolvedValue({client_id:"m2",user_id:"staff",revision:"rev",linked:false});
 team.changeIndependentSupportResponsible.mockResolvedValue({client_id:"m2",user_id:"staff",action:"link",account_preserved:true});
 const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
 vi.useFakeTimers({shouldAdvanceTime:true});
 try{
  await show(<Users canManage isTeam myUserId="global"/>);
  await act(async()=>button("Vincular responsável Mugô")!.click());
  const drawer=host.querySelector('[data-drawer="Vincular responsável Mugô"]')!;
  await type(drawer.querySelector("input")!,"pessoa");
  await act(async()=>vi.advanceTimersByTime(400));
  await act(async()=>{});
  expect(team.searchIndependentSupportResponsibles).toHaveBeenCalledWith("m2","pessoa");
  expect(drawer.textContent).not.toContain("customer@example.test");
  await act(async()=>button("Vincular")!.click());
  expect(team.changeIndependentSupportResponsible).toHaveBeenCalledWith("m2","staff","rev","link");
  expect(team.linkExistingMember).not.toHaveBeenCalled();
 }finally{confirm.mockRestore();team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:false,guarded:false,can_support:true});}
});
it("desvincula somente a atribuição local de um integrante Mugô",async()=>{
 team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:true,guarded:true,can_support:true});
 team.listTeamMembers.mockResolvedValue({items:[{user_id:"staff",name:"Pessoa Mugô",login:"staff@example.test",role:"account_manager",is_global_role:true,status:"active",codes:[],view_all:false,access_total:false}]});
 team.readIndependentSupportResponsible.mockResolvedValue({client_id:"m2",user_id:"staff",revision:"rev",linked:true});
 team.changeIndependentSupportResponsible.mockResolvedValue({client_id:"m2",user_id:"staff",action:"unlink",account_preserved:true});
 const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
 try{
  await show(<Users canManage isTeam myUserId="global"/>);
  await act(async()=>button("Desvincular")!.click());
  expect(team.changeIndependentSupportResponsible).toHaveBeenCalledWith("m2","staff","rev","unlink");
  expect(team.removeTeamMember).not.toHaveBeenCalled();
 }finally{confirm.mockRestore();team.listTeamMembers.mockResolvedValue({items:[]});team.getIndependentSupportConfig.mockResolvedValue({client_id:"m2",independent:false,guarded:false,can_support:true});}
});
