// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({getMediaIntelligence: vi.fn(), requestMediaIntelligence: vi.fn(), decideMediaRecommendation: vi.fn()}));
vi.mock("../../app/api", () => api);
vi.mock("../../app/activeClient", () => ({getActiveClientId: () => "tenant-a"}));

import MuseCampaignAnalysis from "./MuseCampaignAnalysis";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement;
let root: Root;
beforeEach(() => {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.clearAllMocks();
});

const EMPTY = {reports: [], evaluations: [], recommendations: [], history: [], status: "idle"};

describe("Inteligência persistida", () => {
  it("exibe a última análise durante o processamento, sem pedir outra", async () => {
    api.getMediaIntelligence.mockResolvedValue({
      ...EMPTY, status: "running",
      reports: [{days: 7, at: "2026-12-08T12:00:00Z", result: {analysis: "## Diagnóstico\n\nDiagnóstico salvo\n\n## Evidências\n\nDados técnicos", campaigns: []}}],
    });
    await act(async () => root.render(<MuseCampaignAnalysis clientId="tenant-a" />));
    expect(host.querySelector(".muse-summary")?.textContent).toContain("Diagnóstico salvo");
    expect(host.querySelector(".muse-summary")?.textContent).not.toContain("Dados técnicos");
    expect(host.textContent).toContain("Última análise");
    expect(host.textContent).toContain("Atualizando inteligência");
    expect(api.requestMediaIntelligence).not.toHaveBeenCalled();
  });

  it("leva sugestões antigas ao editor e exibe aprovação somente para propostas registradas", async () => {
    const onManage = vi.fn();
    const suggestion = {campaign_id: "123", campaign_name: "Campanha A", action: "Revisar pausa", reason: "Custo observado"};
    const report = {days: 30, at: "2026-12-08T12:00:00Z", result: {
      analysis: "Diagnóstico salvo", campaigns: [], recommendations: [suggestion],
    }};
    api.getMediaIntelligence.mockResolvedValue({...EMPTY, status: "completed", reports: [report]});
    await act(async () => root.render(<MuseCampaignAnalysis clientId="tenant-a" onManage={onManage} />));
    expect(host.textContent).toContain("Nenhum ajuste executável aguardando aprovação");
    expect(host.textContent).not.toContain("Editar com sugestão da IA");
    const manual = Array.from(host.querySelectorAll("button")).find(button => button.textContent === "Ajustar campanha na Meta");
    await act(async () => { manual?.click(); });
    expect(onManage).toHaveBeenCalledWith("123");

    api.getMediaIntelligence.mockResolvedValue({...EMPTY, status: "completed", reports: [{
      ...report, result: {...report.result, snapshot: {}},
    }], recommendations: [{id: "rec-1", platform: "meta", campaign_id: "123", status: "pendente",
      proposal: {...suggestion, operation: "reduce_budget", current_daily_budget: 50, proposed_daily_budget: 45}}]});
    await act(async () => root.render(<MuseCampaignAnalysis key="new-report" clientId="tenant-a" onManage={onManage} />));
    expect(host.textContent).toContain("1 ajuste aguardando aprovação");
    const click = async (label: string) => {
      const button = Array.from(host.querySelectorAll("button")).find(item => item.textContent === label);
      expect(button).toBeDefined();
      await act(async () => { button?.click(); });
    };
    await click("Editar com sugestão da IA");
    let drawer = host.querySelector('[role="dialog"]')!;
    expect(drawer.textContent).toContain("R$ 50.00");
    expect(drawer.textContent).toContain("R$ 45.00");
    expect(api.decideMediaRecommendation).not.toHaveBeenCalled();
    await click("Cancelar");
    expect(api.decideMediaRecommendation).not.toHaveBeenCalled();
    await click("Editar com sugestão da IA");
    drawer = host.querySelector('[role="dialog"]')!;
    const input = drawer.querySelector("input")!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "44");
      input.dispatchEvent(new Event("input", {bubbles: true}));
    });
    api.decideMediaRecommendation.mockResolvedValue({status: "executada"});
    await click("Confirmar alteração na Meta");
    expect(api.decideMediaRecommendation).toHaveBeenCalledExactlyOnceWith("tenant-a", "rec-1", "approve", 44);
    expect(host.textContent).toContain("Alteração confirmada pela plataforma.");
  });

  it("solicita processamento inicial quando o histórico está vazio", async () => {
    api.getMediaIntelligence.mockResolvedValue(EMPTY);
    api.requestMediaIntelligence.mockResolvedValue({...EMPTY, status: "queued"});
    await act(async () => root.render(<MuseCampaignAnalysis clientId="tenant-a" />));
    expect(api.requestMediaIntelligence).toHaveBeenCalledExactlyOnceWith("tenant-a", 30, false, expect.any(AbortSignal));
    expect(host.textContent).toContain("Análise na fila. Você já pode ajustar campanhas.");
    expect(host.textContent).not.toContain("Analisando…");
  });
});
