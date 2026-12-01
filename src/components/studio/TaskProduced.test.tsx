// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

const m = vi.hoisted(() => ({ list: vi.fn(), requirements: vi.fn(), assign: vi.fn(), complete: vi.fn(), legacy: vi.fn() }));
vi.mock("../../app/taskWork", () => ({ listProduced: m.list, listTaskRequirements: m.requirements,
  assignTaskDeliverable: m.assign, setTaskRequirementCompletion: m.complete, setProducedCompletion: m.legacy }));
import TaskProduced from "./TaskProduced";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement;
afterEach(() => { host?.remove(); vi.clearAllMocks(); window.history.replaceState({}, "", "/"); });

describe("Ir para o job", () => {
  it("informa falha de aprovação pendente sem marcar o requisito como concluído", async () => {
    m.list.mockResolvedValue({ items: [{ link_id: "l1", module: "redacao", module_label: "Redação", record_id: "d1", name: "Texto", removed: false, route: "redacao" }] });
    m.requirements.mockResolvedValue({ requirements: [{ id: "r1", title: "Legenda", approval_required: true, completed_at: null }] });
    m.complete.mockRejectedValue(new Error("Aprove a versão atual"));
    host = document.createElement("div"); document.body.appendChild(host);
    await act(async () => createRoot(host).render(<TaskProduced taskId="t1" canComplete />));
    const button = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("Concluir requisito"))!;
    await act(async () => button.click());
    expect(m.complete).toHaveBeenCalledWith("t1", "r1", true);
    expect(host.textContent).toContain("Aprove a versão atual");
    expect(host.textContent).toContain("Concluir requisito");
  });

  it("associa explicitamente o conteúdo sem classificar automaticamente", async () => {
    m.list.mockResolvedValue({ items: [{ link_id: "l1", module: "redacao", module_label: "Redação", record_id: "d1",
      deliverable: "Legenda", name: "Texto", removed: false, route: "redacao", query: "doc=d1" }] });
    m.requirements.mockResolvedValue({ requirements: [] });
    m.assign.mockResolvedValue({ requirement: { id: "r1" } });
    host = document.createElement("div"); document.body.appendChild(host);
    await act(async () => createRoot(host).render(<TaskProduced taskId="t1" canComplete />));
    expect(m.assign).not.toHaveBeenCalled();
    const button = (label: string) => [...host.querySelectorAll("button")].find((b) => b.textContent?.includes(label))!;
    await act(async () => button("Associar a entregável obrigatório").click());
    await act(async () => button("Confirmar associação").click());
    expect(m.assign).toHaveBeenCalledWith("t1", expect.objectContaining({ link_id: "l1", title: "Legenda", content_role: "final" }));
  });

  it("lista o que foi produzido e abre cada item no lugar dele", async () => {
    m.list.mockResolvedValue({ task_id: "t1", items: [
      { module: "email_marketing", module_label: "E-mail Marketing", record_id: "e1", deliverable: "E-mail Black", created_at: null,
        name: "Black começa", removed: false, status: "Rascunho", route: "email_marketing", query: "campanha=e1" },
      { module: "redacao", module_label: "Redação", record_id: "d2", deliverable: "", created_at: null,
        name: "Removido", removed: true, status: "", route: null, query: null },
    ] });
    host = document.createElement("div"); document.body.appendChild(host);
    await act(async () => createRoot(host).render(<TaskProduced taskId="t1" />));
    await act(async () => {});
    expect(host.textContent).toContain("Produzido a partir desta tarefa");
    const [email, removed] = [...host.querySelectorAll("button")];
    expect(removed.disabled).toBe(true);
    await act(async () => email.click());
    expect(window.location.pathname + window.location.search).toBe("/email-marketing?campanha=e1");
  });

  it("sem nada produzido, não aparece", async () => {
    m.list.mockResolvedValue({ task_id: "t1", items: [] });
    host = document.createElement("div"); document.body.appendChild(host);
    await act(async () => createRoot(host).render(<TaskProduced taskId="t1" />));
    await act(async () => {});
    expect(host.innerHTML).toBe("");
  });
});
