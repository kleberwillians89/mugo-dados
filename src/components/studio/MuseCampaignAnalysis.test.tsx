// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({getMediaIntelligence: vi.fn(), requestMediaIntelligence: vi.fn(), decideMediaRecommendation: vi.fn(), getGoogleManagedCampaigns: vi.fn(), prepareGoogleCampaignAction: vi.fn()}));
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
    expect(host.textContent).toContain("Sugestões do relatório salvo");
    expect(host.textContent).not.toContain("Editar com sugestão da IA");
    const manual = Array.from(host.querySelectorAll("button")).find(button => button.textContent === "Revisar sugestão da IA");
    await act(async () => { manual?.click(); });
    expect(onManage).not.toHaveBeenCalled();
    const open = Array.from(host.querySelectorAll("button")).find(button => button.textContent === "Abrir ajustes da campanha");
    await act(async () => { open?.click(); });
    expect(onManage).toHaveBeenCalledWith("123", suggestion);

    api.getMediaIntelligence.mockResolvedValue({...EMPTY, status: "completed", reports: [{
      ...report, result: {...report.result, snapshot: {}},
    }], recommendations: [{id: "rec-1", platform: "meta", campaign_id: "123", status: "pendente",
      proposal: {...suggestion, operation: "reduce_budget", current_daily_budget: 50, proposed_daily_budget: 45, evidence: {impressions: 200, clicks: 12, purchases: 0}, goal_reference: {metric: "roas", target: 4, actual: 2.8}}}]});
    await act(async () => root.render(<MuseCampaignAnalysis key="new-report" clientId="tenant-a" onManage={onManage} />));
    expect(host.textContent).toContain("1 aguardando aprovação");
    expect(host.textContent).toContain("Referência do plano 4× · Realizado na campanha 2,8×");
    const details = Array.from(host.querySelectorAll("summary")).find(item => item.textContent === "Ver detalhes")?.parentElement;
    expect(details?.querySelector('[aria-label="Dados por etapa da campanha"]')?.textContent).toContain("200 impressões");
    expect(details?.textContent).toContain("ComprasSem dado confirmado");

    const click = async (label: string) => {
      const button = Array.from(host.querySelectorAll("button")).find(item => item.textContent?.trim() === label);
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

  it("abre somente a campanha Google sugerida e exige confirmação antes de enviar", async () => {
    api.getMediaIntelligence.mockResolvedValue({...EMPTY, status: "completed", recommendations: [{
      id: "google-rec", platform: "google_ads", account_id: "123", campaign_id: "456", status: "pendente",
      proposal: {campaign_name: "Campanha sugerida", action: "Revisar investimento", reason: "Conversões abaixo da meta", operation: "review"},
    }]});
    api.getGoogleManagedCampaigns.mockResolvedValue({account_id: "123", decisions: [], campaigns: [
      {id: "456", name: "Campanha sugerida", status: "ENABLED", currency: "BRL", budget_micros: "50000000"},
      {id: "457", name: "Outra campanha", status: "ENABLED"},
    ]});
    api.prepareGoogleCampaignAction.mockResolvedValue({id: "prepared", before: {status: "ENABLED"}, after: {status: "PAUSED"}});
    api.decideMediaRecommendation.mockResolvedValue({status: "executada"});
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    try {
      await act(async () => root.render(<MuseCampaignAnalysis clientId="tenant-a" onManage={vi.fn()} onGoogle={vi.fn()} />));
      const edit = Array.from(host.querySelectorAll("button")).find(item => item.textContent?.trim() === "Editar com sugestão da IA")!;
      await act(async () => { edit.click(); });
      const drawer = host.querySelector('[role="dialog"]')!;
      expect(drawer.textContent).toContain("Conversões abaixo da meta");
      expect(drawer.textContent).not.toContain("Outra campanha");
      expect(api.prepareGoogleCampaignAction).not.toHaveBeenCalled();
      const pause = Array.from(drawer.querySelectorAll("button")).find(item => item.textContent === "Pausar")!;
      await act(async () => { pause.click(); });
      expect(api.decideMediaRecommendation).not.toHaveBeenCalled();
      await act(async () => { pause.click(); });
      expect(api.prepareGoogleCampaignAction).toHaveBeenLastCalledWith("tenant-a", "456", "pause", undefined, "123");
      expect(api.decideMediaRecommendation).toHaveBeenCalledExactlyOnceWith("tenant-a", "prepared", "approve");
    } finally {
      confirm.mockRestore();
    }
  });

  it("abre a sugestão da campanha escolhida sem enviar alterações", async () => {
    const suggestion = {campaign_name: "Meta A", action: "Revisar orçamento", operation: "reduce_budget", proposed_daily_budget: 45};
    api.getMediaIntelligence.mockResolvedValue({...EMPTY, status: "completed", recommendations: [
      {id: "rec-b", platform: "meta", campaign_id: "456", status: "pendente", proposal: {...suggestion, campaign_name: "Meta B"}},
      {id: "rec-a", platform: "meta", campaign_id: "123", status: "pendente", proposal: suggestion},
    ]});
    await act(async () => root.render(<MuseCampaignAnalysis clientId="tenant-a" onManage={vi.fn()}
      campaignFocus={{platform: "meta", id: "123", name: "Meta A"}} />));
    expect(host.querySelector('[role="dialog"]')?.textContent).toContain("Meta A");
    expect(host.textContent).not.toContain("Meta B");
    expect(api.decideMediaRecommendation).not.toHaveBeenCalled();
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
