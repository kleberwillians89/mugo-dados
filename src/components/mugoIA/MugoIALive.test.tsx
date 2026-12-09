// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ http: vi.fn() }));
vi.mock("../../app/api", async (original) => ({ ...(await original<typeof import("../../app/api")>()), http: api.http }));
import { ApiError } from "../../app/api";
import { askMugoIA, type MugoIAReview } from "../../app/studio";
import { liveText } from "./live";
import MugoIAActions from "./MugoIAActions";
import { usePublishOpenItem } from "./openItem";

const sse = (...parts: string[]) => new Response(new ReadableStream({ start(c) { parts.forEach((p) => c.enqueue(new TextEncoder().encode(p))); c.close(); } }));

describe("resposta ao vivo", () => {
  afterEach(() => vi.clearAllMocks());
  it("mostra o texto chegando, mesmo picado, e devolve o resultado", async () => {
    api.http.mockResolvedValue(sse(': ping\n\ndata: {"type":"status","text":"Consul', 'tando"}\n\ndata: {"type":"delta","text":"Ol"}\n\ndata: {"type":"delta","text":"á"}\n\n', 'data: {"type":"done","result":{"answer":"Olá"}}\n\n'));
    let live = { status: "", text: "" };
    const out = await askMugoIA("oi", "goals", {}, (e) => { live = liveText(live, e); });
    expect([out.answer, live]).toEqual(["Olá", { status: "Consultando", text: "Olá" }]);
    expect(liveText(live, { type: "reset" }).text).toBe("");
  });
  it("servidor antigo: volta à resposta inteira; outro erro não repete a pergunta", async () => {
    api.http.mockRejectedValueOnce(new ApiError("x", { status: 404, code: "HTTP_404", retryable: false })).mockResolvedValueOnce({ answer: "inteira" });
    expect((await askMugoIA("oi", undefined, {}, () => undefined)).answer).toBe("inteira");
    api.http.mockReset().mockRejectedValue(new ApiError("limite", { status: 429, code: "HTTP_429", retryable: true }));
    await expect(askMugoIA("oi", undefined, {}, () => undefined)).rejects.toThrow("limite");
    expect(api.http).toHaveBeenCalledTimes(1);
  });
  it("conexão cortada e erro do servidor viram mensagem clara", async () => {
    api.http.mockResolvedValueOnce(sse('data: {"type":"delta","text":"O"}\n\n'));
    await expect(askMugoIA("oi", undefined, {}, () => undefined)).rejects.toThrow("conexão caiu");
    api.http.mockResolvedValueOnce(sse('data: {"type":"error","message":"IA sem crédito"}\n\n'));
    await expect(askMugoIA("oi", undefined, {}, () => undefined)).rejects.toThrow("IA sem crédito");
  });
});

describe("revisar proposta", () => {
  let host: HTMLDivElement; let root: Root;
  const review: MugoIAReview = { tipo: "planejamento", id: "p1", titulo: "Verão", status: "proposta", campos: [
    { campo: "strategy", rotulo: "Estratégia", antes: ["antiga"], depois: ["nova"], motivo: "mais foco" }, { campo: "risks", rotulo: "Riscos", antes: [], depois: ["frio"], motivo: "" }] };
  beforeEach(() => { (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true; host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
  afterEach(() => { act(() => root.unmount()); host.remove(); vi.clearAllMocks(); });
  const click = async (label: string) => act(async () => { [...host.querySelectorAll("button")].find((b) => b.textContent?.includes(label))!.click(); });
  function Page({ pending = false, onMeta = () => undefined }: { pending?: boolean; onMeta?: () => void }) {
    usePublishOpenItem("planejamento", "p1", "Verão", pending);
    return <MugoIAActions messageId="m1" meta={{ revisao: review }} canCreate onMeta={onMeta} />;
  }
  it("mostra antes e depois e aplica só o escolhido", async () => {
    const onMeta = vi.fn(); const changed = vi.fn();
    window.addEventListener("mugo:item-changed", changed);
    api.http.mockResolvedValue({ revisao: { ...review, status: "aplicada", aplicados: ["strategy"] } });
    await act(async () => root.render(<Page onMeta={onMeta} />));
    expect(host.textContent).not.toContain("antiga");
    await click("Revisar proposta");
    for (const t of ["antiga", "nova", "mais foco", "vazio"]) expect(host.textContent).toContain(t);
    expect(api.http).not.toHaveBeenCalled();
    await act(async () => { host.querySelectorAll<HTMLInputElement>("input")[1].click(); });
    await click("Aplicar 1 mudança");
    expect(JSON.parse(api.http.mock.calls[0][1].body)).toEqual({ fields: ["strategy"] });
    expect(onMeta).toHaveBeenCalledOnce(); expect(changed).toHaveBeenCalledOnce();
    window.removeEventListener("mugo:item-changed", changed);
  });
  it("não aplica por cima de edição não salva", async () => {
    await act(async () => root.render(<Page pending />));
    await click("Revisar proposta");
    expect(host.textContent).toContain("alterações não salvas");
    expect([...host.querySelectorAll("button")].find((b) => b.textContent?.startsWith("Aplicar"))!.disabled).toBe(true);
  });
});
