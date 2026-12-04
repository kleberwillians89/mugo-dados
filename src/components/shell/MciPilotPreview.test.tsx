// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
const m = vi.hoisted(() => ({ http: vi.fn(), client: "a" }));
vi.mock("../../app/api", () => ({ http: m.http }));
vi.mock("../../app/activeClient", () => ({ getActiveClientId: () => m.client }));
import MciPilotPreview from "./MciPilotPreview";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); m.client = "a"; m.http.mockReset(); });
afterEach(async () => { await act(async () => root.unmount()); host.remove(); });
const valid = { enabled: true, client_id: "a", status: "preview", context_available: true, total: 1,
  items: [{id:"1", title:"Revise a campanha", explanation:"Sinal registrado", kind:"recommendation", critical:false, route:"media", observed_at:"2026-12-04T00:00:00Z"}] };
it("does not display disabled pilot or wrong tenant", async () => {
  m.http.mockResolvedValue({enabled:false});
  await act(async () => root.render(<MciPilotPreview clientId="a" userId="u" onOpen={vi.fn()} />));
  expect(host.textContent).toBe("");
  m.http.mockResolvedValue({...valid,client_id:"b"});
  await act(async () => root.render(<MciPilotPreview clientId="a" userId="v" onOpen={vi.fn()} />));
  expect(host.textContent).toBe("");
});
it("shows only scoped read-only results and opens the existing module", async () => {
  m.http.mockResolvedValue(valid);
  const open = vi.fn();
  await act(async () => root.render(<MciPilotPreview clientId="a" userId="u" onOpen={open} />));
  expect(host.textContent).toContain("Revise a campanha");
  expect(m.http).toHaveBeenCalledWith("/api/me/mci-preview?client_id=a", expect.objectContaining({method:"POST",cache:"no-store"}));
  await act(async () => host.querySelector("button")!.click());
  expect(open).toHaveBeenCalledWith("a","media");
  expect(host.textContent).not.toContain("Executar");
});
it("discards a late response after company changes", async () => {
  let resolve!: (r: typeof valid) => void;
  m.http.mockImplementationOnce(() => new Promise(r => {resolve = r;})).mockResolvedValue({enabled:false});
  await act(async () => root.render(<MciPilotPreview clientId="a" userId="u" onOpen={vi.fn()} />));
  m.client = "b";
  await act(async () => root.render(<MciPilotPreview clientId="b" userId="u" onOpen={vi.fn()} />));
  await act(async () => resolve(valid));
  expect(host.textContent).toBe("");
});
it("does not mistake unavailable for no opportunities", async () => {
  m.http.mockResolvedValue({...valid, status:"unavailable", items:[], total:null});
  await act(async () => root.render(<MciPilotPreview clientId="a" userId="u" onOpen={vi.fn()} />));
  expect(host.textContent).toContain("Leitura incompleta");
  expect(host.textContent).not.toContain("Nenhum sinal");
});

it("uses a benefit-led neutral CTA and requests prioritization only on click", async () => {
  m.http.mockResolvedValue({...valid, can_prioritize:true});
  await act(async () => root.render(<MciPilotPreview clientId="a" userId="u" onOpen={vi.fn()} />));
  expect(m.http).toHaveBeenCalledTimes(1);
  const cta = Array.from(host.querySelectorAll("button")).find(b => b.textContent === "O que priorizar agora?");
  expect(cta).toBeDefined();
  expect(host.textContent).not.toContain("Priorizar com Mugô IA");
  await act(async () => cta!.click());
  expect(m.http).toHaveBeenCalledWith("/api/me/mci-preview?client_id=a&prioritize=true", expect.objectContaining({method:"POST",cache:"no-store"}));
});
