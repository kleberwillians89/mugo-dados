// @vitest-environment jsdom
import {act} from "react";
import {createRoot,type Root} from "react-dom/client";
import {beforeEach,afterEach,it,expect} from "vitest";
import OrganizationCostDetail,{total} from "./OrganizationCostDetail";
import type {FinanceRow} from "../../app/organizationFinance";
(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
beforeEach(()=>{host=document.createElement("div");document.body.appendChild(host);root=createRoot(host);});
afterEach(()=>{act(()=>root.unmount());host.remove();});
const rows=[
 {client_id:"a",team_cost_cents:100000,other_direct_cost_cents:0,direct_cost_cents:100000,other_direct_cost_items:[],departments:[{name:"Criação",fte_bps:5000,allocated_cost_cents:100000}],team:[{user_id:"synthetic",name:"Mariana",department:"Criação",allocation_bps:5000,allocated_cost_cents:100000}]},
 {client_id:"b",team_cost_cents:100000,other_direct_cost_cents:50000,direct_cost_cents:150000,other_direct_cost_items:[{category:"Serviços",description:"Fornecedor fictício",amount_cents:50000}],departments:[{name:"Criação",fte_bps:5000,allocated_cost_cents:100000}],team:[{user_id:"synthetic",name:"Mariana",department:"Criação",allocation_bps:5000,allocated_cost_cents:100000}]}
] as FinanceRow[];
async function render(demo:boolean,kind:"team"|"direct"|"other"="team",data=rows){await act(async()=>root.render(<OrganizationCostDetail kind={kind} rows={data} companyName="Carteira" demo={demo} reviewed={true} onClose={()=>{}}/>));}
async function click(label:string){const b=[...host.querySelectorAll("button")].find(x=>x.textContent?.includes(label)&&!x.disabled);expect(b).toBeTruthy();await act(async()=>b!.click());}
it("reconciles allocated team cost and deduplicates a shared synthetic worker",async()=>{await render(true);expect(host.textContent).toContain("Criação");await click("Por profissional");expect(host.querySelectorAll("tbody tr")).toHaveLength(1);expect(host.textContent).toContain("Mariana");expect(host.textContent).toContain("100%");expect(host.textContent?.replace(/\s/g,"")).toContain("R$2.000,00");});
it("does not display names for real organizations",async()=>{await render(false);expect(host.textContent).not.toContain("Mariana");expect(host.textContent).not.toContain("Por profissional");expect(host.textContent).toContain("futura autorização individual");});
it("navigates from direct composition to reconciled expense details",async()=>{await render(true,"direct");await click("Outras despesas");expect(host.textContent).toContain("Fornecedor fictício");expect(host.textContent?.replace(/\s/g,"")).toContain("R$500,00");});
it("keeps incomplete aggregates unknown",async()=>{const incomplete=[{...rows[0],team_cost_cents:null,departments:[]}];expect(total(incomplete,"team_cost_cents")).toBeNull();await render(false,"team",incomplete);expect(host.textContent).toContain("Não há composição completa");});
