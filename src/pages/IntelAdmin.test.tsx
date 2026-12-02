// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  getIntelOverview: vi.fn(), updateIntelProvider: vi.fn(), updateIntelTenant: vi.fn(), updateIntelPlan: vi.fn(), syncIntelQuotas: vi.fn(),
}));
vi.mock("../app/intelAdmin", async (original) => ({ ...(await original<typeof import("../app/intelAdmin")>()), ...api }));
vi.mock("../components/Shell", () => ({ default: ({ children }: { children: unknown }) => children }));

import IntelAdmin from "./IntelAdmin";
import type { IntelOverview } from "../app/intelAdmin";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const overview = (): IntelOverview => ({
  engine_enabled: true, active_tenants: 2, shared: { total: 2, calls: 1 }, limit_keys: ["clipping_runs_per_week", "references_per_week"],
  plans: [{ plan: "gratuito", limits: { clipping_runs_per_week: 2, references_per_week: 10 } }],
  providers: [{
    provider: "serpapi", enabled: true, unit: "search", key_configured: true, key_env: "SERPAPI_API_KEY", expected_env: "SERPAPI_API_KEY",
    limit: 250, limit_source: "informada pelo fornecedor", safety_reserve_pct: 20, usable: 200, used: 7, available: 193, fair_share_per_company: 100,
    reported_remaining: 240, reported_at: "2026-12-02T20:59:00Z", cycle_start: "2026-12-01", renews_at: "2027-01-01", cycle_anchor_day: 1,
    min_interval_ms: 0, allowed_client_ids: null, allow_persist: false, allow_cross_tenant: false, last_error_code: null, last_error_at: null, blocked_reason: null,
  }, {
    provider: "apify", enabled: true, unit: "usd_cent", key_configured: false, key_env: null, expected_env: "APIFY_API_TOKEN",
    limit: null, limit_source: "desconhecida", safety_reserve_pct: 20, usable: null, used: 0, available: null, fair_share_per_company: null,
    reported_remaining: null, reported_at: null, cycle_start: "2026-12-01", renews_at: null, cycle_anchor_day: 1, min_interval_ms: 0,
    allowed_client_ids: ["mugo"], allow_persist: false, allow_cross_tenant: false, last_error_code: null, last_error_at: null, blocked_reason: "franquia desconhecida",
  }],
  companies: [{ client_id: "roove", name: "Roove", enabled: true, plan: "gratuito", limits: {}, monthly_unit_cap: null, units: { serpapi: 5 }, total: 5, calls: 2 },
    { client_id: "mugo", name: "Mugô", enabled: true, plan: "gratuito", limits: {}, monthly_unit_cap: null, units: {}, total: 0, calls: 0 }],
  runs: [{ created_at: "2026-12-02T20:59:45Z", client_id: "roove", client_name: "Roove", feature: "clipping", need: "news", status: "ok",
    provider: "serpapi", items_count: 6, elapsed_ms: 900, providers_tried: [{ provider: "serpapi", outcome: "ok" }] }],
  errors: [],
});

async function mount() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => { createRoot(host).render(<IntelAdmin />); });
  await act(async () => {});
  return host;
}

describe("IntelAdmin", () => {
  beforeEach(() => { vi.resetAllMocks(); document.body.innerHTML = ""; });

  it("mostra fornecedores, franquia, consumo por empresa e histórico, sem chave", async () => {
    api.getIntelOverview.mockResolvedValue(overview());
    const host = await mount();
    const text = host.textContent || "";
    for (const piece of ["SerpAPI", "Configurada", "250", "7 de 200", "reserva 20%", "100 por empresa", "franquia desconhecida",
      "Falta APIFY_API_TOKEN", "Roove", "SerpAPI 5", "Plano gratuito", "Histórico de requisições"]) expect(text).toContain(piece);
  });

  it("liga/desliga fornecedor e empresa", async () => {
    api.getIntelOverview.mockResolvedValue(overview());
    api.updateIntelProvider.mockResolvedValue({}); api.updateIntelTenant.mockResolvedValue({});
    const host = await mount();
    const byText = (t: string) => [...host.querySelectorAll("button")].find((b) => b.textContent === t)!;
    await act(async () => { byText("Desligar").click(); });
    expect(api.updateIntelProvider).toHaveBeenCalledWith("serpapi", { enabled: false });
    await act(async () => { byText("Ligada · desligar").click(); });
    expect(api.updateIntelTenant).toHaveBeenCalledWith("roove", { enabled: false });
  });

  it("reserva de segurança nunca vai abaixo de 20% no formulário", async () => {
    api.getIntelOverview.mockResolvedValue(overview());
    api.updateIntelProvider.mockResolvedValue({});
    const host = await mount();
    await act(async () => { [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("SerpAPI"))!.click(); });
    const reserve = [...host.querySelectorAll("label")].find((l) => l.textContent?.startsWith("Reserva"))!.querySelector("input")!;
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
      setter.call(reserve, "25"); reserve.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => { [...host.querySelectorAll("button")].find((b) => b.textContent === "Salvar SerpAPI")!.click(); });
    expect(reserve.getAttribute("min")).toBe("20"); // o navegador não deixa enviar menos que 20 (e o backend recusa)
    expect(api.updateIntelProvider).toHaveBeenCalledWith("serpapi", expect.objectContaining({ safety_reserve_pct: 25, clear_monthly_limit: true }));
  });
});
