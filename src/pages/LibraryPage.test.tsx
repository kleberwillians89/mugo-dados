// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ listLibrary: vi.fn(), addLibraryLink: vi.fn(), deleteLibraryItem: vi.fn(), uploadLibraryFile: vi.fn() }));
vi.mock("../app/library", async (original) => ({ ...(await original<typeof import("../app/library")>()), ...api }));
vi.mock("../app/activeClient", () => ({ getActiveClientId: () => "ruah", getActiveClientName: () => "Ruah" }));
vi.mock("../components/Shell", () => ({ default: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("../components/data/PageHeader", () => ({ default: ({ controls }: { controls?: React.ReactNode }) => <div>{controls}</div> }));

import LibraryPage from "./LibraryPage";

const LOGO = { id: "l1", kind: "arquivo", category: "logo", title: "Logo.png", url: "https://s/studio-library/ruah/a.png", mime_type: "image/png",
  side: "mugo", can_delete: true, size_bytes: 20480 };
const DOC = { id: "l2", kind: "link", category: "referencia", title: "Moodboard", url: "https://www.figma.com/file/x", side: "cliente", can_delete: false };
const POST = { id: "post-i1-0", kind: "post", category: "aprovado", title: "Post de Natal", url: "https://s/arte.jpg", side: "mugo", permalink: "https://instagram.com/p/x" };

let host: HTMLDivElement; let root: Root;
beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  api.listLibrary.mockResolvedValue({ items: [LOGO, DOC], approved: [POST], categories: {}, team: true });
});
afterEach(() => { act(() => root.unmount()); host.remove(); vi.clearAllMocks(); });
const btn = (label: string) => [...host.querySelectorAll("button")].find((b) => b.textContent?.startsWith(label)) as HTMLButtonElement;
const show = async () => { await act(async () => { root.render(<LibraryPage />); }); await act(async () => {}); };
const type = async (el: HTMLInputElement, value: string) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});

describe("Biblioteca", () => {
  it("mostra só material da marca e filtra por categoria", async () => {
    await show();
    expect(host.querySelectorAll(".libCard")).toHaveLength(2);
    expect(host.textContent).not.toContain("Post de Natal");
    expect(host.textContent).not.toContain("Calendário");
    await act(async () => { btn("Logo").click(); });
    expect([...host.querySelectorAll(".libCard b")].map((b) => b.textContent)).toEqual(["Logo.png"]);
  });

  it("separa arte de post que caiu na Biblioteca e tira com um clique", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    api.deleteLibraryItem.mockResolvedValue({ ok: true });
    const ART = { ...LOGO, id: "l9", title: "criativo.png", category: "foto", note: "Criativo de mídia paga" };
    api.listLibrary.mockResolvedValue({ items: [LOGO, DOC, ART], approved: [], categories: {}, team: true });
    await show();
    expect(host.querySelectorAll(".libCard")).toHaveLength(2);
    expect(host.textContent).toContain("1 arte enviada para post ou anúncio está na Biblioteca");
    await act(async () => { btn("Tirar da Biblioteca").click(); });
    expect(api.deleteLibraryItem).toHaveBeenCalledWith("l9");
    expect(host.textContent).not.toContain("Tirar da Biblioteca");
  });

  it("cola um link e ele entra na lista", async () => {
    api.addLibraryLink.mockResolvedValue({ item: { ...DOC, id: "l3", title: "Drive de fotos", url: "https://drive.google.com/x", category: "foto" } });
    await show();
    await act(async () => { btn("Adicionar link").click(); });
    await type(host.querySelector('input[aria-label="Link"]') as HTMLInputElement, "https://drive.google.com/x");
    await act(async () => { btn("Salvar link").click(); });
    expect(api.addLibraryLink).toHaveBeenCalledWith({ url: "https://drive.google.com/x", title: undefined, category: "referencia", note: undefined });
    expect(host.textContent).toContain("Drive de fotos");
  });

  it("renova o acesso protegido mantendo os mesmos cartões e visualizador", async () => {
    vi.useFakeTimers();
    const url = "https://s/storage/v1/object/sign/studio-assets/studio-library/ruah/a.pdf?token=one";
    const pdf = { ...LOGO, id: "p1", title: "Plano.pdf", category: "documento", mime_type: "application/pdf", url, private_file: true };
    const refreshed = { ...pdf, url: url.replace("one", "two") };
    api.listLibrary.mockResolvedValueOnce({ items: [LOGO, pdf], approved: [], categories: {}, team: true })
      .mockResolvedValue({ items: [LOGO, refreshed], approved: [], categories: {}, team: true });
    try {
      await show();
      await act(async () => { (host.querySelector('[aria-label="Abrir Plano.pdf"]') as HTMLButtonElement).click(); });
      expect(host.querySelector("iframe")?.getAttribute("src")).toBe(url);
      await act(async () => { await vi.advanceTimersByTimeAsync(40 * 60 * 1000); });
      expect(host.querySelector("iframe")?.getAttribute("src")).toBe(refreshed.url);
      expect(host.querySelectorAll(".libCard")).toHaveLength(2);
      expect(host.querySelector(".libViewer a")?.getAttribute("href")).toBe(refreshed.url);
    } finally { vi.useRealTimers(); }
  });

  it("abre o arquivo e só apaga o que pode", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    api.deleteLibraryItem.mockResolvedValue({ ok: true });
    await show();
    await act(async () => { (host.querySelector('[aria-label="Abrir Moodboard"]') as HTMLButtonElement).click(); });
    expect(host.querySelector(".libViewer")).toBeTruthy();
    expect(btn("Apagar")).toBeUndefined();
    await act(async () => { btn("Fechar").click(); });
    await act(async () => { (host.querySelector('[aria-label="Abrir Logo.png"]') as HTMLButtonElement).click(); });
    await act(async () => { btn("Apagar").click(); });
    expect(api.deleteLibraryItem).toHaveBeenCalledWith("l1");
    expect(host.textContent).not.toContain("Logo.png");
  });
});
