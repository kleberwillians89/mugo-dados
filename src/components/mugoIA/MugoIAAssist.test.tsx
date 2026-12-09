// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ askMugoIA: vi.fn(), createFromMugoIA: vi.fn(), getMugoIAForScreen: vi.fn() }));
vi.mock("../../app/studio", async (original) => ({ ...(await original<typeof import("../../app/studio")>()), ...api }));
import { readFileSync } from "node:fs";
import type { AppRoute } from "../../app/routes";
import PageHeader from "../data/PageHeader";
import { MugoIAInline } from "./MugoIAAssist";
import { ASSIST_SCREENS, MugoIAAssistContext, assistScreen } from "./assist";
import { usePublishOpenItem } from "./openItem";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement; let root: Root;
beforeEach(() => { api.getMugoIAForScreen.mockResolvedValue({ messages: [], has_more: false }); host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(() => { act(() => root.unmount()); host.remove(); document.body.innerHTML = ""; vi.clearAllMocks(); });
const click = async (label: string) => act(async () => {
  [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent?.includes(label))!.click();
});

describe("Mugô IA nas telas de criação", () => {
  it("aparece no cabeçalho do Briefing e pergunta com o foco da tela", async () => {
    api.askMugoIA.mockResolvedValue({ ok: true, id: "m1", answer: "Aqui está o briefing.", on_topic: true, sources: ["Pesquisa de mercado na web"],
      new_facts: [], follow_ups: [], coverage: { read: [], gaps: [] },
      acao: { tipo: "briefing", status: "proposta", titulo: "BF", pedido: "Briefing da Black Friday" } });
    await act(async () => root.render(<MugoIAAssistContext.Provider value={{ screen: "briefing", canCreate: true }}>
      <PageHeader title="Briefing" /></MugoIAAssistContext.Provider>));
    expect(host.querySelector('[data-testid="mia-assist"]')).not.toBeNull();
    await click("Pedir à Mugô IA");
    expect(document.body.textContent).toContain("Mugô IA · Briefing");
    await click("Monta o briefing da próxima campanha");
    expect(api.askMugoIA).toHaveBeenCalledWith("Monta o briefing da próxima campanha da marca", "briefing", { conversationId: undefined, item: null }, expect.any(Function));
    expect(document.body.textContent).toContain("Aqui está o briefing.");
    expect(document.body.textContent).toContain("Criar briefing");  // a proposta vira rascunho daqui mesmo
    expect(document.body.textContent).toContain("Copiar texto");
  });

  it("no WhatsApp a Mugô IA cria o modelo para aprovar na Meta", async () => {
    await act(async () => root.render(<MugoIAAssistContext.Provider value={{ screen: "whatsapp", canCreate: true }}>
      <PageHeader title="WhatsApp" /></MugoIAAssistContext.Provider>));
    await click("Criar mensagem com a Mugô IA");
    expect(document.body.textContent).toContain("Mugô IA · WhatsApp");
    expect(document.body.textContent).toContain("modelo de WhatsApp para aprovar na Meta");
  });

  it("sem permissão não aparece nem cria espaço vazio", async () => {
    await act(async () => root.render(<PageHeader title="Dashboard" />));
    expect(host.querySelector('[data-testid="mia-assist"]')).toBeNull();
    expect(host.querySelector(".ds-pageHeaderAside")).toBeNull();
  });

  it("está em todas as telas do MUGOVERSO, menos na própria Mugô IA", () => {
    const routes = readFileSync("src/app/routes.ts", "utf8").split("export type AppRoute =")[1].split(";")[0].match(/"([a-z_]+)"/g)!.map((r) => r.slice(1, -1) as AppRoute);
    const without = routes.filter((r) => !ASSIST_SCREENS[assistScreen(r)]);
    expect(without.sort()).toEqual(["mugo_ia", "not_found"]);
  });

  it("no Planejamento conversa sobre o plano aberto e troca de conversa ao trocar de plano", async () => {
    const answer = { ok: true, id: "m1", answer: "Falta a verba.", on_topic: true, sources: [], new_facts: [], follow_ups: [], coverage: { read: [], gaps: [] }, item: { title: "Verão" } };
    api.askMugoIA.mockResolvedValue(answer);
    function Page({ id }: { id: string | null }) { usePublishOpenItem("planejamento", id, id ? `Plano ${id}` : null); return <PageHeader title="Planejamento" />; }
    const show = async (id: string | null) => act(async () => root.render(<MugoIAAssistContext.Provider value={{ screen: "planning", canCreate: true }}><Page id={id} /></MugoIAAssistContext.Provider>));
    await show("p1");
    await click("Pedir à Mugô IA");
    expect(api.getMugoIAForScreen).toHaveBeenLastCalledWith("planning", { type: "planejamento", id: "p1" });
    expect(document.body.textContent).toContain("Falando sobre: Plano p1");
    await click("O que podemos melhorar");
    expect(api.askMugoIA.mock.calls[0][2]).toEqual({ conversationId: undefined, item: { type: "planejamento", id: "p1" } });
    await show("p2");
    expect(document.body.textContent).not.toContain("Falta a verba.");
    await click("Pedir à Mugô IA");
    expect(api.getMugoIAForScreen).toHaveBeenLastCalledWith("planning", { type: "planejamento", id: "p2" });
    await show(null);
    await click("Pedir à Mugô IA");
    expect(api.getMugoIAForScreen).toHaveBeenLastCalledWith("planning", null);
  });

  it("retoma a conversa da tela e nova conversa usa outro id", async () => {
    api.getMugoIAForScreen.mockResolvedValue({ messages: [{ id: "1", role: "user", content: "Oi de ontem" }, { id: "2", role: "assistant", content: "Olá de ontem" }], has_more: false });
    api.askMugoIA.mockResolvedValue({ ok: true, id: "m", answer: "Novo", sources: [], new_facts: [], follow_ups: [], on_topic: true, coverage: { read: [], gaps: [] } });
    await act(async () => root.render(<MugoIAAssistContext.Provider value={{ screen: "goals", canCreate: true }}><PageHeader title="Metas" /></MugoIAAssistContext.Provider>));
    await click("Pedir à Mugô IA");
    expect(document.body.textContent).toContain("Olá de ontem");
    await click("Nova conversa");
    expect(document.body.textContent).not.toContain("Olá de ontem");
    await click("Vamos bater a meta");
    expect(api.askMugoIA.mock.calls[0][2].conversationId).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("ao lado do plano já vem aberta, e o botão leva até ela em vez de abrir outra", async () => {
    function Page() { usePublishOpenItem("briefing", "b1", "Verão"); return <><PageHeader title="Briefing" /><MugoIAInline /></>; }
    await act(async () => root.render(<MugoIAAssistContext.Provider value={{ screen: "briefing", canCreate: true }}><Page /></MugoIAAssistContext.Provider>));
    expect(host.querySelector(".miaInline")?.textContent).toContain("Sobre: Verão");
    expect(host.textContent).toContain("O que falta para o time executar?");
    expect(api.askMugoIA).not.toHaveBeenCalled();
    await click("Pedir à Mugô IA");
    expect(document.querySelector(".miaDockPanel")).toBeNull();
    expect((document.activeElement as HTMLElement).dataset.miaInput).toBe("");
  });

  it("o painel lateral abre sem travar a tela e fecha", async () => {
    await act(async () => root.render(<MugoIAAssistContext.Provider value={{ screen: "goals", canCreate: true }}><PageHeader title="Metas" /></MugoIAAssistContext.Provider>));
    await click("Pedir à Mugô IA");
    expect(document.querySelector(".miaDockPanel")?.getAttribute("aria-modal")).toBeNull();
    await act(async () => document.querySelector<HTMLButtonElement>('[aria-label="Fechar a Mugô IA"]')!.click());
    expect(document.querySelector(".miaDockPanel")).toBeNull();
    expect(document.documentElement.classList.contains("is-mia-docked")).toBe(false);
  });
});
