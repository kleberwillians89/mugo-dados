// @vitest-environment jsdom
import {act} from "react";
import {createRoot,type Root} from "react-dom/client";
import {beforeEach,afterEach,it,expect,vi} from "vitest";
import OrganizationPrivateScenario from "./OrganizationPrivateScenario";
const calls=vi.hoisted(()=>({open:vi.fn(),ask:vi.fn()}));
vi.mock("../../app/privateScenario",async original=>({...await original<typeof import("../../app/privateScenario")>(),openPrivateScenario:calls.open,askPrivateScenario:calls.ask}));
(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
let root:Root,host:HTMLDivElement;
const org="b1304683-d775-4622-b706-d1ec766a72cb";
const fixture={organization_id:org,month:"2026-12",reference:{fictional:false,reviewed:true,companies:[{id:"x",name:"Cliente X",deliveries:20,requests:2}],workers:[{id:"a",name:"Rafael",department:"Social Media",minutes:9600,allocations:[{client_id:"x",basis_points:10000}]}],demands:[]},ai:{available:true,provider:"openai",model:"gpt-4.1-mini"}};
beforeEach(()=>{host=document.createElement("div");document.body.appendChild(host);root=createRoot(host);calls.open.mockResolvedValue(fixture);});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.resetAllMocks();});
async function click(name:string){const button=[...host.querySelectorAll("button")].find(b=>b.textContent===name);expect(button).toBeTruthy();await act(async()=>button!.click());}
async function input(el:HTMLInputElement|HTMLTextAreaElement,value:string){await act(async()=>{Object.getOwnPropertyDescriptor(el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,"value")!.set!.call(el,value);el.dispatchEvent(new Event("input",{bubbles:true}));});}
it("keeps local fees out of chat requests, accepts hypotheses, and clears them on reopening",async()=>{
 await act(async()=>root.render(<OrganizationPrivateScenario org={org} userId="actor" month="2026-12" onClose={()=>{}}/>));
 await click("Premissas privadas (opcional)");
 const fee=[...host.querySelectorAll("label")].find(l=>l.textContent?.startsWith("Fee mensal"))!.querySelector("input")!;
 await input(fee,"987654.32");
 expect(fee.value).toBe("987654.32");
 expect(calls.ask).not.toHaveBeenCalled();
 await input(host.querySelector("textarea")!,"Contratar uma pessoa");
 expect((([...host.querySelectorAll("button")].find(b=>b.textContent==="Enviar")) as HTMLButtonElement).disabled).toBe(true);
 await act(async()=>host.querySelector<HTMLInputElement>('input[type="checkbox"]')!.click());
 calls.ask.mockResolvedValue({reply:"Proposta de contratação",premises:[],scenarios:[{id:"A",title:"Contratar",actions:[{kind:"hire",client_id:"x",target_id:null,worker_id:null,department:"Social Media",bps:null,minutes:9600,cents:500000,one_time_cents:null,label:"Profissional"}]}]});
 await click("Enviar");
 expect(calls.ask).toHaveBeenCalledTimes(1);
 expect(calls.ask.mock.calls[0][3]).toEqual([{role:"user",text:"Contratar uma pessoa"}]);
 expect(calls.ask.mock.calls[0][4]).toEqual([]);
 expect(JSON.stringify(calls.ask.mock.calls[0])).not.toContain("987654");
 expect(host.textContent).toContain("Comparativo consolidado");
 await click("Fixar");await click("Duplicar");expect(host.textContent).toContain("Contratar (cópia)");
 await act(async()=>root.render(null));
 await act(async()=>root.render(<OrganizationPrivateScenario org={org} userId="actor" month="2026-12" onClose={()=>{}}/>));
 expect(host.textContent).not.toContain("Contratar (cópia)");
 await click("Premissas privadas (opcional)");
 expect([...host.querySelectorAll("label")].find(l=>l.textContent?.startsWith("Fee mensal"))!.querySelector("input")!.value).toBe("");
});
it("keeps chat disabled without own credentials",async()=>{
 calls.open.mockResolvedValueOnce({...fixture,ai:{...fixture.ai,available:false}});
 await act(async()=>root.render(<OrganizationPrivateScenario org={org} userId="actor" month="2026-12" onClose={()=>{}}/>));
 expect(host.querySelector("textarea")?.disabled).toBe(true);
 expect(host.textContent).toContain("IA indisponível");
 expect(calls.ask).not.toHaveBeenCalled();
});
