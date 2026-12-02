// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";

const auth = vi.hoisted(() => ({ getSession: vi.fn(), updateUser: vi.fn() }));
vi.mock("../../app/supabase", () => ({ supabase: { auth } }));
import UserMenu from "./UserMenu";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement;
afterEach(() => { host?.remove(); vi.clearAllMocks(); });

it("altera apenas a senha da sessão autenticada após confirmação", async () => {
  auth.getSession.mockResolvedValue({ data: { session: { user: { id: "demo" } } }, error: null });
  auth.updateUser.mockResolvedValue({ error: null });
  host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => root.render(<UserMenu name="Pessoa" onLogout={() => {}} />));
  const button = (text: string) => [...host.querySelectorAll("button")].find((b) => b.textContent?.includes(text))!;
  await act(async () => button("Pessoa").click());
  await act(async () => button("Alterar minha senha").click());
  const inputs = host.querySelectorAll<HTMLInputElement>('input[type="password"]');
  const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  await act(async () => { for (const input of inputs) { setValue.call(input, "senha-ficticia-123"); input.dispatchEvent(new Event("input", { bubbles: true })); } });
  await act(async () => host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
  expect(auth.updateUser).toHaveBeenCalledWith({ password: "senha-ficticia-123" });
  expect(host.textContent).toContain("Senha alterada com sucesso");
  await act(async () => root.unmount());
});

it("não altera senha quando não existe sessão", async () => {
  auth.getSession.mockResolvedValue({ data: { session: null }, error: null });
  host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => root.render(<UserMenu name="Pessoa" onLogout={() => {}} />));
  await act(async () => host.querySelector<HTMLButtonElement>(".userMenuTrigger")!.click());
  await act(async () => [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("Alterar minha senha"))!.click());
  const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  await act(async () => { for (const input of host.querySelectorAll("input")) { setValue.call(input, "senha-ficticia-123"); input.dispatchEvent(new Event("input", { bubbles: true })); } });
  await act(async () => host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
  expect(auth.updateUser).not.toHaveBeenCalled();
  await act(async () => root.unmount());
});

it("recusa confirmação diferente sem chamar o provedor", async () => {
  auth.getSession.mockResolvedValue({ data: { session: { user: { id: "demo" } } }, error: null });
  host = document.createElement("div"); document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => root.render(<UserMenu name="Pessoa" onLogout={() => {}} />));
  await act(async () => host.querySelector<HTMLButtonElement>(".userMenuTrigger")!.click());
  await act(async () => [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("Alterar minha senha"))!.click());
  const inputs = host.querySelectorAll<HTMLInputElement>('input[type="password"]');
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  await act(async () => {
    setter.call(inputs[0], "senha-ficticia-123"); inputs[0].dispatchEvent(new Event("input", { bubbles: true }));
    setter.call(inputs[1], "outra-senha-123"); inputs[1].dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
  expect(host.textContent).toContain("As senhas não coincidem");
  expect(auth.updateUser).not.toHaveBeenCalled();
  await act(async () => root.unmount());
});
