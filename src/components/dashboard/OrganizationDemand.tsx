import {useEffect,useState} from "react";
import {demoDemand,demandDepartments,estimateDemand,aggregateKanbanDemand,type DemandDepartment,type KanbanDemand} from "../../app/organizationDemand";

import type {OperationalSummary} from "../../app/organizations";

const hours=(minutes:number|null)=>minutes===null?"—":(minutes/60).toLocaleString("pt-BR",{maximumFractionDigits:1})+" h";
const pct=(n:number)=>n.toLocaleString("pt-BR",{maximumFractionDigits:1})+"%";
export default function OrganizationDemand({org,month,companies,demo,selectedCompany="",kanbanDemand,operations}:{org:string;month:string;companies:{client_id:string;name:string}[];demo:boolean;selectedCompany?:string;kanbanDemand?:KanbanDemand;operations?:OperationalSummary}){
 const [department,setDepartment]=useState<DemandDepartment>("Social Media");
 const [selected,setSelected]=useState(selectedCompany);
 useEffect(()=>setSelected(selectedCompany),[selectedCompany]);
 if(!demo&&kanbanDemand)return <ActualDemand month={month} companies={companies} department={department} setDepartment={setDepartment} selected={selected} setSelected={setSelected} demand={kanbanDemand} operations={operations}/>;
 const portfolio=demo?demoDemand(org,companies,department,month):null;
 if(!portfolio)return <section className="dashboardSection" aria-label="Demanda estimada"><header><div><h2>Demanda estimada</h2></div></header><article className="dashboardSurface"><p>{demo?"Exemplo de demanda disponível apenas na competência dezembro de 2026.":"Estimativa em horas ainda indisponível. É necessário validar o histórico de produção, a classificação dos trabalhos e a disponibilidade da equipe. O volume registrado permanece nos indicadores operacionais."}</p></article></section>;
 const scope=portfolio.filter(c=>!selected||c.id===selected);
 const items=portfolio[0].items.map((r,i)=>({...r,quantity:scope.reduce((n,c)=>n+c.items[i].quantity,0)}));
 const estimate=estimateDemand(items);
 const capacity=scope.reduce((n,c)=>n+c.capacityMinutes,0);
 const total=estimate.totalMinutes;
 const byClient=portfolio.map(c=>({...c,estimate:estimateDemand(c.items)}));
 const portfolioTotal=byClient.reduce((n,c)=>n+c.estimate.knownMinutes,0);
 const ranked=[...byClient].sort((a,b)=>b.estimate.knownMinutes-a.estimate.knownMinutes);
 return <section className="dashboardSection" aria-label="Demanda estimada">
 <header><div><h2>Demanda estimada — {department}</h2><small>Planejamento de capacidade e referência para propostas</small></div><small>Exemplo fictício · referência fixa de dezembro/2026</small></header>
 <article className="dashboardSurface orgDemand">
 <p>Demanda projetada com volume planejado e tempo estimado em produção. Cada departamento tem uma composição de trabalho própria. Todas as quantidades, amostras e disponibilidades deste exemplo são fictícias, não medições da rede.</p>
 <div className="usersToolbar orgDemandFilters">
 <label className="ds-field orgDemandDepartment">Departamento<select value={department} onChange={e=>setDepartment(e.target.value as DemandDepartment)}>{demandDepartments.map(d=><option key={d}>{d}</option>)}</select></label>
 <label className="ds-field orgDemandCompany">Empresa<select value={selected} onChange={e=>setSelected(e.target.value)}><option value="">Toda a carteira</option>{portfolio.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
 </div>
 <div className="dashboardMetrics orgExecutiveMetrics">
 {[[ "Trabalhos planejados",String(estimate.quantity)],["Demanda estimada",hours(total)],["Capacidade disponível (premissa)",hours(capacity)],["Ocupação estimada",total===null||!capacity?"—":pct(total/capacity*100)],[total!==null&&total>capacity?"Déficit estimado":"Capacidade remanescente",total===null?"—":hours(Math.abs(capacity-total))]].map(([label,value])=><article className="dashboardMetric" key={label}><span>{label}</span><strong>{value}</strong></article>)}
 </div>
 <div className="usersScroll"><table className="ds-table usersTable" aria-label="Demanda por tipo de trabalho"><thead><tr><th>Tipo de trabalho</th><th>Quantidade</th><th>Tempo estimado</th><th>Amostras fictícias</th><th>Demanda estimada</th></tr></thead><tbody>{estimate.rows.map(r=><tr key={r.type}><th scope="row">{r.type}</th><td>{r.quantity}</td><td>{r.typicalMinutes===null?"—":r.typicalMinutes+" min"}</td><td>{r.samples}</td><td>{hours(r.minutes)}</td></tr>)}</tbody></table></div>
 <small>Cobertura do exemplo: {estimate.covered} de {estimate.quantity} trabalhos. Tempos de permanência em produção não equivalem a horas efetivamente trabalhadas.</small>
 <h3>Demanda por empresa · {department}</h3>
 <div className="orgExecutiveComparison">{ranked.map(c=><button type="button" key={c.id} className="orgExecutiveCompany" aria-pressed={selected===c.id} onClick={()=>setSelected(old=>old===c.id?"":c.id)}><span className="orgExecutiveCompanyName">{c.name}</span><span className="orgExecutiveTrack"><span className="orgExecutiveBar" style={{width:portfolioTotal?c.estimate.knownMinutes/portfolioTotal*100+"%":"0%"}}/></span><strong className="orgExecutiveValue">{hours(c.estimate.totalMinutes)} · {pct(portfolioTotal?c.estimate.knownMinutes/portfolioTotal*100:0)}</strong></button>)}</div>
 <small>Participação na demanda estimada da carteira deste departamento. Não somar quantidades de departamentos como se fossem entregas distintas: uma mesma entrega pode envolver vários setores.</small>
 </article></section>;
}

function weekdays(month:string){
 const [year,m]=month.split("-").map(Number);
 const end=new Date(Date.UTC(year,m,0)).getUTCDate();
 let n=0;for(let i=1;i<=end;i++){const day=new Date(Date.UTC(year,m-1,i)).getUTCDay();if(day!==0&&day!==6)n++;}return n;
}
function ActualDemand({month,companies,department,setDepartment,selected,setSelected,demand,operations}:{month:string;companies:{client_id:string;name:string}[];department:DemandDepartment;setDepartment:(v:DemandDepartment)=>void;selected:string;setSelected:(v:string)=>void;demand:KanbanDemand;operations?:OperationalSummary}){
 const scope=companies.filter(c=>!selected||c.client_id===selected);
 const scopeRows=demand.rows.filter(r=>scope.some(c=>c.client_id===r.client_id));
 const rows=scopeRows.filter(r=>r.department===department);
 const estimate=aggregateKanbanDemand(rows);
 const unknownDepartment=scopeRows.filter(r=>r.department===null).reduce((n,r)=>n+r.quantity,0);
 const linked=rows.filter(r=>r.calendar_linked).reduce((n,r)=>n+r.quantity,0);
 const missing=rows.filter(r=>r.work_type===null).reduce((n,r)=>n+r.quantity,0);
 const capacityValues=scope.map(c=>{
  if(!operations?.reviewed)return null;
  const row=operations.companies.find(r=>r.client_id===c.client_id);
  return row?(department in row.weekly_capacity_by_department?row.weekly_capacity_by_department[department]:0):null;
 });
 const capacity=capacityValues.length&&capacityValues.every(v=>v!==null)?capacityValues.reduce<number>((n,v)=>n+(v??0),0)*weekdays(month)/5:null;
 const ranked=companies.map(c=>({...c,quantity:demand.rows.filter(r=>r.client_id===c.client_id&&r.department===department).reduce((n,r)=>n+r.quantity,0)})).sort((a,b)=>b.quantity-a.quantity||a.name.localeCompare(b.name,"pt-BR"));
 const portfolioTotal=ranked.reduce((n,c)=>n+c.quantity,0);
 return <section className="dashboardSection" aria-label="Demanda estimada"><header><div><h2>Demanda estimada — {department}</h2><small>Referência automática do Kanban</small></div><small>Cobertura parcial · histórico de seis meses anteriores</small></header>
 <article className="dashboardSurface orgDemand">
 <p>Cartões com prazo na competência. Os tempos refletem intervalos observados em produção, não apontamento de horas efetivamente trabalhadas.</p>
 <div className="usersToolbar orgDemandFilters">
 <label className="ds-field orgDemandDepartment">Departamento<select value={department} onChange={e=>setDepartment(e.target.value as DemandDepartment)}>{demandDepartments.map(d=><option key={d}>{d}</option>)}</select></label>
 <label className="ds-field orgDemandCompany">Empresa<select value={selected} onChange={e=>setSelected(e.target.value)}><option value="">Toda a carteira</option>{companies.map(c=><option key={c.client_id} value={c.client_id}>{c.name}</option>)}</select></label>
 </div>
 <div className="dashboardMetrics orgExecutiveMetrics">
 {[[ "Cartões com prazo no mês",String(estimate.quantity)],["Demanda estimada (referência)",hours(estimate.totalMinutes)],["Capacidade nominal dedicada",hours(capacity)],["Cartões com referência de tempo",String(estimate.covered)],["Cartões sem departamento identificado",String(unknownDepartment)]].map(([label,value])=><article className="dashboardMetric" key={label}><span>{label}</span><strong>{value}</strong></article>)}
 </div>
 {estimate.rows.length?<div className="usersScroll"><table className="ds-table usersTable" aria-label="Demanda real por tipo de trabalho"><thead><tr><th>Tipo de trabalho</th><th>Quantidade</th><th>Tempo estimado</th><th>Amostras válidas / histórico</th><th>Demanda estimada</th></tr></thead><tbody>{estimate.rows.map((r,i)=><tr key={r.type}><th scope="row">{r.type}</th><td>{r.quantity}</td><td>{r.typicalMinutes===null?"—":r.typicalMinutes+" min"}</td><td>{r.samples} / {estimate.historical[i]}</td><td>{hours(r.minutes)}</td></tr>)}</tbody></table></div>:<p>Nenhum cartão com prazo identificado neste recorte. Isso não comprova ausência de demanda.</p>}
 <p><small>{missing} cartão(ões) sem tipo identificado; {linked} vinculado(s) ao Calendário, sem uso como amostra de produção. O total em horas fica indisponível se alguma referência faltar. Mínimo preliminar: 10 amostras válidas e 80% de cobertura do histórico classificado.</small></p>
 <p><small>Capacidade nominal: disponibilidade produtiva semanal alocada multiplicada pelos dias úteis de segunda a sexta, sem ajuste automático de feriados ou ausências. Ocupação e déficit reais ainda não comparáveis com duração de etapas.</small></p>
 <h3>Cartões por empresa · {department}</h3>
 <div className="orgExecutiveComparison">{ranked.map(c=><button type="button" key={c.client_id} className="orgExecutiveCompany" aria-pressed={selected===c.client_id} onClick={()=>setSelected(selected===c.client_id?"":c.client_id)}><span className="orgExecutiveCompanyName">{c.name}</span><span className="orgExecutiveTrack"><span className="orgExecutiveBar" style={{width:portfolioTotal?c.quantity/portfolioTotal*100+"%":"0%"}}/></span><strong className="orgExecutiveValue">{c.quantity}</strong></button>)}</div>
 <small>Não somar cartões de departamentos como entregas únicas. Cartões sem prazo e trabalhos fora do Kanban não compõem esta referência.</small>
 </article></section>;
}
