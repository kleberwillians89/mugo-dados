// @vitest-environment jsdom
import {act} from "react";
import {createRoot,type Root} from "react-dom/client";
import {beforeEach,afterEach,it,expect} from "vitest";
import OrganizationDemand from "./OrganizationDemand";
import {DEMO_ORG} from "../../app/organizationDemand";
(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
const companies=[{client_id:"demo-rede-shopping-1",name:"Shopping 1"},{client_id:"demo-rede-shopping-2",name:"Shopping 2"}];
let host:HTMLDivElement,root:Root;
beforeEach(()=>{host=document.createElement("div");document.body.appendChild(host);root=createRoot(host);});
afterEach(()=>{act(()=>root.unmount());host.remove();});
async function render(org=DEMO_ORG,demo=true,month="2026-12"){
 await act(async()=>root.render(<OrganizationDemand org={org} month={month} companies={companies} demo={demo}/>));
}
async function select(index:number,value:string){
 const input=host.querySelectorAll("select")[index];await act(async()=>{input.value=value;input.dispatchEvent(new Event("change",{bubbles:true}));});
}
it("shows the portfolio, department and client-specific estimates without double-counting work",async()=>{
 await render();
 expect(host.textContent).toContain("Demanda estimada — Social Media");
 expect(host.textContent).toContain("139 h");
 expect(host.textContent).toContain("128 h");
 expect(host.textContent).toContain("11 h");
 expect(host.querySelectorAll("tbody tr")).toHaveLength(5);
 expect(host.querySelector(".orgDemandFilters .orgDemandDepartment select")).not.toBeNull();
 expect(host.querySelector(".orgDemandFilters .orgDemandCompany select")).not.toBeNull();
 expect(host.querySelector("thead")?.textContent).toContain("Tempo estimado");
 expect(host.querySelector("thead")?.textContent).not.toContain("Tempo típico");
 expect(host.querySelector(".orgExecutiveCompany")?.textContent).toContain("Shopping 2");
 await select(1,companies[0].client_id);
 expect(host.textContent).toContain("65,8 h");
 expect(host.textContent).toContain("60 h");
 await select(0,"Redação");
 expect(host.textContent).toContain("Demanda estimada — Redação");
 expect(host.querySelector("tbody")?.textContent).toContain("Roteiro");
 expect(host.querySelector("tbody")?.textContent).not.toContain("Story");
});
it("offers all seven departments and updates work types without changing the company filter",async()=>{
 await render();
 expect([...host.querySelectorAll("select:first-of-type option")].slice(0,7).map(o=>o.textContent)).toEqual(["Social Media","Redação","Atendimento","Planejamento","Produção","Mídia","Relacionamento"]);
 await select(1,companies[1].client_id);
 for(const [department,work] of [["Planejamento","Planejamento editorial"],["Produção","Captação de imagem"],["Mídia","Planejamento de mídia"],["Relacionamento","Monitoramento de comentários"],["Redação","Roteiro"]]){
  await select(0,department);
  expect(host.textContent).toContain("Demanda estimada — "+department);
  expect(host.querySelector("tbody")?.textContent).toContain(work);
  expect((host.querySelectorAll("select")[1] as HTMLSelectElement).value).toBe(companies[1].client_id);
 }
});
it("does not expose synthetic estimates on real portfolios or unrelated periods",async()=>{
 await render("real",true);
 expect(host.querySelector("table")).toBeNull();
 await render(DEMO_ORG,false);
 expect(host.querySelector("table")).toBeNull();
 expect(host.textContent).toContain("Estimativa em horas ainda indisponível");
 await render(DEMO_ORG,true,"2026-11");
 expect(host.querySelector("table")).toBeNull();
});
