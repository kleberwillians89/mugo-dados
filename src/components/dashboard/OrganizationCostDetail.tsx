import {useState} from "react";
import Drawer from "../Drawer";
import type {FinanceRow} from "../../app/organizationFinance";

export type CostDetailKind="team"|"direct"|"other";
const money=(n:number|null|undefined)=>n==null?"—":(n/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const qty=(n:number)=>n.toLocaleString("pt-BR",{maximumFractionDigits:2});
const palette=["#0c4160","#b79830","#47798b","#c67777","#839b9c","#b22234"];
export function total(rows:FinanceRow[],key:"team_cost_cents"|"direct_cost_cents"|"other_direct_cost_cents"){
 return rows.length&&rows.every(r=>r[key]!=null)?rows.reduce((n,r)=>n+r[key]!,0):null;
}
type Slice={name:string;value:number|null;fte?:number};
function Composition({slices,choose}:{slices:Slice[];choose?:(name:string)=>void}){
 const sum=slices.length&&slices.every(s=>s.value!=null)?slices.reduce((n,s)=>n+s.value!,0):null;
 let offset=0;
 return <div className="orgCostComposition">
 <svg viewBox="0 0 180 180" aria-label={sum==null?"Composição incompleta":"Composição: "+money(sum)} role="img">
   <circle cx="90" cy="90" r="67" fill="none" stroke="#e7eceb" strokeWidth="22"/>
   {sum!=null&&sum>0?slices.map((s,i)=>{const length=s.value!/sum*420.973;const start=offset;offset+=length;return <circle key={s.name} cx="90" cy="90" r="67" fill="none" stroke={palette[i%palette.length]} strokeWidth="22" strokeDasharray={length+" "+420.973} strokeDashoffset={-start} transform="rotate(-90 90 90)"/>;}):null}
   <text x="90" y="86" textAnchor="middle" fontSize="13" fontWeight="700" fill="#0c4160">{money(sum)}</text><text x="90" y="104" textAnchor="middle" fontSize="10" fill="#647681">Total</text>
 </svg>
 <div className="orgCostLegend">{slices.map((s,i)=><button key={s.name} type="button" disabled={!choose} onClick={()=>choose?.(s.name)}><i style={{background:palette[i%palette.length]}}/><span>{s.name}{s.fte!=null?<small>{qty(s.fte/10000)} FTE</small>:null}</span><strong>{money(s.value)}</strong>{choose?<span aria-hidden="true">›</span>:null}</button>)}</div>
 </div>;
}
export default function OrganizationCostDetail({kind,rows,companyName,demo,reviewed,onClose}:{kind:CostDetailKind;rows:FinanceRow[];companyName:string;demo:boolean;reviewed:boolean;onClose:()=>void}){
 const [page,setPage]=useState(kind);
 const [sector,setSector]=useState<string|null>(null);
 const [people,setPeople]=useState(false);
 const team=total(rows,"team_cost_cents"),other=total(rows,"other_direct_cost_cents"),direct=total(rows,"direct_cost_cents");
 const departmentMap=new Map<string,Slice>();
 for(const r of rows)for(const d of r.departments??[]){
   const prior=departmentMap.get(d.name);
   departmentMap.set(d.name,{name:d.name,value:!prior?d.allocated_cost_cents:prior.value==null||d.allocated_cost_cents==null?null:prior.value+d.allocated_cost_cents,fte:(prior?.fte??0)+d.fte_bps});
 }
 const departments=[...departmentMap.values()].sort((a,b)=>(b.value??-1)-(a.value??-1)||a.name.localeCompare(b.name,"pt-BR"));
 const breakdownComplete=rows.every(r=>Array.isArray(r.departments))&&team!=null&&departments.every(d=>d.value!=null)&&departments.reduce((n,d)=>n+d.value!,0)===team;
 const individuals=new Map<string,{name:string;department:string;allocation:number;cost:number|null}>();
 // Only synthetic identities until a separate real-person financial policy exists.
 if(demo)for(const r of rows)for(const p of r.team??[]){
   const prior=individuals.get(p.user_id);
   individuals.set(p.user_id,{name:p.name??"Profissional fictício",department:p.department??"Não classificado",allocation:(prior?.allocation??0)+p.allocation_bps,cost:prior?prior.cost==null||p.allocated_cost_cents==null?null:prior.cost+p.allocated_cost_cents:p.allocated_cost_cents});
 }
 const expenses=rows.flatMap(r=>(r.other_direct_cost_items??[]).map(i=>({...i,company:r.client_id})));
 const expensesComplete=rows.every(r=>r.other_direct_cost_items!=null)&&other!=null&&expenses.reduce((n,i)=>n+i.amount_cents,0)===other;
 const expenseCategories=new Map<string,number>();
 for(const i of expenses)expenseCategories.set(i.category,(expenseCategories.get(i.category)??0)+i.amount_cents);
 const title=page==="team"?"Custo da equipe":page==="direct"?"Custos diretos":"Outros custos diretos";
 return <Drawer open title={title} description={companyName+(demo?" · cenário fictício":" · competência selecionada")} width="lg" onClose={onClose}>
 <div className="orgCostDetail">
 <div className="orgCostHeadline"><small>{title}</small><strong>{money(page==="team"?team:page==="direct"?direct:other)}</strong><span>Valores alocados na competência · sem verba de mídia</span></div>
 {page==="direct"?<>
 <Composition slices={[{name:"Equipe",value:team},{name:"Outras despesas",value:other}]} choose={name=>{setPage(name==="Equipe"?"team":"other");setSector(null);setPeople(false);}}/>
 <p>O custo direto reúne o custo alocado da equipe e as demais despesas declaradas, sem somar novamente o investimento em mídia.</p></>:null}
 {page==="team"?<>
 {!reviewed?<p role="status">Composição da equipe ainda não revisada.</p>:null}
 {demo?<div className="usersToolbar"><button type="button" className="ds-button" aria-pressed={!people} onClick={()=>{setPeople(false);setSector(null);}}>Por setor</button><button type="button" className="ds-button" aria-pressed={people} onClick={()=>{setPeople(true);setSector(null);}}>Por profissional</button></div>:null}
 {!people?<>{breakdownComplete?<Composition slices={departments} choose={demo?name=>{setSector(name);setPeople(true);}:undefined}/>:<p>Não há composição completa por setor nesta competência.</p>}</>:<><label className="ds-field">Setor<select value={sector??""} onChange={e=>setSector(e.target.value||null)}><option value="">Todos</option>{departments.map(d=><option key={d.name} value={d.name}>{d.name}</option>)}</select></label>
 <div className="usersScroll"><table className="ds-table"><thead><tr><th>Profissional fictício</th><th>Setor</th><th>Dedicação</th><th>Custo alocado</th></tr></thead><tbody>{[...individuals.entries()].filter(([,p])=>!sector||p.department===sector).map(([id,p])=><tr key={id}><td>{p.name}</td><td>{p.department}</td><td>{qty(p.allocation/100)}%</td><td>{money(p.cost)}</td></tr>)}</tbody></table></div></>}
 <p>A dedicação representa a alocação declarada, não horas trabalhadas. {demo?"Todos os profissionais são fictícios.":"O detalhamento nominal real permanece reservado à futura autorização individual."}</p>
 </>:null}
 {page==="other"?<>{expensesComplete?<>{expenses.length?<><Composition slices={[...expenseCategories].map(([name,value])=>({name,value}))}/><div className="usersScroll"><table className="ds-table"><thead><tr><th>Categoria</th><th>Descrição</th><th>Valor</th></tr></thead><tbody>{expenses.map((i,j)=><tr key={j}><td>{i.category}</td><td>{i.description}</td><td>{money(i.amount_cents)}</td></tr>)}</tbody></table></div></>:<p>Nenhuma despesa adicional informada.</p>}</>:<p>As despesas ainda não foram discriminadas integralmente no Cadastro financeiro. O valor agregado permanece disponível quando informado.</p>}</>:null}
 {page!==kind?<button type="button" className="ds-button" onClick={()=>{setPage(kind);setPeople(false);setSector(null);}}>Voltar à composição</button>:null}
 </div></Drawer>;
}
