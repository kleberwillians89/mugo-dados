// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ listAdDrafts: vi.fn(), readMetaCampaignOverview: vi.fn() }));
vi.mock("../../app/metaAds", async (original) => ({ ...(await original<typeof import("../../app/metaAds")>()), ...api }));
vi.mock("../../app/studio", async (original) => ({ ...(await original<typeof import("../../app/studio")>()), getCalendar: vi.fn().mockResolvedValue({ items: [] }) }));
vi.mock("../../app/activeClient", () => ({ getActiveClientId: () => "ruah" }));
vi.mock("./MetaLiveCampaign", () => ({ default: () => null }));
vi.mock("./MetaLiveEditor", () => ({ default: () => null }));
vi.mock("./MetaPixelSwitch", () => ({ default: () => null }));
import MetaAdsPanel from "./MetaAdsPanel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const payload = { name: "", objective: "trafego", daily_budget: 30, start_date: "2026-11-30", end_date: "2026-12-07",
  audience: {}, ad: { format: "single" }, meta: null };
const draft = (id: string, name: string, status: string, campaignId?: string) => ({ id, status, missing: [], error: null,
  source_campaign: null, ads_manager_url: null, meta_ids: campaignId ? { campaign_id: campaignId } : {}, payload: { ...payload, name } });
let host: HTMLDivElement; let root: Root;
beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(() => { act(() => root.unmount()); host.remove(); vi.clearAllMocks(); });
const flush = async () => { for (let i = 0; i < 4; i++) await act(async () => {}); };
const render = async () => { await act(async () => { root.render(<MetaAdsPanel month="2026-11" objective="trafego" daysLeft={7} request={null as never} />); }); await flush(); };

describe("Mídia On: o que está no ar", () => {
  beforeEach(() => {
    api.listAdDrafts.mockResolvedValue({ objectives: { trafego: "Tráfego" }, drafts: [
      draft("a", "Grupo VIP", "publicada", "1"), draft("b", "Reconhecimento", "publicada", "2"),
      draft("c", "Pausada antiga", "publicada", "3"), draft("d", "Rascunho novo", "rascunho")] });
  });

  it("filtra por No ar com contagem e o selo mostra o status real", async () => {
    api.readMetaCampaignOverview.mockResolvedValue({ source: "ao_vivo", campaigns: [
      { id: "1", status: "ACTIVE" }, { id: "2", status: "ACTIVE" }, { id: "3", status: "PAUSED" }] });
    await render();
    const chips = [...host.querySelectorAll(".metaAdsStatusChips button")].map((b) => b.textContent);
    expect(chips).toEqual(["No ar (2)", "Pausadas (1)", "Rascunhos (1)", "Todas (4)"]);
    const titles = [...host.querySelectorAll(".metaAdsCampaignCard h3")].map((h) => h.textContent);
    expect(titles).toEqual(["Grupo VIP", "Reconhecimento"]);
    expect(host.querySelector(".metaAdsCampaignCard")?.textContent).toContain("No ar");
    expect(host.textContent).not.toContain("Criada no Meta (pausada)");
  });

  it("Meta pausada: status da última sincronização, com aviso", async () => {
    api.readMetaCampaignOverview.mockResolvedValue({ source: "ultima_sincronizacao", synced_at: "2026-11-30T19:05:00+00:00",
      campaigns: [{ id: "1", status: "ACTIVE" }, { id: "3", status: "PAUSED" }] });
    await render();
    expect(host.textContent).toContain("Status da última sincronização (30/11 às 16:05)");
    expect([...host.querySelectorAll(".metaAdsCampaignCard h3")].map((h) => h.textContent)).toEqual(["Grupo VIP"]);
  });
});
