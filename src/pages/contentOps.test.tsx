// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  getClipping: vi.fn(), getClippingInsights: vi.fn(), getClippingReport: vi.fn(), exportClipping: vi.fn(), refreshClipping: vi.fn(), saveClippingSettings: vi.fn(), setClippingStatus: vi.fn(), clippingToCalendar: vi.fn(),
  listCampaigns: vi.fn(), getCampaign: vi.fn(), createCampaign: vi.fn(), regeneratePiece: vi.fn(), editPiece: vi.fn(), setCampaignStatus: vi.fn(), campaignToCalendar: vi.fn(),
  listMatrices: vi.fn(), getMatrix: vi.fn(), createMatrix: vi.fn(), completeMatrix: vi.fn(), updateMatrixBriefing: vi.fn(), updateMatrixPeriod: vi.fn(), archiveMatrix: vi.fn(), updateOpportunity: vi.fn(), addOpportunity: vi.fn(), deleteOpportunity: vi.fn(), refineOpportunity: vi.fn(), createOpportunityContent: vi.fn(),
  submitMatrixApproval: vi.fn(), commentMatrixApproval: vi.fn(), decideMatrixApproval: vi.fn(),
  setOpportunitiesStatus: vi.fn(), matrixToCalendar: vi.fn(),
  listDocuments: vi.fn(), getDocument: vi.fn(), createDocument: vi.fn(), saveDocument: vi.fn(), documentAI: vi.fn(), documentToCalendar: vi.fn(),
}));
const studioApi = vi.hoisted(() => ({ getBrandProfile: vi.fn(), strategyChat: vi.fn() }));
const briefsApi = vi.hoisted(() => ({ listBriefs: vi.fn() }));
vi.mock("../app/contentOps", async (original) => ({ ...(await original<typeof import("../app/contentOps")>()), ...api }));
vi.mock("../app/studio", async (original) => ({ ...(await original<typeof import("../app/studio")>()), ...studioApi }));
vi.mock("../app/briefs", async (original) => ({ ...(await original<typeof import("../app/briefs")>()), ...briefsApi }));
vi.mock("../components/clipping/BrandHealth", () => ({ default: () => <p>Painel saúde da marca</p> }));
vi.mock("./Radar", () => ({ default: () => <p>Radar cultural do teste</p> }));
vi.mock("../components/clipping/BrandHealthAlerts", () => ({ default: () => <p>Alertas da marca</p> }));
vi.mock("../components/Shell", () => ({ default: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("./Calendar", () => ({ default: () => <label>Calendário incorporado<input aria-label="Rascunho local do calendário" defaultValue="" /></label> }));

import Clipping from "./Clipping";
import Campaigns from "./Campaigns";
import RedacaoPage from "./RedacaoPage";
import { pieceText } from "../app/contentOps";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
// jsdom não mede layout; o editor (ProseMirror) pede retângulos ao rolar até o cursor.
const noRects = () => ({ length: 0, item: () => null, [Symbol.iterator]: [][Symbol.iterator] }) as unknown as DOMRectList;
const zeroRect = () => ({ x: 0, y: 0, top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0, toJSON: () => ({}) }) as DOMRect;
Range.prototype.getClientRects = Range.prototype.getClientRects || noRects;
Range.prototype.getBoundingClientRect = Range.prototype.getBoundingClientRect || zeroRect;
for (const proto of [Text.prototype, Node.prototype] as unknown as { getClientRects?: () => DOMRectList }[]) proto.getClientRects = proto.getClientRects || noRects;
document.elementFromPoint = document.elementFromPoint || (() => null);
let host: HTMLDivElement; let root: Root;
let scrollTargets: string[];
beforeEach(() => { scrollTargets = []; Element.prototype.scrollIntoView = function () { scrollTargets.push((this as HTMLElement).id); };
  window.history.replaceState({}, "", "/social-media"); api.getClippingInsights?.mockResolvedValue(null); api.listMatrices.mockResolvedValue({ matrices: [] }); api.listDocuments.mockResolvedValue({ documents: [] }); api.listCampaigns.mockResolvedValue({ campaigns: [] });
  briefsApi.listBriefs.mockResolvedValue({ briefs: [], team: true, destinations: {}, roles: {} });
  studioApi.getBrandProfile.mockResolvedValue({ profile: { pillars: [{ name: "Produto", weight: 60, description: "" }, { name: "Bastidores", weight: 40, description: "" }],
    editorial_platforms: ["instagram", "tiktok"], posts_per_week: 3, posts_per_week_by_platform: {} }, saved: true });
  studioApi.strategyChat.mockResolvedValue({ reply: "Use Produto como eixo principal.", suggested_actions: ["Criar carrossel"], based_on: { posts_analisados: 3 } });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(() => { act(() => root.unmount()); host.remove(); window.history.replaceState({}, "", "/"); vi.clearAllMocks(); });
const show = async (node: React.ReactNode) => { await act(async () => { root.render(node); }); await act(async () => {}); };

const week = { current: { total: 5, marca: 4, concorrente: 1, positivo: 2, neutro: 1, negativo: 1 }, previous: { total: 2, marca: 2, concorrente: 0, positivo: 1, neutro: 1, negativo: 0 }, marca_variacao: 2 };

describe("Clipping", () => {
  it("abre em Hoje; Matérias, Radar cultural e Alertas continuam nas abas (Alertas só para a agência)", async () => {
    api.getClipping.mockResolvedValue({ items: [], week, settings: { saved: true, last_run_at: null } });
    await show(<Clipping canManage />);
    expect(host.textContent).toContain("Nos últimos 7 dias");
    expect([...host.querySelectorAll(".clipTabs button")].map((b) => b.textContent)).toEqual(["Hoje", "Todas as matérias", "Radar cultural", "Alertas"]);
    expect(host.textContent).not.toContain("Painel saúde da marca");  // Saúde da Marca tem a aba própria
    await show(<Clipping />);
    expect([...host.querySelectorAll(".clipTabs button")].map((b) => b.textContent)).toEqual(["Hoje", "Todas as matérias", "Radar cultural"]);
  });

  it("o Radar cultural continua na aba própria", async () => {
    api.getClipping.mockResolvedValue({ items: [], week, settings: { saved: true, last_run_at: null } });
    await show(<Clipping canManage initialTab="radar" />);
    expect(host.textContent).toContain("Radar cultural do teste");
  });

  it("?aba=alertas abre direto nos alertas", async () => {
    api.getClipping.mockResolvedValue({ items: [], week, settings: { saved: true, last_run_at: null } });
    window.history.replaceState({}, "", "/clipping?aba=alertas");
    await show(<Clipping canManage />);
    expect(host.textContent).toContain("Alertas da marca");
  });

  it("sem termos, pede a configuração", async () => {
    api.getClipping.mockResolvedValue({ items: [], week, settings: { brand_terms: [], competitor_terms: [], exclude_terms: [], active: true, last_run_at: null, saved: false } });
    await show(<Clipping canManage initialTab="materias" />);
    expect(host.textContent).toContain("Configure os termos");
  });

  it("mostra o resumo da semana e cada notícia com fonte e leitura da IA", async () => {
    api.getClipping.mockResolvedValue({ week, settings: { brand_terms: ["Curavino"], competitor_terms: [], exclude_terms: [], active: true, last_run_at: null, saved: true },
      items: [{ id: "n1", url: "https://news/1", title: "Curavino lança linha natural", source: "Revista Adega", published_at: "2026-10-28T12:00:00Z", kind: "marca", term: "Curavino", sentiment: "positivo", summary: "Lançamento bem recebido", relevant: true, status: "novo", calendar_item_id: null, created_at: "2026-10-28T12:00:00Z" }] });
    await show(<Clipping canManage initialTab="materias" />);
    expect(host.textContent).toContain("menções da marca em 7 dias");
    expect(host.textContent).toContain("+2 vs. semana anterior");
    expect(host.querySelector('h4 a[href="https://news/1"]')?.textContent).toContain("Curavino lança linha natural");
    expect(host.textContent).toContain("Positiva");
    expect(host.textContent).toContain("Virar pauta");
  });

  it("cliente lê as notícias sem termos nem ações", async () => {
    api.getClipping.mockResolvedValue({ week, settings: { saved: true, last_run_at: null },
      items: [{ id: "n1", url: "https://news/1", title: "Curavino lança linha natural", source: "Revista Adega", published_at: "2026-10-28T12:00:00Z", kind: "marca", term: "Curavino", sentiment: "positivo", summary: null, relevant: true, status: "novo", calendar_item_id: null, created_at: "2026-10-28T12:00:00Z" }] });
    await show(<Clipping initialTab="materias" />);
    expect(host.textContent).toContain("Curavino lança linha natural");
    for (const action of ["Virar pauta", "Arquivar", "Termos", "Atualizar agora"]) expect(host.textContent).not.toContain(action);
  });

  it("painel mostra alerta crítico, marca x concorrentes e relatório só para a agência", async () => {
    api.getClipping.mockResolvedValue({ items: [], week, settings: { brand_terms: ["Curavino"], competitor_terms: ["Evino"], exclude_terms: [], active: true, last_run_at: null, saved: true } });
    api.getClippingInsights.mockResolvedValue({ total: 3, analyzed: 3, sentiment: [{ key: "negativo", count: 2 }], themes: [{ key: "varejo", count: 2 }],
      sources: [{ key: "G1", count: 2 }], mentions: [{ key: "marca:Curavino", count: 2 }, { key: "concorrente:Evino", count: 1 }],
      timeline: [{ day: "2026-10-29", count: 1 }, { day: "2026-10-30", count: 2 }],
      critical: [{ id: "c1", title: "Recall de vinho", url: "https://g1/x", source: "G1", published_at: null, criticality: "critica", relevance: 90, sentiment: "negativo", risks: [] }] });
    await show(<Clipping canManage initialTab="materias" />);
    expect(host.textContent).toContain("1 matéria(s) crítica(s) aguardando revisão");
    expect(host.textContent).toContain("Evino (Concorrente)");
    expect(host.textContent).toContain("Gerar relatório");
    await act(async () => { root.render(<Clipping initialTab="materias" />); }); await act(async () => {});
    expect(host.textContent).not.toContain("Gerar relatório");
    expect(host.textContent).not.toContain("Exportar CSV");
  });

  it("cliente sem clipping ativo não vê convite para configurar", async () => {
    api.getClipping.mockResolvedValue({ items: [], week, settings: { saved: false, last_run_at: null } });
    await show(<Clipping initialTab="materias" />);
    expect(host.textContent).toContain("ainda não foi ativado pela Mugô");
    expect(host.textContent).not.toContain("Configure os termos");
  });
});

const tab = (label: string) => [...host.querySelectorAll<HTMLButtonElement>('[role="tab"]')].find((b) => b.textContent?.startsWith(label))!;

describe("Campanhas: texto das peças", () => {
  it("texto para copiar sai na ordem da plataforma", () => {
    expect(pieceText("google_ads", { titulos: ["T1", "T2"], descricoes: ["D1"] })).toBe("Títulos:\nT1\nT2\n\nDescrições:\nD1");
    expect(pieceText("email", { assunto: "A", preheader: "P", corpo: "C" })).toBe("Assunto: A\nPré-cabeçalho: P\n\nC");
  });

});

const opp = (id: string, extra: Record<string, unknown> = {}) => ({ id, matrix_id: "m1", platform: "instagram", pillar: "Produto", week: 1, weekday: 2,
  format: "reels", title: `Pauta ${id}`, hook: "Gancho", angle: null, caption_draft: "Legenda", rationale: null, guard: [], status: "sugerida",
  edited: false, position: 0, calendar_item_id: null, ...extra });
const matrix = (ops: ReturnType<typeof opp>[]) => ({ id: "m1", week_start: "2026-11-16", platforms: ["instagram", "tiktok"], pillars: [{ name: "Produto" }, { name: "Bastidores" }],
  focus: null, summary: "Mês do lançamento.", status: "ativa", created_at: "x", notes: [], opportunities: ops });
const byText = (text: string) => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent?.trim() === text)!;


describe("Social Media: Matriz de conteúdo", () => {
  it("cria matriz em branco sem IA e escreve diretamente em célula vazia", async () => {
    api.createMatrix.mockResolvedValue({ matrix: matrix([]) });
    api.addOpportunity.mockResolvedValue({ opportunity: opp("manual", { title: "Ideia manual", format: "carrossel" }) });
    await show(<Campaigns />);
    await act(async () => { byText("Nova matriz em branco").click(); });
    expect(api.createMatrix).toHaveBeenCalledWith({ manual: true });
    const field = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Escrever pauta: Carrossel em Instagram, Produto"]')!;
    expect(field).toBeTruthy();
    await act(async () => { Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(field, "Ideia manual"); field.dispatchEvent(new Event("input", { bubbles: true })); });
    await act(async () => { field.dispatchEvent(new FocusEvent("focusout", { bubbles: true })); });
    expect(api.addOpportunity).toHaveBeenCalledWith("m1", expect.objectContaining({ title: "Ideia manual", format: "carrossel", platform: "instagram", pillar: "Produto" }));
    expect(host.querySelector('[aria-label="Ideia manual"]')).not.toBeNull();
    expect(api.createOpportunityContent).not.toHaveBeenCalled();
  });

  it("layout da iAgência: Canal × Pilar × Formato, com data sugerida no card", async () => {
    api.listMatrices.mockResolvedValue({ matrices: [matrix([])] });
    api.getMatrix.mockResolvedValue({ matrix: matrix([opp("a"), opp("b", { platform: "tiktok", format: "video", week: 3, pillar: "Bastidores" })]) });
    await show(<Campaigns />);
    expect(host.textContent).toContain("Matriz Tática de Conteúdo");
    expect(host.textContent).toContain("Mês do lançamento.");
    const heads = [...host.querySelectorAll(".matrixGrid thead th")].map((cell) => cell.textContent);
    expect(heads.slice(0, 2)).toEqual(["Canal", "Pilar"]);
    expect(heads.slice(2)).toEqual(["Carrossel", "Reels / Vídeo", "Stories", "Imagem única"]);
    expect(host.querySelector(".matrixCard .matrixDate")?.textContent).toMatch(/\d{2}\/\d{2}/); // data sugerida no card
    expect([...host.querySelectorAll(".tacticalGroup")].map((g) => g.querySelector(".tacticalChannel .studioChip")?.textContent)).toEqual(["Instagram", "TikTok"]);
    expect(host.querySelectorAll(".matrixCard").length).toBe(2);
    await act(async () => { tab("TikTok").click(); }); await act(async () => {});
    expect([...host.querySelectorAll(".matrixCard")].map((c) => c.getAttribute("aria-label"))).toEqual(["Pauta b"]);
  });

  it("exporta para o Calendário: um conteúdo, uma plataforma ou tudo, sem reenviar o que já foi", async () => {
    api.listMatrices.mockResolvedValue({ matrices: [matrix([])] });
    api.getMatrix.mockResolvedValue({ matrix: matrix([opp("a"), opp("b", { platform: "tiktok", format: "video" }), opp("c", { status: "exportada", calendar_item_id: "i1" }), opp("d", { status: "descartada" })]) });
    api.matrixToCalendar.mockResolvedValue({ created: 1, already: 0, calendar_item_ids: ["i2"], matrix: matrix([opp("a", { status: "exportada", calendar_item_id: "i2" })]) });
    await show(<Campaigns />);
    const card = (id: string) => [...host.querySelectorAll(".matrixCard")].find((c) => c.getAttribute("aria-label") === `Pauta ${id}`)!;
    await act(async () => { card("a").querySelector<HTMLButtonElement>('button[title="Enviar ao Calendário"]')!.click(); }); await act(async () => {});
    expect(api.matrixToCalendar).toHaveBeenLastCalledWith("m1", ["a"]);
    expect(host.textContent).toContain("1 conteúdo(s) no Calendário como rascunho");
  });

  it("botão Enviar tudo manda só o que falta (nem exportada nem descartada)", async () => {
    api.listMatrices.mockResolvedValue({ matrices: [matrix([])] });
    api.getMatrix.mockResolvedValue({ matrix: matrix([opp("a"), opp("b", { platform: "tiktok", format: "video" }), opp("c", { status: "exportada", calendar_item_id: "i1" }), opp("d", { status: "descartada" })]) });
    api.matrixToCalendar.mockResolvedValue({ created: 2, already: 0, calendar_item_ids: ["i2", "i3"], matrix: matrix([]) });
    await show(<Campaigns />);
    await act(async()=>tab("TikTok").click());
    const all=byText("Enviar para o Calendário");
    expect(all.closest(".matrixWorkflowActions")).not.toBeNull();
    expect(host.querySelector(".matrixTop")?.textContent).not.toContain("ao Calendário");
    expect(all.disabled).toBe(false);
    await act(async () => { all.click(); }); await act(async () => {});
    expect(api.matrixToCalendar).toHaveBeenLastCalledWith("m1", ["a", "b"]);
    const perPlatform = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent?.startsWith("Enviar TikTok ao Calendário"));
    expect(perPlatform === undefined || perPlatform.textContent?.includes("(")).toBe(true);
  });

  it("gera diretamente com as premissas do Perfil, sem configuração intermediária", async () => {
    api.createMatrix.mockResolvedValue({ matrix: matrix([opp("a")]) });
    await show(<Campaigns />);
    await act(async () => { byText("Gerar com IA").click(); }); await act(async () => {});
    expect(api.createMatrix).toHaveBeenCalledWith({});  // sem período escolhido: 4 semanas, premissas do Perfil
    expect(host.textContent).not.toContain("Semana inicial (segunda)");
    expect(host.querySelector(".matrixStats")?.textContent).toContain("2 pilares");
    expect(host.querySelector(".matrixStats")?.textContent).toContain("1 oportunidades");
    expect(host.querySelectorAll(".matrixCard").length).toBe(1);
  });

  it("usa período editável e briefing existente como insumo da geração", async () => {
    briefsApi.listBriefs.mockResolvedValue({ briefs: [{ id: "b1", status: "pronto", request: "Natal", created_at: "x", created_side: "mugo",
      brief: { title: "Campanha de Natal", summary: "Promoção após dia 25; não falar de férias" } }], team: true, destinations: {}, roles: {} });
    api.createMatrix.mockResolvedValue({ matrix: matrix([opp("a")]) });
    await show(<Campaigns />);
    const mode = host.querySelector<HTMLSelectElement>('select[aria-label="Briefing da matriz"]')!;
    await act(async () => { mode.value = "existing"; mode.dispatchEvent(new Event("change", { bubbles: true })); });
    const brief = [...host.querySelectorAll<HTMLSelectElement>("select")].find((select) => [...select.options].some((option) => option.textContent === "Campanha de Natal"))!;
    const start = host.querySelector<HTMLInputElement>('input[aria-label="Início do período da nova matriz"]')!;
    await act(async () => { brief.value = "b1"; brief.dispatchEvent(new Event("change", { bubbles: true }));
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(start, "2026-12-07"); start.dispatchEvent(new Event("input", { bubbles: true })); });
    await act(async () => { byText("Gerar com IA").click(); }); await act(async () => {});
    expect(api.createMatrix).toHaveBeenCalledWith({ start: "2026-12-07", brief_id: "b1" });
  });

  it("informa a quantidade faltante e complementa sem substituir a matriz", async () => {
    const partial = { ...matrix([opp("a"), opp("b")]), target_count: 4, generated_count: 2, missing_count: 2 };
    const completed = { ...partial, generated_count: 4, missing_count: 0, opportunities: [opp("a"), opp("b"), opp("c"), opp("d")] };
    api.listMatrices.mockResolvedValue({ matrices: [partial] }); api.getMatrix.mockResolvedValue({ matrix: partial });
    api.completeMatrix.mockResolvedValue({ matrix: completed });
    await show(<Campaigns />);
    expect(host.textContent).toContain("Foram criadas 2 de 4 pautas. Faltam 2");
    await act(async () => { byText("Gerar somente as 2 restantes").click(); }); await act(async () => {});
    expect(api.completeMatrix).toHaveBeenCalledWith("m1");
    expect(host.querySelectorAll(".matrixCard").length).toBe(4);
  });

  it("envia a matriz inteira pelo único botão abaixo da grade", async () => {
    const draft={...matrix([opp("a")]),approval_status:"rascunho",approval_version:0};
    const review={...draft,approval_status:"em_revisao",approval_version:1};
    api.listMatrices.mockResolvedValue({matrices:[draft]});api.getMatrix.mockResolvedValue({matrix:draft});
    api.submitMatrixApproval.mockResolvedValue({matrix:review});
    await show(<Campaigns/>);
    const button=byText("Aprovação Interna");
    expect(button.closest(".matrixWorkflowActions")).not.toBeNull();
    expect(host.querySelector(".tacticalMatrix")!.compareDocumentPosition(button)&Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(byText("Abrir Calendário")).toBeUndefined();
    expect(byText("Arquivar matriz")).toBeUndefined();
    await act(async()=>button.click());
    expect(api.submitMatrixApproval).toHaveBeenCalledWith("m1");
    expect(host.textContent).toContain("Em aprovação interna");
    expect(byText("Aprovar matriz")).toBeUndefined();
    expect(api.decideMatrixApproval).not.toHaveBeenCalled();
  });

  it("descarta e envia pauta individual ao Calendário sem reexportar", async () => {
    api.listMatrices.mockResolvedValue({ matrices: [matrix([])] });
    api.getMatrix.mockResolvedValue({ matrix: matrix([opp("a"), opp("b"), opp("c", { status: "exportada", calendar_item_id: "i1" })]) });
    api.updateOpportunity.mockImplementation(async (_m: string, id: string, patch: { status: string }) => ({ opportunity: opp(id, { status: patch.status }) }));
    api.matrixToCalendar.mockResolvedValue({ created: 1, already: 0, calendar_item_ids: ["i2"],
      matrix: matrix([opp("a", { status: "exportada", calendar_item_id: "i2" }), opp("b", { status: "descartada" }), opp("c", { status: "exportada", calendar_item_id: "i1" })]) });
    await show(<Campaigns />);
    const card = (id: string) => [...host.querySelectorAll(".matrixCard")].find((c) => c.getAttribute("aria-label") === `Pauta ${id}`)!;
    expect(card("c").textContent).toContain("No Calendário");
    expect(card("a").querySelector('input[type="checkbox"]')).toBeNull();
    expect(host.querySelector(".matrixBar")).toBeNull();
    const discard = [...card("b").querySelectorAll("button")].find((b) => b.textContent === "Descartar")!;
    await act(async () => { discard.click(); });
    expect(card("b")).toBeUndefined();
    await act(async () => { card("a").querySelector<HTMLButtonElement>('button[title="Enviar ao Calendário"]')!.click(); });
    expect(api.matrixToCalendar).toHaveBeenCalledWith("m1", ["a"]);
    expect(host.textContent).toContain("1 conteúdo(s) no Calendário como rascunho");
  });

  it("adiciona pauta na própria célula e descarta sem excluir dados",async()=>{
    api.listMatrices.mockResolvedValue({matrices:[matrix([])]});
    api.getMatrix.mockResolvedValue({matrix:matrix([opp("a"),opp("x",{status:"exportada",calendar_item_id:"item-x"})])});
    api.addOpportunity.mockResolvedValue({opportunity:opp("new-id",{title:"Pauta adicionada",edited:true})});
    api.updateOpportunity.mockResolvedValue({opportunity:opp("new-id",{title:"Pauta adicionada",status:"descartada"})});
    await show(<Campaigns/>);
    await act(async()=>host.querySelector<HTMLButtonElement>('.matrixCellAdd[aria-label*="Reels / Vídeo em Instagram"]')!.click());
    const title=host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Escrever pauta: Reels / Vídeo em Instagram, Produto"]')!;
    await act(async()=>{Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,"value")!.set!.call(title,"Pauta adicionada");title.dispatchEvent(new Event("input",{bubbles:true}));});
    await act(async()=>title.dispatchEvent(new FocusEvent("focusout",{bubbles:true})));
    expect(api.addOpportunity).toHaveBeenCalledWith("m1",expect.objectContaining({title:"Pauta adicionada",platform:"instagram",format:"reels",week:1}));
    expect(host.querySelector('[role="dialog"]')).toBeNull();
    const createdCard=host.querySelector('[aria-label="Pauta adicionada"]')!;
    await act(async()=>[...createdCard.querySelectorAll("button")].find(b=>b.textContent==="Descartar")!.click());
    expect(api.updateOpportunity).toHaveBeenCalledWith("m1","new-id",{status:"descartada"});
    expect(api.deleteOpportunity).not.toHaveBeenCalled();
  });

  it("nova pauta oferece uma linha editável abaixo da matriz, sem abrir modal",async()=>{
    api.listMatrices.mockResolvedValue({matrices:[matrix([])]});
    api.getMatrix.mockResolvedValue({matrix:matrix([opp("a")])});
    api.addOpportunity.mockResolvedValue({opportunity:opp("b",{title:"Tema da linha"})});
    await show(<Campaigns/>);
    await act(async()=>byText("+ Nova pauta").click());
    const form=host.querySelector(".matrixInlineNew")!;
    expect(form.querySelectorAll("select")).toHaveLength(3);
    const title=form.querySelector<HTMLInputElement>('input[required]')!;
    await act(async()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value")!.set!.call(title,"Tema da linha");title.dispatchEvent(new Event("input",{bubbles:true}));});
    await act(async()=>byText("Adicionar").click());
    expect(api.addOpportunity).toHaveBeenCalledWith("m1",expect.objectContaining({title:"Tema da linha",platform:"instagram",pillar:"Produto"}));
    expect(host.querySelector(".matrixInlineNew")).toBeNull();
    expect(host.querySelector('[role="dialog"]')).toBeNull();
  });

  it("edita data diretamente e arrasta a pauta inteira, sem menu",async()=>{
    api.listMatrices.mockResolvedValue({matrices:[matrix([])]});
    api.getMatrix.mockResolvedValue({matrix:matrix([opp("a")])});
    api.updateOpportunity.mockImplementation(async(_m:string,_id:string,patch:object)=>({opportunity:opp("a",patch)}));
    await show(<Campaigns/>);
    const date=host.querySelector<HTMLInputElement>('input[aria-label="Data da pauta Pauta a"]')!;
    await act(async()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value")!.set!.call(date,"2026-11-20");date.dispatchEvent(new Event("input",{bubbles:true}));date.dispatchEvent(new Event("change",{bubbles:true}));});
    expect(api.updateOpportunity).toHaveBeenCalledWith("m1","a",{week:1,weekday:4});
    const card=host.querySelector<HTMLElement>('[data-matrix-pauta="a"]')!;
    expect(card.draggable).toBe(true);
    const handle=card.querySelector<HTMLElement>(".matrixDragHandle")!;
    await act(async()=>handle.click());
    expect(card.querySelector("select")).toBeNull();
    const target=host.querySelector<HTMLElement>('[data-matrix-cell="m1:instagram:Bastidores:imagem"]')!;
    const transfer={setData:vi.fn(),effectAllowed:"",dropEffect:""};
    const ev=(name:string)=>{const e=new Event(name,{bubbles:true,cancelable:true});Object.defineProperty(e,"dataTransfer",{value:transfer});return e;};
    await act(async()=>card.dispatchEvent(ev("dragstart")));
    await act(async()=>target.dispatchEvent(ev("dragover")));
    expect(target.classList.contains("matrixDropTarget")).toBe(true);
    await act(async()=>target.dispatchEvent(ev("drop")));
    expect(target.classList.contains("matrixDropTarget")).toBe(false);
    expect(api.updateOpportunity).toHaveBeenCalledWith("m1","a",{platform:"instagram",pillar:"Bastidores",format:"imagem"});
    expect(target.querySelector('[aria-label="Pauta a"]')).not.toBeNull();
  });

  it("cancela arraste e ignora destino indisponível sem modificar a pauta",async()=>{
    api.listMatrices.mockResolvedValue({matrices:[matrix([])]});
    api.getMatrix.mockResolvedValue({matrix:matrix([opp("a"),opp("x",{status:"exportada",calendar_item_id:"i1"})])});
    await show(<Campaigns/>);
    const card=host.querySelector<HTMLElement>('[data-matrix-pauta="a"]')!;
    expect(host.querySelector<HTMLElement>('[data-matrix-pauta="x"]')!.draggable).toBe(true);
    const target=host.querySelector<HTMLElement>('[data-matrix-cell="m1:instagram:Bastidores:imagem"]')!;
    const transfer={setData:vi.fn(),effectAllowed:"",dropEffect:""};
    const ev=(name:string)=>{const e=new Event(name,{bubbles:true,cancelable:true});Object.defineProperty(e,"dataTransfer",{value:transfer});return e;};
    await act(async()=>card.dispatchEvent(ev("dragstart")));
    await act(async()=>target.dispatchEvent(ev("dragover")));
    expect(target.classList.contains("matrixDropTarget")).toBe(true);
    await act(async()=>card.dispatchEvent(ev("dragend")));
    expect(host.querySelector(".matrixDropTarget")).toBeNull();
    expect(card.classList.contains("is-dragging")).toBe(false);
    await act(async()=>target.dispatchEvent(ev("drop")));
    expect(api.updateOpportunity).not.toHaveBeenCalled();
    await act(async()=>card.querySelector("textarea")!.dispatchEvent(ev("dragstart")));
    expect(card.classList.contains("is-dragging")).toBe(false);
  });

  it("mantém ambos os botões visíveis durante revisão e explica quando não há pautas pendentes",async()=>{
    const review={...matrix([opp("a")]),approval_status:"em_revisao",approval_version:1};
    api.listMatrices.mockResolvedValue({matrices:[review]});api.getMatrix.mockResolvedValue({matrix:review});
    api.matrixToCalendar.mockResolvedValue({created:1,already:0,matrix:{...review,opportunities:[opp("a",{status:"exportada",calendar_item_id:"i1"})]}});
    await show(<Campaigns/>);
    expect(byText("Aprovação Interna").disabled).toBe(true);
    expect(byText("Enviar para o Calendário").disabled).toBe(false);
    await act(async()=>byText("Enviar para o Calendário").click());
    expect(api.matrixToCalendar).toHaveBeenCalledWith("m1",["a"]);
    expect(byText("Enviar para o Calendário").disabled).toBe(true);
    expect(host.textContent).toContain("Não há pautas novas ou alteradas para enviar ao Calendário.");
  });

  it("copia somente o tema e remove produção e alertas da matriz, preservando os dados", async () => {
    const writeText=vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator,"clipboard",{configurable:true,value:{writeText}});
    const item=opp("a",{format:"carrossel",hook:"Gancho antigo",caption_draft:"Legenda antiga",script:"Roteiro antigo",visual_idea:"Arte antiga",guard:[{fix:"Oferta não confirmada"}]});
    api.listMatrices.mockResolvedValue({matrices:[matrix([])]});
    api.getMatrix.mockResolvedValue({matrix:matrix([item])});
    await show(<Campaigns/>);
    const card=host.querySelector(".matrixCard")!;
    await act(async()=>card.querySelector<HTMLButtonElement>('button[title="Copiar"]')!.click());
    expect(writeText).toHaveBeenCalledWith("Pauta a");
    expect(card.textContent).not.toContain("Oferta não confirmada");
    expect(card.textContent).not.toContain("Legenda, roteiro");
    expect(byText("Criar conteúdo")).toBeUndefined();
    expect(card.querySelector('button[title="Editar pauta"]')).toBeNull();
    expect(document.body.textContent).not.toContain("Legenda antiga");
    expect(document.body.textContent).not.toContain("Criar o conteúdo com a IA");
    expect(api.createOpportunityContent).not.toHaveBeenCalled();
    expect(api.updateOpportunity).not.toHaveBeenCalled();
  });

  it("descarta uma pauta vinculada somente após confirmação e recupera sem reenviar",async()=>{
    const post=opp("a",{status:"exportada",calendar_item_id:"i1"});
    api.listMatrices.mockResolvedValue({matrices:[matrix([])]});
    api.getMatrix.mockResolvedValue({matrix:matrix([post])});
    api.updateOpportunity.mockResolvedValueOnce({opportunity:{...post,status:"descartada"}}).mockResolvedValueOnce({opportunity:post});
    await show(<Campaigns/>);
    const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
    try {
      await act(async()=>byText("Descartar").click());
      expect(api.updateOpportunity).toHaveBeenCalledWith("m1","a",{status:"descartada"});
      expect(host.querySelector(".matrixCard")).toBeNull();
      await act(async()=>host.querySelector<HTMLInputElement>(".tacticalDiscarded input")!.click());
      expect(host.querySelector(".matrixCard")?.textContent).toContain("No Calendário");
      await act(async()=>byText("Recuperar").click());
      expect(api.updateOpportunity).toHaveBeenCalledWith("m1","a",{status:"sugerida"});
      expect(byText("Enviar para o Calendário").disabled).toBe(true);
      expect(api.matrixToCalendar).not.toHaveBeenCalled();
      expect(api.deleteOpportunity).not.toHaveBeenCalled();
    }finally{confirm.mockRestore();}
  });

  it("sem permissão de alterar, só lê", async () => {
    api.listMatrices.mockResolvedValue({ matrices: [matrix([])] });
    api.getMatrix.mockResolvedValue({ matrix: matrix([opp("a")]) });
    await show(<Campaigns canManage={false} />);
    expect(byText("Gerar com IA")).toBeUndefined();
    expect(host.querySelector(".matrixBar")).toBeNull();
    expect(host.querySelector('.matrixCard input[type="checkbox"]')).toBeNull();
  });

  it("sem pilares no Perfil de Marca, avisa antes de gerar", async () => {
    studioApi.getBrandProfile.mockResolvedValue({ profile: { pillars: [], editorial_platforms: [] }, saved: true });
    await show(<Campaigns />);
    expect(host.textContent).toContain("Falta configurar pilares editoriais e plataformas");
    expect(byText("Gerar com IA").disabled).toBe(true);
  });

  it("edita pauta vinculada e reenvia somente a alteração ao mesmo post",async()=>{
    const post=opp("x",{status:"exportada",calendar_item_id:"item-x",calendar_pending_fields:[]});
    const edited={...post,title:"Tema novo",calendar_pending_fields:["title"]};
    api.listMatrices.mockResolvedValue({matrices:[matrix([])]});
    api.getMatrix.mockResolvedValue({matrix:matrix([post])});
    api.updateOpportunity.mockResolvedValue({opportunity:edited});
    api.matrixToCalendar.mockResolvedValue({created:0,already:1,updated:1,matrix:matrix([{...edited,calendar_pending_fields:[]}])});
    await show(<Campaigns/>);
    const card=host.querySelector('[aria-label="Pauta x"]')!;
    const editor=card.querySelector<HTMLTextAreaElement>("textarea")!;
    expect(editor).toBeTruthy();
    expect(card.querySelector('input[type="date"]')).not.toBeNull();
    expect(card.querySelector(".matrixDragHandle")).not.toBeNull();
    expect(card.textContent).toContain("No Calendário");
    expect(byText("Enviar para o Calendário").disabled).toBe(true);
    await act(async()=>{Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,"value")!.set!.call(editor,"Tema novo");editor.dispatchEvent(new Event("input",{bubbles:true}));});
    await act(async()=>editor.dispatchEvent(new FocusEvent("focusout",{bubbles:true})));
    expect(api.updateOpportunity).toHaveBeenCalledWith("m1","x",{title:"Tema novo"});
    expect(byText("Enviar para o Calendário").disabled).toBe(false);
    await act(async()=>byText("Enviar para o Calendário").click());
    expect(api.matrixToCalendar).toHaveBeenCalledWith("m1",["x"]);
    expect(byText("Enviar para o Calendário").disabled).toBe(true);
    expect(host.textContent).toContain("1 pauta(s) atualizada(s)");
  });

  it("salva a edição direta de uma célula sem alterar a geração", async () => {
    api.listMatrices.mockResolvedValue({ matrices: [matrix([])] });
    api.getMatrix.mockResolvedValue({ matrix: matrix([opp("a")]) });
    api.updateOpportunity.mockResolvedValue({ opportunity: opp("a", { title: "Pauta ajustada", edited: true }) });
    await show(<Campaigns />);
    const editor = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Editar texto da pauta Pauta a"]')!;
    await act(async () => { Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(editor, "Pauta ajustada"); editor.dispatchEvent(new Event("input", { bubbles: true })); });
    await act(async () => { editor.dispatchEvent(new FocusEvent("focusout", { bubbles: true })); }); await act(async () => {});
    expect(api.updateOpportunity).toHaveBeenCalledWith("m1", "a", { title: "Pauta ajustada" });
  });
});

describe("Social Media unificado", () => {
  it("mostra Matriz e Calendário na mesma página, sem o Planejador de Conteúdo", async () => {
    await show(<Campaigns />);
    expect(host.querySelector("#social-matriz")).not.toBeNull();
    expect(host.querySelector("#social-criacao")).toBeNull();
    expect(host.querySelector("#social-calendario")).not.toBeNull();
    expect(host.textContent).not.toContain("Planejador de Conteúdo");
    expect(studioApi.strategyChat).not.toHaveBeenCalled();
  });

  it("usuário com somente Calendário não recebe acesso às seções de Matriz ou Planejador", async () => {
    await show(<Campaigns canViewSocial={false} canViewCalendar canManageCalendar={false} initialTab="calendario" />);
    expect(host.querySelector("#social-matriz")).toBeNull();
    expect(host.querySelector("#social-criacao")).toBeNull();
    expect(host.querySelector("#social-calendario")).not.toBeNull();
    expect(host.textContent).toContain("Calendário incorporado");
  });

  it("links legados posicionam a página na seção correspondente", async () => {
    window.history.replaceState({}, "", "/social-media?aba=criacao");
    await show(<Campaigns />);
    expect(scrollTargets).toContain("social-matriz"); // o Planejador saiu: link antigo cai na Matriz
    await act(async () => root.unmount());
    root = createRoot(host);
    scrollTargets = [];
    window.history.replaceState({}, "", "/calendario");
    await show(<Campaigns />);
    expect(scrollTargets).toContain("social-calendario");
  });

});

const doc = { id: "d1", title: "Legenda Oud", kind: "legenda", status: "rascunho", calendar_item_id: null, updated_at: "2026-11-09T20:00:00Z",
  created_at: "2026-11-09T20:00:00Z", content_html: "<p>Texto inicial</p>", content_text: "Texto inicial" };

describe("Redação (página própria, editor de texto)", () => {
  it("abre na Redação, lista os documentos e abre o editor estilo Word", async () => {
    api.listDocuments.mockResolvedValue({ documents: [{ ...doc, excerpt: "Texto inicial" }] });
    api.getDocument.mockResolvedValue({ document: doc });
    await show(<RedacaoPage />);
    expect(host.querySelector("h1")?.textContent || host.textContent).toContain("Redação");
    const item = [...host.querySelectorAll<HTMLButtonElement>(".redacaoList li button")][0];
    expect(item.textContent).toContain("Legenda Oud");
    await act(async () => { item.click(); }); await act(async () => {});
    expect((host.querySelector(".redacaoTitle") as HTMLInputElement).value).toBe("Legenda Oud");
    expect(host.querySelector(".redacaoEditor")?.textContent).toContain("Texto inicial");
    expect(host.querySelector('[role="toolbar"][aria-label="Formatação"]')).not.toBeNull();
    expect(host.querySelector('button[aria-label="Negrito (Ctrl+B)"]')).not.toBeNull();
  });

  it("cria documento novo", async () => {
    api.createDocument.mockResolvedValue({ document: { ...doc, id: "d2", title: "Sem título", content_html: "", content_text: "" } });
    await show(<RedacaoPage />);
    await act(async () => { byText("+ Novo documento").click(); }); await act(async () => {});
    expect(api.createDocument).toHaveBeenCalledWith({ title: "Sem título", kind: "livre" });
    expect(host.querySelector(".redacaoEditor")).not.toBeNull();
  });

  it("salva sozinho alguns instantes depois de editar o título", async () => {
    vi.useFakeTimers();
    try {
      api.listDocuments.mockResolvedValue({ documents: [doc] });
      api.getDocument.mockResolvedValue({ document: doc });
      api.saveDocument.mockResolvedValue({ document: { ...doc, title: "Novo título" } });
      await show(<RedacaoPage />);
      await act(async () => { host.querySelector<HTMLButtonElement>(".redacaoList li button")!.click(); }); await act(async () => {});
      const input = host.querySelector<HTMLInputElement>(".redacaoTitle")!;
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
      await act(async () => { setter.call(input, "Novo título"); input.dispatchEvent(new Event("input", { bubbles: true })); });
      expect(api.saveDocument).not.toHaveBeenCalled();
      await act(async () => { vi.advanceTimersByTime(1300); }); await act(async () => {});
      expect(api.saveDocument).toHaveBeenCalledWith("d1", { title: "Novo título" });
    } finally { vi.useRealTimers(); }
  });

  it("IA da marca escreve e o texto entra no documento", async () => {
    api.listDocuments.mockResolvedValue({ documents: [doc] });
    api.getDocument.mockResolvedValue({ document: doc });
    api.documentAI.mockResolvedValue({ action: "escrever", text: "Primeiro parágrafo.\n\nSegundo parágrafo.", titles: [], flags: [], guard: [] });
    await show(<RedacaoPage />);
    await act(async () => { host.querySelector<HTMLButtonElement>(".redacaoList li button")!.click(); }); await act(async () => {});
    const ask = host.querySelector<HTMLTextAreaElement>(".redacaoAI textarea")!;
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!;
    await act(async () => { setter.call(ask, "legenda curta"); ask.dispatchEvent(new Event("input", { bubbles: true })); });
    await act(async () => { byText("Escrever").click(); }); await act(async () => {});
    expect(api.documentAI.mock.calls[0][0]).toMatchObject({ action: "escrever", kind: "legenda", instruction: "legenda curta" });
    expect(host.querySelector(".redacaoAIText")?.textContent).toContain("Segundo parágrafo.");
    await act(async () => { byText("Inserir no texto").click(); }); await act(async () => {});
    expect(host.querySelector(".redacaoEditor")?.textContent).toContain("Primeiro parágrafo.");
  });

  it("esconde a IA e libera a coluna central sem desmontar o editor", async () => {
    api.listDocuments.mockResolvedValue({ documents: [doc] });
    api.getDocument.mockResolvedValue({ document: doc });
    await show(<RedacaoPage />);
    await act(async () => { host.querySelector<HTMLButtonElement>(".redacaoList li button")!.click(); }); await act(async () => {});
    expect(host.querySelector(".redacaoBody")?.classList.contains("has-ai")).toBe(true);
    await act(async () => { byText("Esconder IA").click(); });
    expect(host.querySelector(".redacaoBody")?.classList.contains("has-ai")).toBe(false);
    expect(host.querySelector(".redacaoEditor")).not.toBeNull();
  });

  it("sem permissão de alterar, não cria nem usa a IA", async () => {
    api.listDocuments.mockResolvedValue({ documents: [doc] });
    api.getDocument.mockResolvedValue({ document: doc });
    await show(<RedacaoPage canManage={false} />);
    expect(byText("+ Novo documento")).toBeUndefined();
    await act(async () => { host.querySelector<HTMLButtonElement>(".redacaoList li button")!.click(); }); await act(async () => {});
    expect(host.querySelector(".redacaoAI")).toBeNull();
    expect(host.querySelector('[role="toolbar"]')).toBeNull();
  });
});

describe("Matriz relê o Perfil da marca salvo em outra aba", () => {
  it("destrava Gerar com IA assim que as plataformas são salvas, sem recarregar a página", async () => {
    studioApi.getBrandProfile.mockResolvedValue({ profile: { pillars: [{ name: "Produto", weight: 60, description: "" }], editorial_platforms: [] }, saved: true });
    await show(<Campaigns />);
    const generate = () => [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent?.trim() === "Gerar com IA")!;
    expect(host.textContent).toContain("Falta configurar plataformas");
    expect(generate().disabled).toBe(true);
    await act(async () => {
      window.dispatchEvent(new CustomEvent("mugo:brand-profile-saved", { detail: { pillars: [{ name: "Produto", weight: 60, description: "" }], editorial_platforms: ["instagram", "tiktok"] } }));
    });
    expect(host.textContent).not.toContain("Falta configurar plataformas");
    expect(generate().disabled).toBe(false);
  });
});

it("navega entre meses e mantém matrizes já arquivadas consultáveis", async()=>{
  const active=matrix([opp("a")]);
  const archived={...active,status:"arquivada"};
  api.listMatrices.mockResolvedValueOnce({matrices:[active]}).mockResolvedValue({matrices:[archived]});
  api.getMatrix.mockResolvedValueOnce({matrix:active}).mockResolvedValue({matrix:archived});
  await show(<Campaigns/>);
  const prev=host.querySelector<HTMLButtonElement>('button[aria-label="Mês anterior da matriz"]')!;
  const initial=api.listMatrices.mock.calls[0][0].month;
  const d=new Date(Number(initial.slice(0,4)),Number(initial.slice(5))-2,1);
  const target=d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0");
  await act(async()=>prev.click());
  expect(api.listMatrices).toHaveBeenLastCalledWith({month:target,includeArchived:true});
  expect(host.textContent).toContain("Matriz arquivada");
  expect(host.querySelectorAll(".matrixCard")).toHaveLength(1);
  expect(byText("Arquivar matriz")).toBeUndefined();
  expect(api.archiveMatrix).not.toHaveBeenCalled();
});
