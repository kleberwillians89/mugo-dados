// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
vi.mock("../app/WorkContext", () => ({ useWork: () => ({ clientId: "ruah", canRouteSocial: true, canRouteCalendar: true }) }));

const api = vi.hoisted(() => ({ listBriefs: vi.fn(), createBrief: vi.fn(), sendBrief: vi.fn(), briefTask: vi.fn(), forwardBriefToRedacao: vi.fn(), approveBrief: vi.fn(),
  updateBrief: vi.fn(), regenerateBrief: vi.fn() }));
vi.mock("../app/briefs", () => api);
vi.mock("../app/crm", async (original) => ({ ...(await original<typeof import("../app/crm")>()),
  listAssignees: vi.fn(async () => ({ available: true, people: [{ user_id: "u-liliu", name: "Liliu" }] })) }));
vi.mock("../app/activeClient", () => ({ getActiveClientId: () => "ruah", getActiveClientName: () => "Ruah" }));
vi.mock("../components/Shell", () => ({ default: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("../components/data/PageHeader", () => ({ default: () => null }));

import BriefingPage from "./BriefingPage";

const BRIEF = { id: "b1", status: "pronto", request: "BF de decant com 3 mil", created_at: "2026-11-11T20:00:00Z", created_side: "mugo", created_by_name: "Kleber",
  brief: { title: "Black Friday decant", summary: "Campanha de decant na BF.", objective: "Vender decants", deadline: "2026-11-27", goal: "120 pedidos",
    client_summary: "Vamos lançar a campanha até 27/11.", deliverables: ["4 Reels"], destinations: [{ key: "social_media", why: "Conteúdo do mês" }],
    roles: [{ role: "designer", what: "Capas dos Reels" }] }, destinations: {}, tasks: [], progress: { done: 0, total: 0 } };

let host: HTMLDivElement; let root: Root;
beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
});
afterEach(() => { act(() => root.unmount()); host.remove(); vi.clearAllMocks(); });
const btn = (label: string) => [...host.querySelectorAll("button")].find((b) => b.textContent === label) as HTMLButtonElement;
const show = async () => { await act(async () => { root.render(<BriefingPage />); }); await act(async () => {}); };

describe("Briefing", () => {
  it("encaminha briefing manual para tarefa de Social Media sem acionar IA e oferece as três ações", async () => {
    const manual = { ...BRIEF, brief: { ...BRIEF.brief, manual: true, destinations: [], roles: [] } };
    api.listBriefs.mockResolvedValue({ briefs: [manual], team: true, destinations: {}, roles: {} });
    api.briefTask.mockResolvedValue({ brief: { ...manual, tasks: [{ task_id: "t1", role: "social_media", name: "Liliu", at: "x" }] } });
    await show();
    const form = host.querySelector("[aria-label='Encaminhamento']")!;
    const [dest, role] = [...form.querySelectorAll("select")] as HTMLSelectElement[];
    await act(async () => { dest.value = "social_media"; dest.dispatchEvent(new Event("change", { bubbles: true })); });
    await act(async () => { role.value = "social_media"; role.dispatchEvent(new Event("change", { bubbles: true })); });
    const person = form.querySelector("select[aria-label='Responsável']") as HTMLSelectElement;
    await act(async () => { person.value = "u-liliu"; person.dispatchEvent(new Event("change", { bubbles: true })); });
    await act(async () => { btn("Confirmar encaminhamento").click(); });
    expect(api.sendBrief).not.toHaveBeenCalled();
    expect(api.briefTask).toHaveBeenCalled();
    expect(host.textContent).toContain("Criar nova Matriz");
    expect(host.textContent).toContain("Inserir em Matriz existente");
    expect(host.textContent).toContain("Inserir no Calendário");
  });
  it("equipe monta, leva para a Social Media e cria a tarefa da designer", async () => {
    api.listBriefs.mockResolvedValue({ briefs: [], team: true, destinations: {}, roles: {} });
    api.createBrief.mockResolvedValue({ brief: BRIEF });
    api.sendBrief.mockResolvedValue({ brief: { ...BRIEF, status: "distribuido", destinations: { social_media: { status: "feito", detail: "Esteira de agentes rodando com este foco", at: "x" } } } });
    api.briefTask.mockResolvedValue({ brief: { ...BRIEF, status: "distribuido", tasks: [{ task_id: "t1", role: "designer", name: "Liliu", at: "x" }] } });
    await show();
    const area = host.querySelector("#brief-request") as HTMLTextAreaElement;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(area, "BF de decant com 3 mil");
      area.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => { btn("Montar briefing").click(); });
    expect(api.createBrief).toHaveBeenCalledWith("BF de decant com 3 mil", []);
    expect(host.textContent).toContain("Vender decants");
    // Um só bloco: destino, responsável e prazo, já com a sugestão da IA escolhida.
    expect(host.textContent).toContain("Encaminhamento");
    expect(host.textContent).not.toContain("Levar para");
    expect(host.textContent).not.toContain("Quem faz o quê");
    const form = host.querySelector("[aria-label='Encaminhamento']") as HTMLElement;
    const [dest, role] = [...form.querySelectorAll("select")] as HTMLSelectElement[];
    expect(dest.value).toBe("social_media");
    expect(role.value).toBe("designer");
    expect(form.textContent).toContain("Conteúdo do mês");
    expect(btn("Confirmar encaminhamento").disabled).toBe(true);  // tem integrantes: escolhe quem faz
    const person = form.querySelector("select[aria-label='Responsável']") as HTMLSelectElement;
    await act(async () => { person.value = "u-liliu"; person.dispatchEvent(new Event("change", { bubbles: true })); });
    const due = form.querySelector("input[type=date]") as HTMLInputElement;
    expect(due.value).toBe("2026-11-27");
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(due, "2026-11-25");
      due.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => { btn("Confirmar encaminhamento").click(); });
    expect(api.sendBrief).toHaveBeenCalledWith("b1", "social_media");
    expect(api.briefTask).toHaveBeenCalledWith("b1", { role: "designer", assignee_user_id: "u-liliu", assignee_name: "Liliu", due_date: "2026-11-25", note: null });
    expect(host.textContent).toContain("Encaminhado: Social Media + tarefa de Liliu");
    expect(host.textContent).toContain("Tarefa de Liliu");
    expect(due.value).toBe("2026-11-25");
    expect(person.value).toBe("u-liliu");
  });

  it("encaminha só para a tela, sem criar tarefa, e o destino que falhou pode ser repetido", async () => {
    api.listBriefs.mockResolvedValue({ briefs: [BRIEF], team: true, destinations: {}, roles: {} });
    api.sendBrief.mockResolvedValueOnce({ brief: { ...BRIEF, destinations: { midia_on: { status: "falhou", detail: "Sem conta de anúncios", at: "x" } } } });
    await show();
    const form = host.querySelector("[aria-label='Encaminhamento']") as HTMLElement;
    const [dest, role] = [...form.querySelectorAll("select")] as HTMLSelectElement[];
    await act(async () => { dest.value = "midia_on"; dest.dispatchEvent(new Event("change", { bubbles: true })); });
    await act(async () => { role.value = ""; role.dispatchEvent(new Event("change", { bubbles: true })); });
    await act(async () => { btn("Confirmar encaminhamento").click(); });
    expect(api.sendBrief).toHaveBeenCalledWith("b1", "midia_on");
    expect(api.briefTask).not.toHaveBeenCalled();
    expect(host.textContent).toContain("Sem conta de anúncios");
    expect(btn("Tentar de novo")).toBeTruthy();
    expect(host.textContent).toContain("Não foi possível levar para Mídia On");
    expect(host.textContent).not.toContain("✓ Encaminhado");
  });

  it("encaminha Redação e tarefa pela operação vinculada", async () => {
    api.listBriefs.mockResolvedValue({ briefs: [BRIEF], team: true, destinations: {}, roles: {} });
    api.forwardBriefToRedacao.mockResolvedValue({ brief: BRIEF, task_id: "t1", document_id: "d1" });
    await show();
    const form = host.querySelector("[aria-label='Encaminhamento']") as HTMLElement;
    const dest = form.querySelector("select") as HTMLSelectElement;
    await act(async () => { dest.value = "redacao"; dest.dispatchEvent(new Event("change", { bubbles: true })); });
    const person = form.querySelector("select[aria-label='Responsável']") as HTMLSelectElement;
    await act(async () => { person.value = "u-liliu"; person.dispatchEvent(new Event("change", { bubbles: true })); });
    await act(async () => { btn("Confirmar encaminhamento").click(); });
    expect(api.forwardBriefToRedacao).toHaveBeenCalledWith("b1", expect.objectContaining({ role: "designer", assignee_user_id: "u-liliu" }));
    expect(api.sendBrief).not.toHaveBeenCalled();
    expect(api.briefTask).not.toHaveBeenCalled();
  });

  it("cliente vê só a versão curta e o andamento", async () => {
    api.listBriefs.mockResolvedValue({ team: false, destinations: {}, roles: {}, briefs: [{ id: "b1", status: "distribuido", request: "Quero BF",
      created_at: "2026-11-11T20:00:00Z", created_side: "cliente", brief: { title: "Black Friday decant", client_summary: "Vamos lançar a campanha até 27/11.",
        deadline: "2026-11-27", goal: "120 pedidos" }, progress: { done: 1, total: 3 } }] });
    await show();
    expect(host.textContent).toContain("Vamos lançar a campanha até 27/11.");
    expect(host.textContent).toContain("1 de 3 entregas concluídas");
    expect(host.querySelector(".briefDestinations")).toBeNull();
    expect(btn("Enviar pedido")).toBeTruthy();
  });
  it("sem IA, o pedido vira briefing manual com aviso e botão para completar", async () => {
    const manual = { ...BRIEF, brief: { title: "BF de decant com 3 mil", summary: "BF de decant com 3 mil", destinations: [], roles: [],
      manual: true, manual_reason: "A IA está desligada para esta empresa. Siga no modo manual." } };
    api.listBriefs.mockResolvedValue({ briefs: [manual], team: true, destinations: {}, roles: {} });
    await show();
    expect(host.textContent).toContain("A IA está desligada para esta empresa");
    expect(host.textContent).toContain("O pedido foi salvo como briefing");
    await act(async () => { btn("Completar à mão").click(); });
    expect(host.querySelector(".briefEdit")).not.toBeNull();
    expect(host.textContent).not.toContain("O pedido foi salvo como briefing");
  });
});
