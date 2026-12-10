// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import MediaClientCampaigns from "./MediaClientCampaigns";

const api = vi.hoisted(() => ({ readMetaCampaignOverview: vi.fn(), readMetaCampaignPerformance: vi.fn(), analyzeMetaCampaignPerformance: vi.fn() }));
vi.mock("../../app/metaAds", () => api);
vi.mock("../../app/activeClient", () => ({ getActiveClientId: () => "ruah", getActiveClientName: () => "Ruah" }));

it("mostra e analisa as mesmas métricas das campanhas no filtro de status", async () => {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const period = { since: "2026-11-01", until: "2026-11-30" };
  const paused = { id: "2", name: "Campanha pausada", status: "PAUSED", metrics: { reach: 4321, video_views: 123 } };
  api.readMetaCampaignOverview.mockResolvedValue({ period, campaigns: [
    { id: "1", name: "Campanha ativa", status: "ACTIVE", metrics: { reach: 100 } }, paused,
  ] });
  let finishMetrics!: (data: unknown) => void;
  api.readMetaCampaignPerformance.mockReturnValue(new Promise(resolve => { finishMetrics = resolve; }));
  api.analyzeMetaCampaignPerformance.mockResolvedValue({ resumo: "Análise da campanha pausada", proximos_passos: [] });
  try {
    await act(async () => root.render(<MediaClientCampaigns />));
    expect(host.querySelector("tbody")?.textContent).toContain("Campanha ativa");
    expect(host.textContent).toContain("Consultando métricas do período");
    await act(async () => finishMetrics({ period, metrics: { "1": { reach: 100 }, "2": paused.metrics } }));
    await act(async () => {
      const select = host.querySelector("select")!;
      select.value = "paused";
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    const performance = host.querySelector(".mediaFilteredPerformance")!;
    expect(performance.textContent).toContain("Campanha pausada");
    expect(performance.textContent).toContain("Alcance");
    expect(performance.textContent).toContain("4.321");
    expect(performance.textContent).not.toContain("Campanha ativa");
    await act(async () => [...host.querySelectorAll("button")].find((button) => button.textContent?.includes("Analisar recorte"))!.click());
    expect(api.analyzeMetaCampaignPerformance).toHaveBeenCalledWith("ruah", period, [paused]);
  } finally {
    await act(async () => root.unmount());
    host.remove();
  }
});
