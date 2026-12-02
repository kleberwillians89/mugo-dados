// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AiSettingsPanel from "./AiSettingsPanel";

const api = vi.hoisted(() => ({ getAiSettings: vi.fn(), saveAiSettings: vi.fn(), revokeAiCredential: vi.fn() }));
let tenant = "tenant-a";
vi.mock("../app/api", async () => ({ ...api, ApiError: class ApiError extends Error {} }));
vi.mock("../app/activeClient", () => ({ getActiveClientId: () => tenant }));

const settings = (client_id = tenant) => ({ client_id, mode: "platform_managed", provider: "openai", model: "gpt-4.1-mini",
  credential_status: "platform", has_credential: false, credential_updated_at: null, validated_at: null });

describe("AiSettingsPanel", () => {
  beforeEach(() => { tenant = "tenant-a"; api.getAiSettings.mockReset(); api.saveAiSettings.mockReset(); api.revokeAiCredential.mockReset(); });

  it("recupera falha de leitura sem spinner permanente nem chamadas de gravação", async () => {
    api.getAiSettings.mockRejectedValueOnce(new Error("Failed to fetch")).mockResolvedValue({ settings: settings(), models: [] });
    const host = document.createElement("div"); const root = createRoot(host);
    await act(async () => { root.render(<AiSettingsPanel />); });
    expect(host.textContent).toContain("Não foi possível carregar a configuração de IA.");
    expect(host.textContent).not.toContain("Carregando configuração");
    await act(async () => { host.querySelector("button")!.click(); });
    expect(host.textContent).toContain("Gerenciada pela Mugô");
    expect(host.querySelector('[role="alert"]')).toBeNull();
    expect(api.saveAiSettings).not.toHaveBeenCalled(); expect(api.revokeAiCredential).not.toHaveBeenCalled();
    await act(async () => root.unmount());
  });

  it("does not render or return a full credential", async () => {
    api.getAiSettings.mockResolvedValue({ settings: settings(), models: [{ provider: "openai", model: "gpt-4.1-mini", max_output_tokens: 32768 }] });
    const host = document.createElement("div"); const root = createRoot(host);
    await act(async () => { root.render(<AiSettingsPanel />); });
    expect(host.textContent).toContain("Gerenciada pela Mugô");
    expect(host.textContent).not.toContain("sk-");
    root.unmount();
  });

  it("discards a response from the previous tenant", async () => {
    let release!: (value: unknown) => void;
    api.getAiSettings.mockReturnValue(new Promise((resolve) => { release = resolve; }));
    const host = document.createElement("div"); const root = createRoot(host);
    await act(async () => { root.render(<AiSettingsPanel />); });
    tenant = "tenant-b";
    await act(async () => { release({ settings: settings("tenant-a"), models: [] }); });
    expect(host.textContent).toContain("Carregando configuração");
    root.unmount();
  });
  it("revokes BYOK without suggesting platform fallback", async () => {
    api.getAiSettings.mockResolvedValue({ settings: { ...settings(), mode: "byok", has_credential: true, credential_status: "valid" }, models: [] });
    api.revokeAiCredential.mockResolvedValue({ settings: { ...settings(), mode: "byok", credential_status: "missing" } });
    const host = document.createElement("div"); const root = createRoot(host);
    await act(async () => { root.render(<AiSettingsPanel />); });
    await act(async () => { [...host.querySelectorAll("button")].find((b) => b.textContent === "Revogar chave")!.click(); });
    expect(host.textContent).toContain("Cadastre outra chave");
    expect(host.textContent).not.toContain("voltou ao modo gerenciado");
    expect(api.revokeAiCredential).toHaveBeenCalledTimes(1);
    await act(async () => root.unmount());
  });

  it("ignores an old tenant save failure after switching companies", async () => {
    api.getAiSettings.mockImplementation(async () => ({ settings: settings(), models: [] }));
    let reject!: (cause: Error) => void;
    api.saveAiSettings.mockReturnValue(new Promise((_, fail) => { reject = fail; }));
    const host = document.createElement("div"); const root = createRoot(host);
    await act(async () => { root.render(<AiSettingsPanel />); });
    await act(async () => { [...host.querySelectorAll("button")].find((b) => b.textContent === "Salvar configuração")!.click(); });
    tenant = "tenant-b";
    await act(async () => { root.render(<AiSettingsPanel />); });
    await act(async () => { reject(new Error("Erro de tenant-a")); });
    expect(host.textContent).not.toContain("Erro de tenant-a");
    expect(host.textContent).not.toContain("Validando");
    await act(async () => root.unmount());
  });

  it("filters compatible models and saves the selected provider with its own key", async () => {
    api.getAiSettings.mockResolvedValue({ settings: { ...settings(), has_credential: true }, models: [
      { provider: "openai", model: "gpt-4.1-mini" },
      { provider: "anthropic", model: "claude-haiku-5-5" },
      { provider: "google", model: "gemini-3.5-flash-lite" },
    ] });
    api.saveAiSettings.mockResolvedValue({ settings: { ...settings(), mode: "byok", provider: "google", model: "gemini-3.5-flash-lite", has_credential: true } });
    const host = document.createElement("div"); const root = createRoot(host);
    await act(async () => { root.render(<AiSettingsPanel />); });
    const [mode, provider, model] = host.querySelectorAll("select");
    await act(async () => { mode.value = "byok"; mode.dispatchEvent(new Event("change", { bubbles: true })); });
    await act(async () => { provider.value = "google"; provider.dispatchEvent(new Event("change", { bubbles: true })); });
    expect([...model.options].map((option) => option.value)).toEqual(["gemini-3.5-flash-lite"]);
    const save = [...host.querySelectorAll("button")].find((b) => b.textContent === "Salvar configuração")!;
    expect(save.disabled).toBe(true); // A chave do provedor anterior não pode ser reutilizada.
    const input = host.querySelector('input[type="password"]') as HTMLInputElement;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "fixture-google-key-for-test");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => { save.click(); });
    expect(api.saveAiSettings).toHaveBeenCalledWith({ mode: "byok", provider: "google", model: "gemini-3.5-flash-lite", api_key: "fixture-google-key-for-test" });
    expect(input.value).toBe("");
    await act(async () => { mode.value = "platform_managed"; mode.dispatchEvent(new Event("change", { bubbles: true })); });
    expect(provider.value).toBe("openai");
    expect(provider.disabled).toBe(true);
    expect([...model.options].map((option) => option.value)).toEqual(["gpt-4.1-mini"]);
    await act(async () => root.unmount());
  });

});
