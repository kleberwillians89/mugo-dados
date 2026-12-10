// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const studio = vi.hoisted(() => ({ listMugoIAConversations: vi.fn(), getMugoIA: vi.fn(), askMugoIA: vi.fn(), uploadMugoIAAttachment: vi.fn(), clearMugoIA: vi.fn(), addKnowledgeFacts: vi.fn() }));
vi.mock("../app/studio", async (original) => ({ ...(await original<typeof import("../app/studio")>()), ...studio }));
vi.mock("../app/activeClient", async (original) => ({ ...(await original<typeof import("../app/activeClient")>()), getActiveClientName: () => "Ruah" }));
vi.mock("../components/Shell", () => ({ default: ({ children }: { children: unknown }) => <div>{children as never}</div> }));

import MugoIA from "./MugoIA";

const THREAD = "75c8a09f-d152-43e9-9cf1-b2b19df3071c";
const existingConversation = () => studio.listMugoIAConversations.mockResolvedValue({
  conversations: [{ id: THREAD, title: "Conversa anterior", updated_at: "2026-12-09" }], has_more: false,
});

let host: HTMLDivElement; let root: Root;
beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  studio.listMugoIAConversations.mockResolvedValue({ conversations: [], has_more: false });
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
});
afterEach(() => { act(() => root.unmount()); host.remove(); vi.clearAllMocks(); });
const btn = (label: string) => [...host.querySelectorAll("button")].find((b) => b.textContent?.trim() === label) as HTMLButtonElement;

describe("Mugoverso IA", () => {
  it("responde com fontes, lacunas e próximas perguntas", async () => {
    studio.getMugoIA.mockResolvedValue({ messages: [] });
    studio.askMugoIA.mockResolvedValue({ ok: true, id: "m1", answer: "Índice 71: saudável.", on_topic: true, sources: ["Saúde da marca", "Concorrentes"],
      new_facts: ["Não fazemos desconto em dezembro"], follow_ups: ["E os concorrentes?"], coverage: { read: ["Saúde da marca"], gaps: ["sem_metas_no_mes"] } });
    studio.addKnowledgeFacts.mockResolvedValue({});
    await act(async () => { root.render(<MugoIA canManage isAgency />); });
    expect(host.textContent).toContain("Quais alertas e tarefas abertas pedem atenção?");  // sugestão da equipe
    await act(async () => { btn("Como está a saúde da marca e o que o público anda falando?").click(); });
    expect(studio.askMugoIA).toHaveBeenCalledWith("Como está a saúde da marca e o que o público anda falando?", undefined, { conversationId: expect.any(String), attachments: [] }, expect.any(Function));
    expect(host.textContent).toContain("Índice 71: saudável.");
    expect(host.querySelector(".miaChips")?.textContent).toBe("Com base emSaúde da marcaConcorrentes");
    expect(host.querySelector(".miaChips.is-gap")?.textContent).toBe("Sem dado agorametas do mês");
    await act(async () => { btn("Guardar na memória da marca").click(); });
    expect(studio.addKnowledgeFacts).toHaveBeenCalledWith(["Não fazemos desconto em dezembro"]);
    studio.askMugoIA.mockResolvedValue({ ok: true, id: "m2", answer: "A Marca X lançou um perfume.", on_topic: true, sources: [], new_facts: [], follow_ups: [], coverage: { read: [], gaps: [] } });
    await act(async () => { btn("E os concorrentes?").click(); });
    expect(studio.askMugoIA).toHaveBeenLastCalledWith("E os concorrentes?", undefined, studio.askMugoIA.mock.calls[0][2], expect.any(Function));
    expect(host.textContent).toContain("A Marca X lançou um perfume.");
  });

  it("cliente vê sugestões dele e não guarda fatos", async () => {
    existingConversation();
    studio.getMugoIA.mockResolvedValue({ messages: [{ id: "a", role: "assistant", content: "Oi", meta: { new_facts: ["x"] } }] });
    await act(async () => { root.render(<MugoIA canManage={false} isAgency={false} />); });
    expect(host.textContent).not.toContain("Guardar na memória da marca");
    await act(async () => { btn("Nova conversa").click(); });
    expect(studio.clearMugoIA).not.toHaveBeenCalled();
    expect(host.textContent).toContain("Conversa anterior");
    const history = host.querySelector("select")!;
    await act(async () => {
      history.value = THREAD;
      history.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(studio.getMugoIA).toHaveBeenLastCalledWith(THREAD);
    expect(host.textContent).toContain("Oi");
  });

  it("formata a resposta: parágrafos, lista e o bloco do que fazer agora", async () => {
    existingConversation();
    studio.getMugoIA.mockResolvedValue({ messages: [{ id: "a", role: "assistant", content:
      "Kleber, a marca está muito bem vista.\n\n- 36 menções, 97% positivas\n- elogios ao conteúdo\n\nO que eu faria agora: aproveitar a Black November." }] });
    await act(async () => { root.render(<MugoIA canManage isAgency />); });
    expect(host.querySelector(".miaAnswer p")?.textContent).toBe("Kleber, a marca está muito bem vista.");
    expect(host.querySelectorAll(".miaAnswer > ul li")).toHaveLength(2);
    expect(host.querySelector(".miaAction")?.textContent).toBe("O que eu faria agoraaproveitar a Black November.");
  });

  it("'O que eu faria agora' no meio do parágrafo também vira bloco", async () => {
    existingConversation();
    studio.getMugoIA.mockResolvedValue({ messages: [{ id: "a", role: "assistant", content: "Vendeu bem. O que eu faria agora: pedir o relatório diário." }] });
    await act(async () => { root.render(<MugoIA canManage isAgency />); });
    expect(host.querySelector(".miaAnswer p")?.textContent).toBe("Vendeu bem.");
    expect(host.querySelector(".miaAction")?.textContent).toBe("O que eu faria agorapedir o relatório diário.");
  });

  it("envia um anexo sem exigir texto e mostra o arquivo salvo", async () => {
    studio.askMugoIA.mockResolvedValue({ ok: true, id: "a1", user_message_id: "u1", answer: "Li o PDF.",
      on_topic: false, sources: [], new_facts: [], follow_ups: [], coverage: { read: [], gaps: [] } });
    await act(async () => { root.render(<MugoIA canManage isAgency />); });
    const picker = host.querySelector<HTMLInputElement>('input[type="file"]')!;
    const file = new File(["PDF"], "resumo.pdf", { type: "application/pdf" });
    Object.defineProperty(picker, "files", { value: [file] });
    await act(async () => { picker.dispatchEvent(new Event("change", { bubbles: true })); });
    const send = host.querySelector<HTMLButtonElement>('button[aria-label="Perguntar"]')!;
    await act(async () => { send.click(); });
    await vi.waitFor(() => expect(studio.askMugoIA).toHaveBeenCalledWith("", undefined, {
      conversationId: expect.any(String), attachments: [{ name: "resumo.pdf", data: "UERG" }],
    }, expect.any(Function)));
    expect(btn("resumo.pdf")).toBeTruthy();
    expect(host.textContent).toContain("Li o PDF.");
  });

  it("mostra o limite de 100 MB e envia arquivos grandes como referências", async () => {
    const file = new File(["PDF"], "catalogo.pdf", { type: "application/pdf" });
    const size = 100 * 1024 * 1024;
    Object.defineProperty(file, "size", { value: size });
    const attachment = { name: file.name, upload_id: THREAD, size_bytes: size };
    studio.uploadMugoIAAttachment.mockResolvedValue(attachment);
    studio.askMugoIA.mockResolvedValue({ ok: true, id: "a1", answer: "Li o PDF." });

    await act(async () => { root.render(<MugoIA canManage isAgency />); });
    expect(host.querySelector("#mia-attachment-formats")?.textContent).toContain("PDF, PNG e JPG · até 3 arquivos · 100 MB");
    const picker = host.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(picker, "files", { value: [file] });
    await act(async () => { picker.dispatchEvent(new Event("change", { bubbles: true })); });
    await act(async () => { host.querySelector<HTMLButtonElement>('button[aria-label="Perguntar"]')!.click(); });
    expect(studio.uploadMugoIAAttachment).toHaveBeenCalledWith(file);
    expect(studio.askMugoIA).toHaveBeenCalledWith("", undefined, { conversationId: expect.any(String), attachments: [attachment] }, expect.any(Function));
  });

  it("erro devolve a pergunta para a caixa", async () => {
    studio.getMugoIA.mockResolvedValue({ messages: [] });
    studio.askMugoIA.mockRejectedValue(new Error("Muitas perguntas agora."));
    await act(async () => { root.render(<MugoIA canManage isAgency />); });
    await act(async () => { btn("O que os concorrentes fizeram nas últimas semanas?").click(); });
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("Muitas perguntas agora.");
    expect((host.querySelector("textarea") as HTMLTextAreaElement).value).toBe("O que os concorrentes fizeram nas últimas semanas?");
  });
});
