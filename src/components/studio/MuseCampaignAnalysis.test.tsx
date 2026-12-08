// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({getMediaIntelligence: vi.fn(), requestMediaIntelligence: vi.fn()}));
vi.mock("../../app/api", () => api);
vi.mock("../../app/activeClient", () => ({getActiveClientId: () => "tenant-a"}));
vi.mock("../../app/media", () => ({getPlan: vi.fn().mockResolvedValue({})}));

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
      reports: [{days: 7, at: "2026-12-08T12:00:00Z", result: {analysis: "Diagnóstico salvo", campaigns: []}}],
    });
    await act(async () => root.render(<MuseCampaignAnalysis clientId="tenant-a" />));
    expect(host.textContent).toContain("Diagnóstico salvo");
    expect(host.textContent).toContain("Última análise");
    expect(host.textContent).toContain("Atualizando inteligência");
    expect(api.requestMediaIntelligence).not.toHaveBeenCalled();
  });

  it("solicita processamento inicial quando o histórico está vazio", async () => {
    api.getMediaIntelligence.mockResolvedValue(EMPTY);
    api.requestMediaIntelligence.mockResolvedValue({...EMPTY, status: "queued"});
    await act(async () => root.render(<MuseCampaignAnalysis clientId="tenant-a" />));
    expect(api.requestMediaIntelligence).toHaveBeenCalledExactlyOnceWith("tenant-a", 30, false, expect.any(AbortSignal));
    expect(host.textContent).toContain("Atualizando inteligência");
  });
});
