import {useEffect,useState} from "react";
import {demoDemand,demandDepartments,estimateDemand,type DemandDepartment} from "../../app/organizationDemand";

const hours=(minutes:number|null)=>minutes===null?"—":(minutes/60).toLocaleString("pt-BR",{maximumFractionDigits:1})+" h";
const pct=(n:number)=>n.toLocaleString("pt-BR",{maximumFractionDigits:1})+"%";
export default function OrganizationDemand({org,month,companies,demo,selectedCompany=""}:{org:string;month:string;companies:{client_id:string;name:string}[];demo:boolean;selectedCompany?:string}){
 const [department,setDepartment]=useState<DemandDepartment>("Social Media");
 const [selected,setSelected]=useState(selectedCompany);
 useEffect(()=>setSelected(selectedCompany),[selectedCompany]);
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
