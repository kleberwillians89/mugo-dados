// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const s = vi.hoisted(() => ({ contacts: [] as { id: string; name: string; phone: string; role: null; receives: string[]; is_primary: boolean }[], createContact: vi.fn(), sendForApproval: vi.fn(), updateItem: vi.fn(), batchItems: null as null | Record<string,unknown>[] }));
vi.mock("../app/activeClient", () => ({ getActiveClientId: () => "c1", getActiveClientName: () => "Origami" }));
vi.mock("../components/Shell", () => ({ default: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("../components/studio/MeetingsStrip", () => ({ default: () => null }));
vi.mock("../app/media", async (o) => ({ ...(await o<object>()), getPlan: () => Promise.resolve(null) }));
vi.mock("../app/studio", async (o) => {
  const real = await o<typeof import("../app/studio")>();
  const now = new Date(); const next = new Date(now.getFullYear(), now.getMonth(), 15, 12); // o Calendário abre no mês de hoje
  const month = `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, "0")}-01`;
  const item = { id: "i1", client_id: "c1", month, scheduled_at: next.toISOString(), format: "reels", title: "Bastidores", caption: "", status: "rascunho", origin: "manual" };
  return { ...real,
    getCalendar: () => Promise.resolve({ items: s.batchItems || [item] }),
    getPipeline: () => Promise.resolve({ items: (s.batchItems || [item]).map(i=>({...i,stage: "stage" in i ? i.stage : i.status==="em_revisao"?"revisao_interna":i.status==="rejeitado"?"ajuste":i.status})) }), getBrandProfile: () => Promise.resolve({ profile: null }),
    getProfileSuggestion: () => Promise.resolve({ suggestion: null }),
    listContacts: () => Promise.resolve({ contacts: s.contacts, whatsapp_channel: "mugozap" }),
    createContact: s.createContact, sendForApproval: s.sendForApproval, updateCalendarItem: s.updateItem };
});
import Calendar from "./Calendar";

let root: ReturnType<typeof createRoot>, node: HTMLDivElement;
beforeEach(() => {
  s.batchItems=null; s.contacts = []; s.createContact.mockReset(); s.sendForApproval.mockReset(); s.updateItem.mockReset();
  s.createContact.mockResolvedValue({ contact: { id: "new", name: "Kleber", phone: "5511972769605", role: null, receives: ["conteudo"], is_primary: true } });
  s.sendForApproval.mockResolvedValue({ request_id: "r1", link: "https://x/aprovar/t", whatsapp_url: "https://wa.me/x", whatsapp_text: "oi", whatsapp: { status: "enviado", text: "oi" } });
  node = document.createElement("div"); document.body.append(node); root = createRoot(node);
});
afterEach(() => { act(() => root.unmount()); node.remove(); window.history.replaceState({}, "", "/"); });

const btn = (label: string) => [...document.querySelectorAll("button")].find((b) => b.textContent === label)!;
function type(label: string, value: string) {
  const input = [...document.querySelectorAll("label")].find((l) => l.textContent?.startsWith(label))!.querySelector("input")!;
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  setter.call(input, value); input.dispatchEvent(new Event("input", { bubbles: true }));
}
async function openAndSend(name: string, phone: string) {
  await act(async () => root.render(<Calendar canManage isAgency />));
  await act(async () => btn("Enviar ao cliente").click());
  await act(async () => { type("Nome do contato", name); type("WhatsApp", phone); });
  await act(async () => { document.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
}

test("contato digitado na hora vira contato e a mensagem sai pelo WhatsApp da Mugô", async () => {
  await openAndSend("Kleber", "11972769605");
  expect(s.createContact).toHaveBeenCalledWith({ name: "Kleber", phone: "11972769605", receives: ["conteudo"], is_primary: true });
  expect(s.sendForApproval).toHaveBeenCalledWith(expect.objectContaining({ contact_id: "new", send_whatsapp: true }));
  expect(document.body.textContent).toContain("Enviado pelo WhatsApp da Mugô");
});

test("número que já é contato não duplica", async () => {
  s.contacts = [{ id: "old", name: "Ana", phone: "5511972769605", role: null, receives: ["financeiro"], is_primary: false }];
  await openAndSend("Kleber", "(11) 97276-9605");
  expect(s.createContact).not.toHaveBeenCalled();
  expect(s.sendForApproval).toHaveBeenCalledWith(expect.objectContaining({ contact_id: "old", send_whatsapp: true }));
});

test("abre pauta pelo link direto e permite salvar plataforma e formato", async () => {
  window.history.replaceState({}, "", "/calendario?item=i1&data=2027-01-10");
  s.updateItem.mockResolvedValue({ item: { id: "i1", title: "Bastidores", channel: "linkedin", format: "carrossel", status: "rascunho", month: "2027-01-01", scheduled_at: "2027-01-10T12:00:00-03:00" } });
  await act(async () => { root.render(<Calendar canManage isAgency />); await Promise.resolve(); });
  const platform = document.querySelector<HTMLInputElement>('input[name="post-primary-platform"][value="linkedin"]')!;
  expect(platform).toBeTruthy();
  await act(async () => platform.click());
  const format = [...document.querySelectorAll("label")].find((x) => x.textContent?.startsWith("Formato"))!.querySelector("select")!;
  await act(async () => { format.value = "carrossel"; format.dispatchEvent(new Event("change", { bubbles: true })); });
  await act(async () => { btn("Salvar alterações").click(); await Promise.resolve(); });
  expect(s.updateItem).toHaveBeenCalledWith("i1", expect.objectContaining({ channel: "linkedin", format: "carrossel" }));
});

test("envia rascunhos do mês inclusive sem arte à revisão interna, sem enviar ao cliente", async()=>{
  const now=new Date();const month=now.getFullYear()+"-"+String(now.getMonth()+1).padStart(2,"0")+"-01";
  const row={client_id:"c1",month,scheduled_at:new Date(now.getFullYear(),now.getMonth(),15,12).toISOString(),format:"imagem",title:"Peça",status:"rascunho",art_url:"https://example.test/arte.jpg",caption_draft:"Legenda",updated_at:"2026-12-05T12:00:00Z"};
  s.batchItems=[{...row,id:"ready"},{...row,id:"incomplete",art_url:""},{...row,id:"approved",status:"aprovado"},{...row,id:"review",status:"em_revisao"},{...row,id:"story",format:"stories",caption_draft:""},{...row,id:"old",month:"2020-01-01"},{...row,id:"changed",status:"rejeitado"}];
  s.updateItem.mockImplementation(async(id:string)=>{if(id==="changed")throw new Error("conflito");return {item:{...row,id,status:"em_revisao"}}});
  const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
  try{
    await act(async()=>root.render(<Calendar canManage isAgency embedded compact/>));
    expect(btn("Enviar para Aprovação Interna").disabled).toBe(false);
    await act(async()=>btn("Enviar para Aprovação Interna").click());
    expect(s.updateItem.mock.calls.map(c=>c[0])).toEqual(["ready","incomplete","story","changed"]);
    expect(s.updateItem).toHaveBeenCalledWith("ready",{status:"em_revisao",expected_review_revision:row.updated_at});
    expect(s.sendForApproval).not.toHaveBeenCalled();
    expect(s.createContact).not.toHaveBeenCalled();
    expect(node.textContent).toContain("4 em Aprovação Interna (3 encaminhadas agora, 1 já em revisão)");
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining("calendário completo"));
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining("(6 peças)"));
    expect(node.textContent).toContain("1 não confirmada(s)");
  }finally{confirm.mockRestore();}
});

test("calendário completo inclui 14 peças já em revisão e reenvia só o ajuste pendente",async()=>{
  const now=new Date(), month=now.getFullYear()+"-"+String(now.getMonth()+1).padStart(2,"0")+"-01";
  const row={client_id:"c1",month,scheduled_at:new Date(now.getFullYear(),now.getMonth(),15,12).toISOString(),format:"imagem",title:"Tema",updated_at:"2026-12-05T12:00:00Z"};
  s.batchItems=[...Array.from({length:14},(_,n)=>({...row,id:"r"+n,status:"em_revisao"})),{...row,id:"adjustment",status:"rejeitado"}];
  s.updateItem.mockResolvedValue({item:{...row,id:"adjustment",status:"em_revisao"}});
  const confirm=vi.spyOn(window,"confirm").mockReturnValue(true);
  try{
    await act(async()=>root.render(<Calendar canManage isAgency embedded compact/>));
    await act(async()=>btn("Enviar para Aprovação Interna").click());
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining("(15 peças)"));
    expect(s.updateItem).toHaveBeenCalledTimes(1);
    expect(s.updateItem).toHaveBeenCalledWith("adjustment",{status:"em_revisao",expected_review_revision:row.updated_at});
    expect(node.textContent).toContain("15 em Aprovação Interna (1 encaminhadas agora, 14 já em revisão)");
    expect(s.sendForApproval).not.toHaveBeenCalled();
  }finally{confirm.mockRestore();}
});
