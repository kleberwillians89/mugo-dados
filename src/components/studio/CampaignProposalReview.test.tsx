// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ http: vi.fn(), tenant: "tenant-a" }));
vi.mock("../../app/api", () => ({ http: api.http, clientClientPath: (path: string) => path }));
vi.mock("../../app/activeClient", () => ({ getActiveClientId: () => api.tenant }));

import CampaignProposalReview from "./CampaignProposalReview";

describe("revisão de proposta", () => {
  it("exige aprovação antes de pedir criação pausada com a versão exibida", async () => {
    (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    const host = document.createElement("div");
    const root = createRoot(host);
    const version = "a".repeat(64);
    const onPublished = vi.fn();
    const onEnrolled = vi.fn();
    api.http.mockResolvedValueOnce({
      version, can_approve: true, missing: [],
      snapshot: { account: { act: "act_42", currency: "BRL" }, campaign: { name: "Campanha teste", audience: { regions: ["São Paulo"] }, ad: { primary_text: "Conheça a coleção" } },
                  budget: { amount: 50, type: "daily", planned_total: 350, days: 7 }, context: {} },
    }).mockResolvedValueOnce({ version }).mockResolvedValueOnce({ draft: { id: "draft-1" } });
    const button = (label: string) => [...host.querySelectorAll("button")].find(item => item.textContent === label);
    try {
      await act(async () => root.render(<CampaignProposalReview platform="meta" draftId="draft-1"
        onPublished={onPublished} onEnrolled={onEnrolled} />));
      await act(async () => button("Revisar proposta")?.click());
      expect(host.textContent).toContain("act_42");
      expect(host.textContent).toContain("São Paulo");
      expect(host.textContent).toContain("Conheça a coleção");
      expect(host.textContent).toContain("não ativa a campanha nem inicia gastos");
      expect(host.querySelector("pre")).toBeNull();
      expect(button("Criar campanha pausada")).toBeUndefined();
      expect(onEnrolled).toHaveBeenCalledOnce();
      await act(async () => button("Aprovar esta versão")?.click());
      expect(api.http).toHaveBeenCalledWith("/studio/ads/draft-1/proposal/approve",
        expect.objectContaining({ body: JSON.stringify({ version }) }));
      await act(async () => button("Criar campanha pausada")?.click());
      expect(api.http).toHaveBeenCalledWith("/studio/ads/draft-1/publish",
        expect.objectContaining({ body: JSON.stringify({ version }) }));
      expect(onPublished).toHaveBeenCalledWith({ id: "draft-1" });
    } finally {
      await act(async () => root.unmount());
      api.http.mockReset();
    }
  });
});
