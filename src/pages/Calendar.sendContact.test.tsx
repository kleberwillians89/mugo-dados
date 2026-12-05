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
const plans=vi.hoisted(()=>({getCalendarPlan:vi.fn(),actCalendarPlan:vi.fn()}));
vi.mock("../app/calendarPlan",async original=>({...await original<typeof import("../app/calendarPlan")>(),...plans}));
import Calendar from "./Calendar";

let root: ReturnType<typeof createRoot>, node: HTMLDivElement;
beforeEach(() => {
  plans.getCalendarPlan.mockReset();plans.actCalendarPlan.mockReset();plans.getCalendarPlan.mockResolvedValue({review:null,changed:false,count:15});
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

test("encaminha o calendário como uma única versão, sem mudar nenhuma peça",async()=>{
  plans.actCalendarPlan.mockResolvedValue({review:{id:"p1",version:1,status:"internal_review",history:[]},count:15,changed:false});
  await act(async()=>root.render(<Calendar canManage isAgency embedded compact/>));
  await act(async()=>btn("Enviar para Aprovação Interna").click());
  expect(plans.actCalendarPlan).toHaveBeenCalledTimes(1);
  expect(plans.actCalendarPlan).toHaveBeenCalledWith(expect.stringMatching(/^\d{4}-\d{2}-01$/),expect.stringMatching(/^\d{4}-\d{2}-01$/),0,"submit");
  expect(s.updateItem).not.toHaveBeenCalled();
  expect(s.sendForApproval).not.toHaveBeenCalled();
  expect(node.textContent).toContain("As peças não foram alteradas.");
});

test("após aprovação interna, encaminha explicitamente a mesma versão à etapa final",async()=>{
  plans.getCalendarPlan.mockResolvedValue({review:{id:"p1",version:2,status:"internal_approved",history:[]},count:15,changed:false});
  plans.actCalendarPlan.mockResolvedValue({review:{id:"p1",version:2,status:"final_review",history:[]},count:15,changed:false});
  await act(async()=>root.render(<Calendar canManage isAgency embedded compact/>));
  await act(async()=>btn("Enviar para Aprovação Final").click());
  expect(plans.actCalendarPlan).toHaveBeenCalledWith(expect.any(String),expect.any(String),2,"forward");
  expect(s.updateItem).not.toHaveBeenCalled();expect(s.sendForApproval).not.toHaveBeenCalled();
});

test("semana é submetida de segunda a domingo e alteração exige nova aprovação interna",async()=>{
  plans.getCalendarPlan.mockResolvedValue({review:{id:"p1",version:2,status:"internal_approved",history:[]},count:15,changed:true});
  plans.actCalendarPlan.mockResolvedValue({review:{id:"p1",version:3,status:"internal_review",history:[]},count:15,changed:false});
  await act(async()=>root.render(<Calendar canManage isAgency embedded compact/>));
  await act(async()=>btn("Semana").click());
  await act(async()=>btn("Enviar para Aprovação Interna").click());
  const [start,end,version,action]=plans.actCalendarPlan.mock.calls[0];
  expect(new Date(start+"T12:00:00").getDay()).toBe(1);
  expect((Date.parse(end)-Date.parse(start))/86400000).toBe(7);
  expect([version,action]).toEqual([2,"submit"]);
});
