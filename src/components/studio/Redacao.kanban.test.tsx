// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

const m = vi.hoisted(() => ({ list: vi.fn(), get: vi.fn(), fromTask: vi.fn(), toEmail: vi.fn(), save: vi.fn(), link: vi.fn(), targets: vi.fn(), submit: vi.fn() }));
vi.mock("../../app/contentOps", async (importOriginal) => ({
  ...(await importOriginal<Record<string, unknown>>()),
  listDocuments: m.list, getDocument: m.get, documentToEmail: m.toEmail, saveDocument: m.save,
}));
vi.mock("../../app/taskWork", async (importOriginal) => ({ ...(await importOriginal<Record<string, unknown>>()), createDocumentFromTask: m.fromTask, linkTaskWork: m.link, listRedacaoReviewTargets: m.targets, submitRedacaoReview: m.submit }));
// O seletor de tarefas já tem testes próprios: aqui entrega direto a tarefa escolhida.
vi.mock("../work/KanbanTaskStart", () => ({
  default: ({ actions }: { actions: (ctx: unknown, deliverable: string) => React.ReactNode }) =>
    <div>{actions({ task: { id: "t1", title: "Black Ruah" }, context: {}, brief_id: null }, "Legenda do Reels")}</div>,
}));
import Redacao from "./Redacao";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement;
afterEach(() => { host?.remove(); vi.clearAllMocks(); vi.restoreAllMocks(); });
const DOC = { id: "d1", title: "Black Ruah · Legenda do Reels", kind: "legenda", status: "rascunho", content_html: "<p>Texto pronto.</p>",
  content_text: "Texto pronto.", calendar_item_id: null, updated_at: new Date().toISOString() };
const button = (label: string) => [...host.querySelectorAll("button")].find((b) => b.textContent?.startsWith(label)) as HTMLButtonElement;

async function render() {
  m.list.mockResolvedValue({ documents: [] });
  m.get.mockResolvedValue({ document: DOC });
  host = document.createElement("div"); document.body.appendChild(host);
  await act(async () => createRoot(host).render(<Redacao canManage onOpenEmail={vi.fn()} />));
  await act(async () => {});
}

describe("Redação com o Kanban e o Enviar para…", () => {
  it("envia para revisão exatamente a versão salva do documento vinculado", async () => {
    m.fromTask.mockResolvedValue({ created: null, existing: [{ id: "d1", title: DOC.title }] });
    m.targets.mockResolvedValue({ targets: [{ task_id: "t1", requirement_id: "r1", link_id: "l1", task_title: "Job", requirement_title: "Legenda", content_role: "final" }] });
    m.submit.mockResolvedValue({ version: { id: "v1", version: 1 } });
    await render();
    await act(async () => button("Selecionar tarefa do Kanban").click());
    await act(async () => button("Começar em branco").click());
    await act(async () => button("Aprovação interna").click());
    await act(async () => { button("Enviar para aprovação interna").click(); await Promise.resolve(); });
    expect(m.submit).toHaveBeenCalledWith("t1", expect.objectContaining({ requirement_id: "r1", link_id: "l1", document_id: "d1", document_updated_at: DOC.updated_at }));
    expect(host.textContent).toContain("Versão enviada para aprovação interna");
  });
  it("cria o documento a partir da tarefa e abre ele", async () => {
    m.fromTask.mockResolvedValue({ created: { id: "d1", title: DOC.title, kind: "legenda" }, existing: [] });
    await render();
    await act(async () => button("Selecionar tarefa do Kanban").click());
    await act(async () => button("Escrever com a IA da marca").click());
    await act(async () => {});
    expect(m.fromTask).toHaveBeenCalledWith("t1", { mode: "ia", deliverable: "Legenda do Reels" });
    expect(m.get).toHaveBeenCalledWith("d1");
    expect(host.textContent).toContain("Documento criado a partir da tarefa");
  });

  it("manda o texto para o E-mail Marketing depois de confirmar", async () => {
    m.fromTask.mockResolvedValue({ created: null, existing: [{ id: "d1", title: DOC.title }] });
    m.toEmail.mockResolvedValue({ campaign: { id: "e1", name: DOC.title, status: "rascunho" } });
    await render();
    await act(async () => button("Selecionar tarefa do Kanban").click());
    await act(async () => button("Começar em branco").click());
    await act(async () => {});
    expect(host.textContent).toContain("já tem um documento");
    vi.spyOn(window, "confirm").mockReturnValue(true);
    await act(async () => button("E-mail Marketing").click());
    expect(m.toEmail).toHaveBeenCalledWith("d1");
    expect(host.textContent).toContain("criado no E-mail Marketing");
    expect(button("Abrir o E-mail Marketing")).toBeTruthy();
  });

  it("vincula explicitamente o documento aberto à tarefa selecionada", async () => {
    m.fromTask.mockResolvedValue({ created: null, existing: [{ id: "d1", title: DOC.title }] });
    m.link.mockResolvedValue({ ok: true });
    await render();
    await act(async () => button("Selecionar tarefa do Kanban").click());
    await act(async () => button("Começar em branco").click());
    await act(async () => button("Vincular documento à tarefa").click());
    await act(async () => button("Vincular este documento").click());
    expect(m.link).toHaveBeenCalledWith("t1", { module: "redacao", record_id: "d1", deliverable: "Legenda do Reels" });
    expect(host.textContent).toContain("Documento vinculado à tarefa");
  });

  it("mostra falha do vínculo sem informar sucesso", async () => {
    m.fromTask.mockResolvedValue({ created: null, existing: [{ id: "d1", title: DOC.title }] });
    m.link.mockRejectedValue(new Error("Não autorizado"));
    await render();
    await act(async () => button("Selecionar tarefa do Kanban").click());
    await act(async () => button("Começar em branco").click());
    await act(async () => button("Vincular documento à tarefa").click());
    await act(async () => button("Vincular este documento").click());
    expect(host.textContent).toContain("Não autorizado");
    expect(host.textContent).not.toContain("Documento vinculado à tarefa.");
  });
});
