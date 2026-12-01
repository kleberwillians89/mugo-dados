// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ getClientsAi: vi.fn(), setClientAi: vi.fn(), setPlatformAi: vi.fn(), getPlatformAi: vi.fn() }));
vi.mock("../../app/platformAi", () => api);
import PlatformAiSwitch from "./PlatformAiSwitch";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement; let root: Root;
beforeEach(() => {
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  api.getClientsAi.mockResolvedValue({ enabled: true, updated_at: null, message: null, clients: [
    { client_id: "roove", name: "Roove", enabled: true }, { client_id: "ruah", name: "Ruah Parfums", enabled: true }] });
});
afterEach(() => { act(() => root.unmount()); host.remove(); vi.clearAllMocks(); vi.restoreAllMocks(); });
const flush = async () => { for (let i = 0; i < 3; i++) await act(async () => {}); };
const button = (label: string) => [...host.querySelectorAll("button")].find((b) => b.getAttribute("aria-label") === label || b.textContent === label)!;

describe("IA por empresa", () => {
  it("cada empresa tem o seu botão", async () => {
    api.setClientAi.mockResolvedValue({ enabled: true, updated_at: null, message: null, client_id: "ruah", client_enabled: false });
    await act(async () => { root.render(<PlatformAiSwitch />); }); await flush();
    expect(host.textContent).toContain("2 de 2 com IA ligada");
    await act(async () => { button("Desligar IA de Ruah Parfums").click(); }); await flush();
    expect(api.setClientAi).toHaveBeenCalledWith("ruah", false);
    const ruah = [...host.querySelectorAll(".platformAiClients li")].find((li) => li.textContent?.includes("Ruah"))!;
    expect(ruah.textContent).toContain("IA desligada · modo manual");
    expect(host.textContent).toContain("1 de 2 com IA ligada");
  });

  it("chave geral desliga todas depois de confirmar", async () => {
    api.setPlatformAi.mockResolvedValue({ enabled: false, updated_at: "2026-12-01T13:20:00Z", message: "x" });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    await act(async () => { root.render(<PlatformAiSwitch />); }); await flush();
    await act(async () => { button("Desligar IA de todas").click(); }); await flush();
    expect(api.setPlatformAi).toHaveBeenCalledWith(false);
    expect(host.textContent).toContain("desligada para todas as empresas");
  });
});
