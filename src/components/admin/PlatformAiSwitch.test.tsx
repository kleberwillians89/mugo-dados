// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ getPlatformAi: vi.fn(), setPlatformAi: vi.fn() }));
vi.mock("../../app/platformAi", () => api);
import PlatformAiSwitch from "./PlatformAiSwitch";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement; let root: Root;
beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(() => { act(() => root.unmount()); host.remove(); vi.clearAllMocks(); vi.restoreAllMocks(); });
const flush = async () => { for (let i = 0; i < 3; i++) await act(async () => {}); };

describe("Interruptor geral da IA", () => {
  it("desliga a IA de todos depois de confirmar", async () => {
    api.getPlatformAi.mockResolvedValue({ enabled: true, updated_at: null, message: null });
    api.setPlatformAi.mockResolvedValue({ enabled: false, updated_at: "2026-12-01T12:55:00Z", message: "desligada" });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    await act(async () => { root.render(<PlatformAiSwitch />); }); await flush();
    expect(host.textContent).toContain("IA da plataforma: ligada");
    await act(async () => { host.querySelector("button")!.click(); }); await flush();
    expect(api.setPlatformAi).toHaveBeenCalledWith(false);
    expect(host.textContent).toContain("IA da plataforma: desligada");
    expect(host.querySelector("button")!.textContent).toBe("Ligar IA de todos");
  });

  it("não muda nada se cancelar", async () => {
    api.getPlatformAi.mockResolvedValue({ enabled: true, updated_at: null, message: null });
    vi.spyOn(window, "confirm").mockReturnValue(false);
    await act(async () => { root.render(<PlatformAiSwitch />); }); await flush();
    await act(async () => { host.querySelector("button")!.click(); }); await flush();
    expect(api.setPlatformAi).not.toHaveBeenCalled();
  });
});
