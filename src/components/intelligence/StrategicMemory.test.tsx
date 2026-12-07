// @vitest-environment jsdom
import {act} from "react";
import {createRoot,type Root} from "react-dom/client";
import {beforeEach,afterEach,expect,it,vi} from "vitest";
import type {DecisionState} from "../../app/strategicReport";
const api=vi.hoisted(()=>({loadStrategicMemory:vi.fn(),registerStrategicDecision:vi.fn()}));
vi.mock("../../app/strategicReport",()=>api);
vi.mock("../../app/activeClient",()=>({getActiveClientId:()=>"a"}));
import StrategicMemory from "./StrategicMemory";
(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
const candidate={action_key:"a".repeat(64),recommendation:"Revisar jornada",metric_id:"orders",baseline:{label:"Pedidos",value:10,format:"integer",source:"commerce"}};
const initial:DecisionState={status:"available",candidates:[candidate],history:[],truncated:false};
beforeEach(()=>{host=document.createElement("div");document.body.appendChild(host);root=createRoot(host);api.loadStrategicMemory.mockResolvedValue(initial);});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.clearAllMocks();});
async function open(canEdit:boolean){
 await act(async()=>root.render(<StrategicMemory id="analysis" clientId="a" canEdit={canEdit}/>));
 expect(api.loadStrategicMemory).not.toHaveBeenCalled();
 await act(async()=>{const details=host.querySelector("details")!;details.open=true;details.dispatchEvent(new Event("toggle"));});
}
it("leitor consulta decisões sem controles de edição",async()=>{
 await open(false);
 expect(api.loadStrategicMemory).toHaveBeenCalledWith("analysis",expect.any(AbortSignal));
 expect(host.textContent).toContain("Revisar jornada");
 expect(host.querySelector("select")).toBeNull();
 expect(host.querySelector("button")).toBeNull();
});
it("editor registra decisão explícita vinculada à recomendação",async()=>{
 const result:DecisionState={...initial,history:[{...candidate,id:"event",analysis_id:"analysis",decision:"completed",author_name:"Ana",recorded_at:"2026-12-06",period_start:"2026-11-01",period_end:"2026-11-30"}]};
 api.registerStrategicDecision.mockResolvedValue(result);
 await open(true);
 const select=host.querySelector("select")!;
 await act(async()=>{select.value="completed";select.dispatchEvent(new Event("change",{bubbles:true}));});
 await act(async()=>host.querySelector("button")!.click());
 expect(api.registerStrategicDecision).toHaveBeenCalledWith("analysis",candidate.action_key,"completed");
 expect(host.textContent).toContain("Concluída (informada)");
});
it("mostra memória congelada com ressalva da comparação",async()=>{
 await act(async()=>root.render(<StrategicMemory id="analysis" clientId="a" canEdit={false} memory={{status:"available",truncated:false,items:[{analysis_id:"old",action_key:"x",decision:"completed",recommendation:"Revisar jornada",metric_id:"orders",period_start:"2026-09-01",period_end:"2026-09-30",recorded_at:"2026-10-15",comparison:{before:10,after:15,format:"integer",label:"Pedidos",source:"commerce",limitation:"Não mede o efeito da ação."}}]}}/>));
 expect(host.textContent).toContain("10 → 15");
 expect(host.textContent).toContain("Não mede o efeito da ação.");
 expect(api.loadStrategicMemory).not.toHaveBeenCalled();
});
