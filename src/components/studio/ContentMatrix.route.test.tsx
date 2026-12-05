// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, test, vi } from "vitest";
const api = vi.hoisted(() => ({ list: vi.fn(), get: vi.fn(), update: vi.fn(), profile: vi.fn(), briefs: vi.fn() }));
vi.mock("../../app/WorkContext",()=>({useWork:()=>({userId:"u-test"})}));
vi.mock("../../app/activeClient", () => ({ getActiveClientId: () => "tenant-a" }));
vi.mock("../../app/contentOps", async (original) => ({ ...(await original<typeof import("../../app/contentOps")>()), listMatrices: api.list, getMatrix: api.get, updateOpportunity: api.update }));
vi.mock("../../app/studio", async (original) => ({ ...(await original<typeof import("../../app/studio")>()), getBrandProfile: api.profile }));
vi.mock("../../app/briefs", () => ({ listBriefs: api.briefs }));
vi.mock("../Drawer", () => ({ default: ({ open, children }: { open: boolean; children: React.ReactNode }) => open ? <div data-drawer>{children}</div> : null }));
import ContentMatrix from "./ContentMatrix";
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const opportunity = { id: "p1", matrix_id: "m1", platform: "instagram", pillar: "Marca", week: 1, weekday: 0, format: "imagem", title: "Pauta vinculada", hook: null, angle: null, caption_draft: null, rationale: null, status: "sugerida", edited: true, position: 0, calendar_item_id: null, guard: [] };
const matrix = { id: "m1", week_start: "2027-01-04", weeks: 4, platforms: ["instagram", "linkedin"], pillars: [{ name: "Marca" }], focus: null, summary: null, status: "ativa", opportunities: [opportunity] };
let node: HTMLDivElement; let root: ReturnType<typeof createRoot>;
afterEach(() => { act(() => root.unmount()); node.remove(); window.history.replaceState({}, "", "/"); vi.clearAllMocks(); sessionStorage.clear(); });
test("link de pauta destaca o tema na própria matriz sem abrir caixa",async()=>{
  window.history.replaceState({},"","/social-media?matriz=m1&pauta=p1");
  api.list.mockResolvedValue({matrices:[matrix]});api.get.mockResolvedValue({matrix});
  api.profile.mockResolvedValue({profile:{pillars:[{name:"Marca"}],editorial_platforms:["instagram","linkedin"]}});api.briefs.mockResolvedValue({briefs:[]});
  node=document.createElement("div");document.body.append(node);root=createRoot(node);
  await act(async()=>root.render(<ContentMatrix canManage/>));
  expect(new URLSearchParams(window.location.search).has("pauta")).toBe(false);
  expect(new URLSearchParams(window.location.search).has("matriz")).toBe(false);
  expect(node.querySelector("[data-drawer]")).toBeNull();
  expect(document.activeElement).toBe(node.querySelector('textarea[aria-label="Editar texto da pauta Pauta vinculada"]'));
});



test("recupera matriz selecionada e edição automática após sair e voltar sem reabrir pauta",async()=>{
  const other={...matrix,id:"m-new",opportunities:[]};
  let stored={...matrix};
  api.list.mockImplementation(async()=>({matrices:[other,stored]}));
  api.get.mockImplementation(async(id:string)=>({matrix:id==="m1"?stored:other}));
  api.profile.mockResolvedValue({profile:{pillars:[{name:"Marca"}],editorial_platforms:["instagram","linkedin"]}});
  api.briefs.mockResolvedValue({briefs:[]});
  api.update.mockImplementation(async(_m:string,_id:string,patch:object)=>{
    const updated={...opportunity,...patch};stored={...stored,opportunities:[updated]};return {opportunity:updated};
  });
  window.history.replaceState({},"","/social-media?matriz=m1&pauta=p1");
  node=document.createElement("div");document.body.append(node);root=createRoot(node);
  await act(async()=>root.render(<ContentMatrix canManage/>));
  const title=node.querySelector<HTMLTextAreaElement>('textarea[aria-label="Editar texto da pauta Pauta vinculada"]')!;
  await act(async()=>{Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,"value")!.set!.call(title,"Pauta editada");title.dispatchEvent(new Event("input",{bubbles:true}));});
  // Leave before debounce: the in-flight write is flushed and awaited on return.
  await act(async()=>root.render(null));
  await act(async()=>root.render(<ContentMatrix canManage/>));
  expect(api.update).toHaveBeenCalledWith("m1","p1",expect.objectContaining({title:"Pauta editada"}));
  expect(node.querySelector('[aria-label="Pauta editada"]')).not.toBeNull();
  expect(node.querySelector("[data-drawer]")).toBeNull();
  expect(api.get).toHaveBeenLastCalledWith("m1");
});
