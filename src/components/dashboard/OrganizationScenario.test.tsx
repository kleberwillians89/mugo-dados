// @vitest-environment jsdom
import {act} from "react";
import {createRoot,type Root} from "react-dom/client";
import {beforeEach,afterEach,it,expect} from "vitest";
import OrganizationScenario from "./OrganizationScenario";
(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
const base=[{id:"a",team:100000,other:20000,media:50000},{id:"b",team:200000,other:10000,media:60000}];
const companies=[{client_id:"a",name:"Unidade A"},{client_id:"b",name:"Unidade B"}];
beforeEach(()=>{host=document.createElement("div");document.body.appendChild(host);root=createRoot(host);});
afterEach(()=>{act(()=>root.unmount());host.remove();});
const setValue=async(el:HTMLInputElement|HTMLSelectElement,v:string)=>{
 const proto=el instanceof HTMLInputElement?HTMLInputElement.prototype:HTMLSelectElement.prototype;
 await act(async()=>{Object.getOwnPropertyDescriptor(proto,"value")!.set!.call(el,v);el.dispatchEvent(new Event(el instanceof HTMLInputElement?"input":"change",{bubbles:true}));});
};
const click=async(label:string)=>{const b=[...host.querySelectorAll("button")].find(b=>b.textContent===label);expect(b).toBeTruthy();await act(async()=>b!.click());};
it("adds a monthly cost, compares the period, and resets without modifying the baseline",async()=>{
 const copy=structuredClone(base);
 await act(async()=>root.render(<OrganizationScenario month="2026-12" base={base} companies={companies} onClose={()=>{}}/>));
 const selects=host.querySelectorAll("select");
 await setValue(selects[0],"3");
 await setValue(host.querySelector("input")!,"500");
 await click("Adicionar ao cenário");
 expect(host.textContent).toContain("Alterações simuladas");
 const row=[...host.querySelectorAll("tr")].find(r=>r.querySelector("th")?.textContent==="Custo direto no período");
 expect(row?.textContent?.replace(/\s/g,"")).toContain("R$11.400,00");
 expect(base).toEqual(copy);
 await click("Reiniciar cenário");
 expect(host.textContent).not.toContain("Alterações simuladas");
 expect(row?.textContent?.replace(/\s/g,"")).toContain("R$9.900,00");
});
