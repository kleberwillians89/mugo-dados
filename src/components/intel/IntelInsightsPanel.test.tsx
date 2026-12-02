// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ getInsights: vi.fn(), generateInsights: vi.fn(), recommendationToDraft: vi.fn() }));
vi.mock("../../app/intelModules", async (orig) => ({ ...(await orig<typeof import("../../app/intelModules")>()), ...api }));

import IntelInsightsPanel from "./IntelInsightsPanel";
import type { IntelInsight } from "../../app/intelModules";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

const insight = (): IntelInsight => ({
  id: "i1", client_id: "roove", module: "midia_on", summary: "Concorrência forte em prova social.", search_status: "ok", created_at: "2026-12-02T21:00:00Z",
  sources: [{ n: 1, title: "Alo lança campanha", url: "https://news.com/alo", source_name: "News", author: "Ana", published_at: "2026-12-01T10:00:00Z", collected_at: "2026-12-02T21:00:00Z", provider: "tavily" }],
  recommendations: [{ title: "Prova social em vídeo", kind: "criativo", description: "Depoimentos curtos.", why: "Concorrente cresce com isso.", action: "Testar 2 criativos.", sources: [1], evidence: "fontes externas" }],
});

async function mount(props: Partial<Parameters<typeof IntelInsightsPanel>[0]> = {}) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => { createRoot(host).render(<IntelInsightsPanel module="midia_on" title="Inteligência" description="d" canGenerate {...props} />); });
  await flush();
  return host;
}

describe("IntelInsightsPanel", () => {
  beforeEach(() => { vi.resetAllMocks(); document.body.innerHTML = ""; });

  it("abre com a última recomendação guardada (sem nova pesquisa) e mostra fontes numeradas", async () => {
    api.getInsights.mockResolvedValue({ items: [insight()] });
    const host = await mount();
    expect(api.generateInsights).not.toHaveBeenCalled();
    const text = host.textContent || "";
    for (const piece of ["Prova social em vídeo", "Por quê", "Ação", "Fontes pesquisadas (1)", "Ana"]) expect(text).toContain(piece);
    expect(host.querySelector(".intelRecSources a")?.getAttribute("href")).toBe("https://news.com/alo");
  });

  it("transforma em rascunho e avisa para revisar", async () => {
    api.getInsights.mockResolvedValue({ items: [insight()] });
    api.recommendationToDraft.mockResolvedValue({ kind: "briefing", id: "b1", already: false });
    const host = await mount();
    const button = [...host.querySelectorAll("button")].find((b) => b.textContent === "Criar briefing (rascunho)")!;
    await act(async () => { button.click(); }); await flush();
    expect(api.recommendationToDraft).toHaveBeenCalledWith("i1", 0);
    expect(host.textContent).toContain("Virou briefing");
    expect(host.textContent).toContain("revise antes de usar");
  });

  it("prospecção pede segmento e cidade; sem permissão não mostra ações", async () => {
    api.getInsights.mockResolvedValue({ items: [] });
    api.generateInsights.mockResolvedValue({ ...insight(), module: "prospeccao", recommendations: [] });
    const host = await mount({ module: "prospeccao", askTarget: true });
    expect(host.textContent).toContain("Nenhum contato pessoal é coletado");
    const viewer = await mount({ canGenerate: false });
    expect([...viewer.querySelectorAll("button")].length).toBe(0);
  });

  it("mostra evento com a cidade, data a confirmar e fonte, sem pesquisar ao abrir", async () => {
    const saved = insight();
    saved.module = "eventos";
    saved.recommendations = [{ ...saved.recommendations[0], kind: "evento", title: "Feira de corrida", event_date: "data a confirmar", location: "Campinas" }];
    api.getInsights.mockResolvedValue({ items: [saved] });
    const host = await mount({ module: "eventos", askCity: true });
    expect(api.getInsights).toHaveBeenCalledWith("eventos");
    expect(api.generateInsights).not.toHaveBeenCalled();
    expect(host.textContent).toContain("data a confirmar · Campinas");
    expect(host.textContent).toContain("Mandar ao Calendário (rascunho)");
    expect(host.querySelector(".intelRecSources a")?.getAttribute("href")).toBe("https://news.com/alo");
  });

  it("oferece pauta em rascunho no Radar Cultural com fonte numerada", async () => {
    const saved = insight();
    saved.module = "radar_cultural";
    saved.recommendations = [{ ...saved.recommendations[0], kind: "pauta", hook: "Uma tendência, uma pauta" }];
    api.getInsights.mockResolvedValue({ items: [saved] });
    const host = await mount({ module: "radar_cultural" });
    expect(api.getInsights).toHaveBeenCalledWith("radar_cultural");
    expect(api.generateInsights).not.toHaveBeenCalled();
    expect(host.textContent).toContain("Uma tendência, uma pauta");
    expect(host.textContent).toContain("Mandar ao Calendário (rascunho)");
    expect(host.querySelector(".intelRecSources a")?.textContent).toContain("[1]");
  });

  it("mostra o preço literal, a data de coleta e a página original no Benchmarking", async () => {
    const saved = insight();
    saved.module = "benchmarking";
    saved.sources[0].facts = [{ kind: "preco", text: "R$ 89,90" }];
    api.getInsights.mockResolvedValue({ items: [saved] });
    const host = await mount({ module: "benchmarking" });
    expect(api.getInsights).toHaveBeenCalledWith("benchmarking");
    expect(api.generateInsights).not.toHaveBeenCalled();
    expect(host.textContent).toContain("R$ 89,90");
    expect(host.textContent).toContain("Coletado em 02/12/2026");
    expect([...host.querySelectorAll("a")].find((a) => a.textContent?.includes("Ver página original"))?.href).toBe("https://news.com/alo");
  });

  it("limite esgotado mostra a mensagem do servidor", async () => {
    api.getInsights.mockResolvedValue({ items: [] });
    api.generateInsights.mockRejectedValue(new Error("O limite gratuito desta ação no período acabou."));
    const host = await mount();
    const button = [...host.querySelectorAll("button")].find((b) => b.textContent === "Gerar recomendações")!;
    await act(async () => { button.click(); }); await flush();
    expect(host.textContent).toContain("O limite gratuito desta ação no período acabou.");
  });
});
