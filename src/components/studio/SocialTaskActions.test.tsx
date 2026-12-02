// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
const mock = vi.hoisted(() => ({ route: vi.fn(), matrices: vi.fn() }));
const access = vi.hoisted(() => ({ clientId: "tenant-a", canRouteSocial: true, canRouteCalendar: true }));
vi.mock("../../app/WorkContext", () => ({ useWork: () => access }));
vi.mock("../../app/taskWork", () => ({ routeSocialTask: mock.route }));
vi.mock("../../app/contentOps", () => ({ listMatrices: mock.matrices }));
vi.mock("../../app/activeClient", () => ({ getActiveClientId: () => "tenant-a" }));
import SocialTaskActions from "./SocialTaskActions";
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement; let root: ReturnType<typeof createRoot>;
function button(text: string) { return [...host.querySelectorAll("button")].find((b) => b.textContent === text)!; }
beforeEach(() => { host = document.createElement("div"); document.body.append(host); root = createRoot(host); sessionStorage.clear(); access.clientId = "tenant-a"; access.canRouteSocial = true; access.canRouteCalendar = true;
  mock.matrices.mockResolvedValue({ matrices: [{ id: "m1", status: "ativa", week_start: "2027-01-01" }, { id: "m2", status: "arquivada" }] });
  mock.route.mockResolvedValue({ id: "result", opportunity_id: "pauta" }); });
afterEach(() => { act(() => root.unmount()); host.remove(); vi.clearAllMocks(); window.history.replaceState({}, "", "/"); });
async function show(canCalendar = true) { access.canRouteCalendar = canCalendar; await act(async () => root.render(<SocialTaskActions taskId="task-a" />)); }
async function click(text: string) { await act(async () => { button(text).click(); await Promise.resolve(); }); }

describe("encaminhamento de Social Media", () => {
  it("seleciona a única matriz ativa e recupera falha de carregamento sem recarregar a página", async () => {
    mock.matrices.mockRejectedValueOnce(new Error("Failed to fetch"));
    await show(); await click("Inserir em Matriz existente");
    expect(host.textContent).toContain("Não foi possível carregar as matrizes");
    expect(button("Confirmar").disabled).toBe(true);
    await click("Tentar novamente");
    expect(host.querySelector("select")!.value).toBe("m1");
    await click("Confirmar");
    expect(mock.route).toHaveBeenCalledWith("task-a", expect.objectContaining({ matrix_id: "m1" }));
  });
  it("distingue lista vazia de falha de carregamento", async () => {
    mock.matrices.mockResolvedValue({ matrices: [] });
    await show(); await click("Inserir em Matriz existente");
    expect(host.textContent).toContain("Nenhuma matriz ativa");
    expect(button("Confirmar").disabled).toBe(true);
    expect(button("Criar nova Matriz").disabled).toBe(false);
  });
  it("cria matriz com a tarefa e abre a pauta", async () => {
    await show(); await click("Criar nova Matriz"); await click("Confirmar");
    expect(mock.route).toHaveBeenCalledWith("task-a", expect.objectContaining({ action: "new_matrix", operation_id: expect.any(String) }));
    expect(window.location.search).toContain("matriz=result"); expect(window.location.search).toContain("pauta=pauta");
  });
  it("oferece somente matrizes ativas e encaminha a seleção", async () => {
    await show(); await click("Inserir em Matriz existente");
    const select = host.querySelector("select")!; expect(select.options.length).toBe(2);
    await act(async () => { select.value = "m1"; select.dispatchEvent(new Event("change", { bubbles: true })); });
    await click("Confirmar"); expect(mock.route).toHaveBeenCalledWith("task-a", expect.objectContaining({ action: "existing_matrix", matrix_id: "m1" }));
  });
  it("escolhe data para calendário e oculta ação sem permissão", async () => {
    await show(false); expect(button("Inserir no Calendário")).toBeUndefined();
    access.canRouteCalendar = true; await act(async () => root.render(<SocialTaskActions taskId="task-a" />)); await click("Inserir no Calendário");
    const input = host.querySelector<HTMLInputElement>('input[type="date"]')!;
    await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "2027-01-10"); input.dispatchEvent(new Event("input", { bubbles: true })); input.dispatchEvent(new Event("change", { bubbles: true })); });
    await click("Confirmar"); expect(mock.route).toHaveBeenCalledWith("task-a", expect.objectContaining({ action: "calendar", scheduled_date: "2027-01-10" }));
    expect(window.location.search).toContain("data=2027-01-10");
  });
  it("oculta ações para a empresa errada ou sem permissão e permite somente Calendário", async () => {
    access.canRouteSocial = false; access.canRouteCalendar = false;
    await act(async () => root.render(<SocialTaskActions taskId="task-a" />));
    expect(host.textContent).not.toContain("Criar nova Matriz"); expect(host.textContent).not.toContain("Inserir no Calendário");
    access.canRouteCalendar = true;
    await act(async () => root.render(<SocialTaskActions taskId="task-a" />));
    expect(button("Criar nova Matriz")).toBeUndefined(); expect(button("Inserir no Calendário")).toBeTruthy();
    access.clientId = "outro-tenant";
    await act(async () => root.render(<SocialTaskActions taskId="task-a" />));
    expect(button("Inserir no Calendário")).toBeUndefined();
  });
  it("reusa operação após erro sem duplicar", async () => {
    mock.route.mockRejectedValueOnce(new Error("Conexão falhou")).mockResolvedValueOnce({ id: "m1", opportunity_id: "p1" });
    await show(); await click("Criar nova Matriz"); await click("Confirmar"); expect(host.textContent).toContain("Conexão falhou");
    await click("Confirmar"); expect(mock.route.mock.calls[0][1].operation_id).toBe(mock.route.mock.calls[1][1].operation_id);
  });
});
