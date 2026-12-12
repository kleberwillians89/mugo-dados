// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ listProjects: vi.fn(), createProject: vi.fn(), updateProject: vi.fn(), deleteProject: vi.fn(),
  generateProject: vi.fn(), researchProject: vi.fn(), chatProject: vi.fn(), projectToBrief: vi.fn(),
  listProjectVersions: vi.fn(), getProjectVersion: vi.fn(), restoreProjectVersion: vi.fn() }));
const assignees = vi.hoisted(() => vi.fn());
vi.mock("../app/crm", async original => ({ ...(await original<typeof import("../app/crm")>()), listAssignees: assignees }));
vi.mock("../app/projects", async (original) => ({ ...(await original<typeof import("../app/projects")>()), ...api }));
vi.mock("../app/activeClient", () => ({ getActiveClientId: () => "ruah", getActiveClientName: () => "Ruah" }));
vi.mock("../components/Shell", () => ({ default: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("../components/data/PageHeader", () => ({ default: ({ controls }: { controls?: React.ReactNode }) => <div>{controls}</div> }));
vi.mock("../components/goals/GoalsPanel", () => ({ default: ({ canManage, header }: { canManage: boolean; header: (b: React.ReactNode) => React.ReactNode }) =>
  <div data-testid="goals">{header(canManage ? <button type="button">+ Nova meta</button> : null)}metas da empresa</div> }));

import ProjectsPage from "./ProjectsPage";

const BASE = { id: "p1", kind: "evento", title: "Lançamento na loja", status: "fila", format: "Evento / Ativação", target_date: "2026-12-10",
  inputs: { idea: "Ativação com degustação" }, plan: {}, chat: [], created_at: "x", updated_at: "x" };
const PLAN = { summary: "Ativação para 80 convidados.", timeline: [{ date: "2026-11-20", phase: "Pré", task: "Fechar buffet" }],
  staff: [{ role: "Fotógrafo", qty: 2, note: "" }], budget: [{ category: "equipe", item: "Fotógrafo", value: 1500 }, { category: "locacao", item: "Tenda", value: 800 }],
  budget_total: 2300, risks: [{ risk: "Chuva", impact: "alto", mitigation: "Tenda" }], checklist: ["Bateria extra"] };

let host: HTMLDivElement; let root: Root;
beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  assignees.mockResolvedValue({available:true,people:[{user_id:"u-review",name:"Revisor"}]});
  api.listProjectVersions.mockResolvedValue({ versions: [], available: true });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
});
afterEach(() => { act(() => root.unmount()); host.remove(); vi.clearAllMocks(); });
const btn = (label: string) => [...host.querySelectorAll("button")].find((b) => b.textContent?.trim().startsWith(label)) as HTMLButtonElement;
const show = async (kind: "planejamento" | "evento") => { await act(async () => { root.render(<ProjectsPage kind={kind} />); }); await act(async () => {}); };
const type = async (el: HTMLInputElement | HTMLTextAreaElement, value: string) => act(async () => {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value")!.set!.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});

describe("Produção (kind legado evento)", () => {
  it("apresenta Produção sem alterar o tipo persistido ou o radar de eventos", async () => {
    api.listProjects.mockResolvedValue({ projects: [BASE], formats: ["Evento / Ativação", "Filme publicitário", "Jingle / Spot"] });
    await show("evento");
    expect(host.querySelector('[role="tablist"][aria-label="Produção"]')).not.toBeNull();
    expect(api.listProjects).toHaveBeenCalledWith("evento");
    expect(host.textContent).toContain("Lançamento na loja");
  });
  it("pesquisa com a consulta aprovada e salva a referência selecionada", async () => {
    const url = "https://example.com/case";
    const research = { status: "ok", selected: [], items: [
      { url, title: "Case de ativação", summary: "Detalhes", category: "references", researched_at: "2026-11-23" },
    ] };
    api.listProjects.mockResolvedValue({ projects: [BASE], formats: [] });
    api.researchProject.mockResolvedValueOnce({ project: { ...BASE, research } })
      .mockResolvedValueOnce({ project: { ...BASE, research: { ...research, selected: [url] } } });
    await show("evento");
    await act(async () => { (host.querySelector(".projCard") as HTMLButtonElement).click(); });
    await act(async () => { btn("Pesquisa").click(); });
    const panel = host.querySelector('[aria-label="Pesquisa de mercado"]')!;
    await type(panel.querySelectorAll("input")[0], "beach tennis");
    await type(panel.querySelectorAll("input")[1], "São Paulo");
    await act(async () => { btn("Pesquisar").click(); });
    expect(api.researchProject).toHaveBeenCalledWith("evento", "p1", {
      references: "beach tennis São Paulo cases e ativações",
      suppliers: "beach tennis São Paulo locais e fornecedores",
      market: "beach tennis São Paulo tendências de mercado",
    });
    expect(panel.querySelector("a")?.href).toBe(url);
    await act(async () => { btn("Locais e fornecedores").click(); });
    expect(panel.querySelector("a")).toBeNull();
    await act(async () => { btn("Todos").click(); });
    await act(async () => { panel.querySelector<HTMLInputElement>('input[type="checkbox"]')!.click(); });
    expect(api.researchProject).toHaveBeenLastCalledWith("evento", "p1", { selected: [url] });
    expect(panel.querySelector<HTMLInputElement>('input[type="checkbox"]')?.checked).toBe(true);
  });

  it("cria, a IA gera o plano, edita o orçamento e manda para o Briefing", async () => {
    api.listProjects.mockResolvedValue({ projects: [], formats: ["Evento / Ativação", "Podcast"] });
    api.createProject.mockResolvedValue({ project: BASE });
    api.generateProject.mockResolvedValue({ project: { ...BASE, status: "em_andamento", plan: PLAN } });
    api.updateProject.mockImplementation(async (_k, _id, patch) => ({ project: { ...BASE, status: "em_andamento", plan: { ...PLAN, ...patch.plan, budget_total: 1500 } } }));
    api.projectToBrief.mockResolvedValue({ brief: { id: "b9" } });
    await show("evento");
    await act(async () => { btn("Nova produção").click(); });
    await type(host.querySelector(".projNew input") as HTMLInputElement, "Lançamento na loja");
    await act(async () => { btn("Gerar plano de produção").click(); });
    expect(api.createProject).toHaveBeenCalledWith("evento", { title: "Lançamento na loja", format: undefined, target_date: undefined, inputs: {} });
    expect(api.generateProject).toHaveBeenCalledWith("evento", "p1");
    expect(host.querySelector('.projCol[aria-label="Em andamento"]')?.textContent).toContain("Lançamento na loja");
    expect(host.textContent).toContain("Fechar buffet");
    await act(async () => { btn("Orçamento").click(); });
    expect(host.querySelector(".projBudgetTotal b")?.textContent).toContain("2.300");
    await act(async () => { btn("Tirar").click(); });
    await act(async () => { btn("Salvar orçamento").click(); });
    expect(api.updateProject.mock.calls[0][2].plan.budget).toEqual([{ category: "locacao", item: "Tenda", value: 800 }]);
    await act(async () => { btn("Mandar para o Briefing").click(); });
    expect(api.projectToBrief).toHaveBeenCalledWith("evento", "p1");
    expect(host.textContent).toContain("Já está no Briefing");
  });
});

describe("Planejamento", () => {
  it("copiloto responde e a conversa vira plano", async () => {
    const plan = { big_idea: "Presente que chega a tempo", strategy: "Urgência de entrega", kpis: [{ kpi: "Vendas", target: "300 kits" }], risks: ["Estoque"] };
    const proj = { ...BASE, kind: "planejamento", status: "em_andamento", format: null, inputs: { objective: "Vender kits" }, plan };
    api.listProjects.mockResolvedValue({ projects: [proj], formats: [] });
    api.chatProject.mockResolvedValue({ project: { ...proj, chat: [{ role: "equipe", content: "E o frete?", at: "x" }, { role: "copiloto", content: "Frete grátis acima de R$ 199.", at: "x" }] } });
    api.generateProject.mockResolvedValue({ project: { ...proj, plan: { ...plan, big_idea: "Frete grátis no presente" } } });
    await show("planejamento");
    await act(async () => { (host.querySelector(".projCard") as HTMLButtonElement).click(); });
    const bigIdea = () => [...host.querySelectorAll<HTMLLabelElement>(".projEditFields label")].find((l) => l.textContent?.startsWith("Grande ideia"))!.querySelector("textarea")!.value;
    expect(bigIdea()).toBe("Presente que chega a tempo");
    expect(host.querySelector<HTMLTextAreaElement>(".projKpis textarea")?.value).toBe("300 kits");
    await type(host.querySelector(".projCopilot textarea") as HTMLTextAreaElement, "E o frete?");
    await act(async () => { btn("Enviar").click(); });
    expect(api.chatProject).toHaveBeenCalledWith("planejamento", "p1", "E o frete?");
    expect(host.textContent).toContain("Frete grátis acima de R$ 199.");
    await act(async () => { btn("Aplicar a conversa no plano").click(); });
    expect(api.generateProject).toHaveBeenCalledWith("planejamento", "p1", { use_chat: true, instruction: undefined });
    expect(bigIdea()).toBe("Frete grátis no presente");  // conteúdo novo da IA substitui o rascunho sem edição pendente
  });
});

describe("Planejamento com Metas", () => {
  it("mostra a seção Metas (mesmo painel de /metas) só no Planejamento e só para quem vê Metas", async () => {
    api.listProjects.mockResolvedValue({ projects: [], formats: [] });
    await act(async () => { root.render(<ProjectsPage kind="planejamento" goals={{ canManage: true }} />); }); await act(async () => {});
    const section = host.querySelector("section#metas")!;
    expect(section.textContent).toContain("Metas");
    expect(section.querySelector("[data-testid=goals]")).not.toBeNull();
    expect(btn("+ Nova meta")).toBeTruthy();
    await act(async () => { root.render(<ProjectsPage kind="planejamento" goals={null} />); }); await act(async () => {});
    expect(host.querySelector("section#metas")).toBeNull();
    await act(async () => { root.render(<ProjectsPage kind="evento" goals={{ canManage: true }} />); }); await act(async () => {});
    expect(host.querySelector("section#metas")).toBeNull();
  });

  it("'Definir metas' abre direto na seção (rola até ela)", async () => {
    api.listProjects.mockResolvedValue({ projects: [], formats: [] });
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    window.sessionStorage.setItem("mugo:planning:goals", "1");
    await act(async () => { root.render(<ProjectsPage kind="planejamento" goals={{ canManage: false }} />); }); await act(async () => {});
    expect(scroll).toHaveBeenCalled();
    expect(window.sessionStorage.getItem("mugo:planning:goals")).toBeNull();
  });
});

describe("Planejamento: ferramentas abaixo de Metas", () => {
  it("mostra só as ferramentas de pesquisa permitidas, depois de Metas, sem esconder o formulário", async () => {
    api.listProjects.mockResolvedValue({ projects: [], formats: [] });
    window.sessionStorage.setItem("mugo:projects:new", "planejamento");
    const open = vi.fn();
    await act(async () => { root.render(<ProjectsPage kind="planejamento" goals={{ canManage: true }} onOpen={open}
      tools={["radar", "benchmark", "clipping", "engagement", "channels", "brand_health"]} />); });
    await act(async () => {});
    expect(host.querySelector(".projNew")).not.toBeNull();  // formulário aberto
    const labels = [...host.querySelectorAll(".projTools .planningToolCard strong")].map((s) => s.textContent);
    expect(labels).toEqual(["Radar", "Benchmarking"]);
    expect(host.querySelectorAll(".projTools .planningToolIcon")).toHaveLength(2);  // ícone separa título e descrição
    const goals = host.querySelector("#metas")!; const tools = host.querySelector(".projTools")!;
    expect(goals.compareDocumentPosition(tools) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await act(async () => { (host.querySelector(".projTools a") as HTMLAnchorElement).click(); });
    expect(open).toHaveBeenCalledWith("radar");
    window.sessionStorage.clear();
  });

  it("sem permissão para nenhuma, a seção não aparece", async () => {
    api.listProjects.mockResolvedValue({ projects: [], formats: [] });
    await act(async () => { root.render(<ProjectsPage kind="planejamento" tools={[]} />); });
    expect(host.querySelector(".projTools")).toBeNull();
  });
});

it("edita os quatro grupos estratégicos, salva e atribui a conferência com prazo próprio", async () => {
  const p = {...BASE,kind:"planejamento",plan:{strategy:"Estratégia",messages:["Antiga"],channels:[{channel:"Instagram",role:"Alcance"}],phases:[{phase:"Pré",when:"01/12",what:"Teaser"}],kpis:[{kpi:"Visitas",target:"100"}]}};
  api.listProjects.mockResolvedValue({projects:[p],formats:[]});
  api.updateProject.mockImplementation(async (_kind,_id,patch) => ({project:{...p,...patch}}));
  api.projectToBrief.mockResolvedValue({brief:{id:"b-review"}});
  await show("planejamento");
  await act(async()=>{(host.querySelector(".projCard") as HTMLButtonElement).click();});
  const field=(name:string)=>[...host.querySelectorAll("label")].find(l=>l.textContent?.startsWith(name))?.querySelector("textarea,input") as HTMLInputElement|HTMLTextAreaElement;
  await type(field("Mensagens"),"Mensagem nova");
  await type(field("Função do canal"),"Conversão");
  await type(field("Atividades"),"Lançamento");
  await type(field("Meta"),"300");
  await act(async()=>{await new Promise(r=>setTimeout(r,1350));});
  expect(api.updateProject).toHaveBeenCalledWith("planejamento","p1",expect.objectContaining({plan:expect.objectContaining({messages:["Mensagem nova"],channels:[{channel:"Instagram",role:"Conversão"}],phases:[{phase:"Pré",when:"01/12",what:"Lançamento"}],kpis:[{kpi:"Visitas",target:"300"}]})}));
  expect(btn("Mandar para o Briefing").disabled).toBe(true);
  const select=[...host.querySelectorAll("label")].find(l=>l.textContent?.startsWith("Responsável por conferir"))!.querySelector("select")!;
  await act(async()=>{select.value="u-review";select.dispatchEvent(new Event("change",{bubbles:true}));});
  await type(field("Prazo da conferência"),"2026-12-06");
  await act(async()=>{btn("Mandar para o Briefing").click();});
  expect(api.projectToBrief).toHaveBeenCalledWith("planejamento","p1",{assignee_user_id:"u-review",review_due_date:"2026-12-06"});
  expect(host.querySelector('a[href*="briefing=b-review"]')).not.toBeNull();
});
