// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import ClientApproval from "./ClientApproval";

const api = vi.hoisted(() => ({ getPublicApproval: vi.fn(), decidePublicApproval: vi.fn() }));
vi.mock("../app/studio", async original => ({ ...await original<typeof import("../app/studio")>(), ...api }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

describe("ClientApproval reviewed revision", () => {
  afterEach(() => vi.clearAllMocks());
  it.each([undefined, "2026-12-09T10:00:00Z"])("keeps the link flow and sends only a supplied revision (%s)", async review_revision => {
    const host = document.createElement("div"); document.body.appendChild(host);
    const root = createRoot(host);
    api.getPublicApproval.mockResolvedValue({ client_name: "Fixture", contact_name: "Ana", month: "2026-12-01", status: "aberto",
      items: [{ id: "i1", scheduled_at: "2026-12-20T12:00:00Z", format: "imagem", title: "Peça", decision: null, review_revision }] });
    api.decidePublicApproval.mockResolvedValue({ ok: true });
    try {
      await act(async () => root.render(<ClientApproval token="fixture" />));
      const approve = [...host.querySelectorAll("button")].find(button => button.textContent?.trim() === "Aprovar")!;
      await act(async () => approve.click());
      expect(api.decidePublicApproval).toHaveBeenCalledWith("fixture", "i1", {
        action: "aprovado", comment: undefined, reviewer_name: "Ana", ...(review_revision ? { review_revision } : {})
      });
      expect(host.textContent).toContain("Aprovado");
    } finally {
      await act(async () => root.unmount()); host.remove();
    }
  });
});
