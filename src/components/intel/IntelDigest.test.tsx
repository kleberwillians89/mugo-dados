// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ getDigest: vi.fn(), digestToDraft: vi.fn() }));
vi.mock("../../app/intelModules", async (orig) => ({ ...(await orig<typeof import("../../app/intelModules")>()), ...api }));

import IntelDigest from "./IntelDigest";
import type { IntelDigestData } from "../../app/intelModules";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

const digest = (): IntelDigestData => ({
  consumer: "whatsapp", searched: false, references: [],
  items: [{ origin: "insight", insight_id: "e1", index: 0, module: "ecommerce", kind: "colecao", title: "Coleção cápsula",
    detail: "Lançar cápsula de verão", why: "Bodies em alta", collected_at: "2026-12-02T10:00:00Z", draft: null,
    sources: [{ title: "Alta de bodies", url: "https://n.com/a", source_name: "N", published_at: null }] }],
});

async function mount(props: Partial<Parameters<typeof IntelDigest>[0]> = {}) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => { createRoot(host).render(<IntelDigest consumer="whatsapp" title="Ideias de mensagem" canDraft draftLabel="Criar rascunho de mensagem" {...props} />); });
  await flush();
  return host;
}

describe("IntelDigest", () => {
  beforeEach(() => { vi.resetAllMocks(); document.body.innerHTML = ""; });

  it("mostra o que já foi coletado, com fonte, sem pesquisar de novo", async () => {
    api.getDigest.mockResolvedValue(digest());
    const host = await mount();
    expect(api.getDigest).toHaveBeenCalledWith("whatsapp");
    const toggle = host.querySelector<HTMLButtonElement>("button[aria-expanded]")!;
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(host.querySelector(".intelRec")?.closest("[hidden]")).not.toBeNull();
    await act(async () => { toggle.click(); });
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(host.textContent).toContain("Recomendações baseadas na inteligência de mercado da sua marca.");
    expect(host.textContent).toContain("Coleção cápsula");
    expect(host.querySelector(".intelRecSources a")?.getAttribute("href")).toBe("https://n.com/a");
    expect(host.querySelector(".intelRec")?.closest("[hidden]")).toBeNull();
    await act(async () => { toggle.click(); });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(api.getDigest).toHaveBeenCalledTimes(1);
    expect(api.digestToDraft).not.toHaveBeenCalled();
  });

  it("sugestão vira rascunho e avisa que nada foi enviado", async () => {
    api.getDigest.mockResolvedValue(digest());
    api.digestToDraft.mockResolvedValue({ kind: "briefing", id: "b1" });
    const host = await mount();
    await act(async () => { host.querySelector<HTMLButtonElement>("button[aria-expanded]")!.click(); });
    const button = [...host.querySelectorAll("button")].find((b) => b.textContent === "Criar rascunho de mensagem")!;
    await act(async () => { button.click(); }); await flush();
    expect(api.digestToDraft).toHaveBeenCalledWith("whatsapp", expect.objectContaining({ insight_id: "e1", index: 0 }));
    expect(host.textContent).toContain("nada foi enviado");
    expect(host.textContent).toContain("Virou briefing");
  });

  it("sem nada coletado (ou erro), não ocupa espaço na tela", async () => {
    api.getDigest.mockResolvedValue({ consumer: "whatsapp", searched: false, items: [], references: [] });
    const host = await mount();
    expect(host.querySelector("section")).toBeNull();
    api.getDigest.mockRejectedValue(new Error("x"));
    const other = await mount();
    expect(other.querySelector("section")).toBeNull();
  });

  it("sem permissão, só leitura", async () => {
    api.getDigest.mockResolvedValue(digest());
    const host = await mount({ canDraft: false });
    const toggle = host.querySelector<HTMLButtonElement>("button[aria-expanded]")!;
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    await act(async () => { toggle.click(); });
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(host.querySelector(".intelRec")?.closest("[hidden]")).toBeNull();
    expect([...host.querySelectorAll("button")]).toEqual([toggle]);
    expect(api.digestToDraft).not.toHaveBeenCalled();
  });
});
