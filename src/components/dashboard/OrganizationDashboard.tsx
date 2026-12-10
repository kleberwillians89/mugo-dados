import {useEffect,useState} from "react";
import {readOrganizationExecutive,type ExecutiveSnapshot} from "../../app/organizations";
import {readFinance,type FinanceMonth} from "../../app/organizationFinance";
import "../../styles/clientExecutive.css";

const money=(v:number|null|undefined)=>v==null?"—":(v/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const number=(v:number|null|undefined)=>v==null?"—":v.toLocaleString("pt-BR");
const pct=(v:number|null|undefined)=>v==null?"—":number(v/100)+"%";
function monthNow(){const p=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",timeZone:"America/Sao_Paulo"}).formatToParts(new Date());return p.find(x=>x.type==="year")!.value+"-"+p.find(x=>x.type==="month")!.value;}
function Metric({label,value,note}:{label:string;value:string;note?:string}){return <article className="dashboardMetric" style={{cursor:"default"}}><span>{label}</span><strong>{value}</strong>{note?<small>{note}</small>:null}</article>;}

export default function OrganizationDashboard({org,userId,revision,operationalClientIds=[],onOpenCompany}:{org:string;userId:string;revision:number;operationalClientIds?:string[];onOpenCompany?:(id:string)=>void}){
 const [month,setMonth]=useState(monthNow);
 return <div className="clientExecutive">
   <div className="usersToolbar"><label className="ds-field">Competência<input type="month" value={month} min="2000-01" max="2100-12" onChange={e=>{if(e.target.value)setMonth(e.target.value);}}/></label></div>
   <ExecutiveMonth key={userId+":"+org+":"+month+":"+revision} org={org} userId={userId} month={month} operationalClientIds={operationalClientIds} onOpenCompany={onOpenCompany}/>
 </div>;
}
function ExecutiveMonth({org,userId,month,operationalClientIds,onOpenCompany}:{org:string;userId:string;month:string;operationalClientIds:string[];onOpenCompany?:(id:string)=>void}){
 const [result,setResult]=useState<ExecutiveSnapshot|null>(null);
 const [finance,setFinance]=useState<FinanceMonth|null>(null);
 const [error,setError]=useState(false);
 const [selected,setSelected]=useState("");
 useEffect(()=>{
   let alive=true;const abort=new AbortController();
   readOrganizationExecutive(userId,org,month,abort.signal).then(r=>{if(alive)setResult(r);}).catch(()=>{if(alive)setError(true);});
   // Independent authorization. Failure must never reveal private values,
   // or imply that an organization role is financial authorization.
   readFinance(userId,org,month+"-01",abort.signal).then(r=>{if(alive)setFinance(r);}).catch(()=>{});
   return()=>{alive=false;abort.abort();};
 },[org,userId,month]);
 if(error)return <p role="alert">Não foi possível consultar a carteira. Atualize para tentar novamente.</p>;
 if(!result||result.organization_id!==org||result.month!==month)return <p role="status">Carregando Dashboard…</p>;
 const authorized=finance?.organization_id===org&&finance.month===month+"-01"?finance:null;
 const financial=authorized?.calculated;
 const rows=result.clients.filter(c=>c.status==="active"&&c.metrics);
 const financialRow=(id:string)=>financial?.companies.find(c=>c.client_id===id);
 const detail=rows.find(c=>c.client_id===selected);
 const f=detail?financialRow(detail.client_id):undefined;
 const sum=(key:"registered_deliveries"|"registered_client_requests")=>rows.reduce((n,c)=>n+c.metrics![key],0);
 const reviewed=authorized?.snapshot.roster_reviewed===true;
 return <>
 <section className="dashboardSection" aria-label="Visão consolidada">
   <header><div><span>01 / GESTÃO DA CARTEIRA</span><h2>Visão consolidada</h2></div><small>{rows.length} empresas ativas</small></header>
   <div className="dashboardMetrics">
     {financial?<><Metric label="Receita contratada" value={money(financial.external_revenue_cents)}/><Metric label="Custos diretos externos" value={money(financial.external_direct_cost_cents)}/><Metric label="Resultado direto" value={money(financial.external_contribution_cents)} note={"Margem: "+pct(financial.external_margin_bps)}/><Metric label="Profissionais alocados" value={reviewed?number(financial.unique_allocated_workers):"—"} note={reviewed?undefined:"Composição ainda não revisada"}/></>:null}
     <Metric label="Entregas registradas" value={number(sum("registered_deliveries"))} note="Cobertura parcial"/>
     <Metric label="Refações solicitadas pelo cliente" value={number(sum("registered_client_requests"))} note="Registros disponíveis · cobertura parcial"/>
     <Metric label="Investimento em mídia" value="—" note="Consolidação de moeda e cobertura pendente"/>
   </div>
   <p>As entregas incluem entregáveis explicitamente concluídos e peças de calendário com conclusão registrada. Tarefas sem classificação não são consideradas trabalhos contratados. As refações incluem pedidos do cliente registrados nas fontes selecionadas, sem somar os espelhos do calendário no Kanban. Não representam garantia de cobertura integral do mês.</p>
   {authorized&&!reviewed?<p role="status">A composição da equipe ainda não foi confirmada nesta competência. Custos e margens incompletos não são tratados como zero.</p>:null}
 </section>
 <section className="dashboardSection" aria-label="Carteira de clientes">
   <header><div><span>02 / CARTEIRA</span><h2>Carteira de clientes</h2></div><small>Selecione uma empresa para aprofundar</small></header>
   <article className="dashboardSurface"><div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Empresa</th>{financial?<><th>Fee mensal</th><th>Custo direto</th><th>Margem</th><th>Equipe / FTE</th><th>Escopo mensal</th></>:null}<th>Entregas registradas</th><th>Refações do cliente</th><th>Mídia</th></tr></thead><tbody>{rows.map(c=>{const x=financialRow(c.client_id);return <tr key={c.client_id}><td><button type="button" className="ds-link" aria-pressed={selected===c.client_id} onClick={()=>setSelected(c.client_id)}>{c.name}</button></td>{financial?<><td>{money(x?.fee_cents)}</td><td>{money(x?.direct_cost_cents)}</td><td>{pct(x?.margin_bps)}</td><td>{reviewed&&x?number(x.team_size)+" / "+number(x.fte_bps/10000):"—"}</td><td>{number(x?.contracted_work_count)}</td></>:null}<td>{number(c.metrics!.registered_deliveries)}</td><td>{number(c.metrics!.registered_client_requests)}</td><td>—</td></tr>;})}</tbody></table></div>{!rows.length?<p>Nenhuma empresa ativa na carteira.</p>:null}</article>
   {detail?<article className="dashboardSurface"><div className="dashboardCardTitle"><h3>{detail.name}</h3><small>Detalhe gerencial · somente leitura</small></div>
     <div className="dashboardMetrics">
       {financial?<><Metric label="Fee mensal" value={money(f?.fee_cents)}/><Metric label="Custo da equipe" value={money(f?.team_cost_cents)}/><Metric label="Outros custos diretos" value={money(f?.other_direct_cost_cents)}/><Metric label="Resultado direto" value={money(f?.contribution_cents)}/><Metric label="Margem" value={pct(f?.margin_bps)}/><Metric label="Pessoas" value={reviewed?number(f?.team_size):"—"}/><Metric label="Dedicação equivalente (FTE)" value={reviewed&&f?number(f.fte_bps/10000):"—"}/><Metric label="Trabalhos contratados" value={number(f?.contracted_work_count)}/></>:null}
       <Metric label="Entregas registradas" value={number(detail.metrics!.registered_deliveries)} note="Cobertura parcial"/>
       <Metric label="Refações solicitadas pelo cliente" value={number(detail.metrics!.registered_client_requests)} note="Cobertura parcial"/>
       <Metric label="Investimento em mídia" value="—" note="Consolidação pendente"/>
     </div>
     {detail.metrics!.unclassified_completed_tasks>0?<p>Há {number(detail.metrics!.unclassified_completed_tasks)} cartões concluídos sem classificação de entregável. Não foram incluídos no total. Não compare automaticamente entregas registradas com escopo até validar a unidade contratual.</p>:null}
     {onOpenCompany&&operationalClientIds.includes(detail.client_id)?<button type="button" className="ds-button" onClick={()=>onOpenCompany(detail.client_id)}>Acessar Dashboard da empresa</button>:null}
   </article>:null}
 </section>
 </>;
}
