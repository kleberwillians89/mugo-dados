import {useEffect,useState} from "react";
import {readOrganizationExecutive,type ExecutiveSnapshot} from "../../app/organizations";
import "../../styles/clientExecutive.css";
import OrganizationScenario from "./OrganizationScenario";
import OrganizationPrivateScenario from "./OrganizationPrivateScenario";
import OrganizationDemand from "./OrganizationDemand";
import {scenarioBase} from "../../app/organizationScenario";
import {requestsPer100} from "../../app/organizationIndicators";
import {DEMO_ORG} from "../../app/organizationDemand";

const number=(v:number|null|undefined)=>v==null?"—":v.toLocaleString("pt-BR");
const pct=(v:number|null|undefined)=>v==null?"—":number(v/100)+"%";
function monthNow(){const p=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",timeZone:"America/Sao_Paulo"}).formatToParts(new Date());return p.find(x=>x.type==="year")!.value+"-"+p.find(x=>x.type==="month")!.value;}
function Metric({label,value,note}:{label:string;value:string;note?:string}){
 return <article className="dashboardMetric"><span>{label}</span><strong>{value}</strong>{note?<small>{note}</small>:null}</article>;
}
type Company=ExecutiveSnapshot["clients"][number];
type Measure={id:string;label:string;format:(v:number|null|undefined)=>string;get:(c:Company)=>number|null|undefined;warn?:(v:number)=>boolean;note?:string};

export default function OrganizationDashboard({org,userId,revision,operationalClientIds=[],onOpenCompany}:{org:string;userId:string;revision:number;operationalClientIds?:string[];onOpenCompany?:(id:string)=>void}){
 const [month,setMonth]=useState(monthNow);
 return <div className="clientExecutive orgExecutive">
   <div className="usersToolbar"><label className="ds-field">Competência<input type="month" value={month} min="2000-01" max="2100-12" onChange={e=>{if(e.target.value)setMonth(e.target.value);}}/></label></div>
   <ExecutiveMonth key={userId+":"+org+":"+month+":"+revision} org={org} userId={userId} month={month} operationalClientIds={operationalClientIds} onOpenCompany={onOpenCompany}/>
 </div>;
}
function ExecutiveMonth({org,userId,month,operationalClientIds,onOpenCompany}:{org:string;userId:string;month:string;operationalClientIds:string[];onOpenCompany?:(id:string)=>void}){
 const [result,setResult]=useState<ExecutiveSnapshot|null>(null);
 const [error,setError]=useState(false);
 const [selected,setSelected]=useState("");
 const [ascending,setAscending]=useState(false);
 const [query,setQuery]=useState("");
 const [attentionOnly,setAttentionOnly]=useState(false);
 const [expanded,setExpanded]=useState(false);
 const [scenarioOpen,setScenarioOpen]=useState(false);
 useEffect(()=>{
   let alive=true;const abort=new AbortController();
   readOrganizationExecutive(userId,org,month,abort.signal).then(r=>{if(alive)setResult(r);}).catch(()=>{if(alive)setError(true);});
   return()=>{alive=false;abort.abort();};
 },[org,userId,month]);
 if(error)return <p role="alert">Não foi possível consultar a carteira. Atualize para tentar novamente.</p>;
 if(!result||result.organization_id!==org||result.month!==month)return <p role="status">Carregando Dashboard…</p>;
 const demo=org===DEMO_ORG&&result.demo_finance?.management_model==="network";
 const rows=result.clients.filter(c=>c.status==="active"&&c.metrics);
 // Only the reserved synthetic fixture may supply operational assumptions.
 // No request for a real organization's financial snapshot.
 const demoRow=(id:string)=>demo?result.demo_finance?.companies.find(c=>c.client_id===id):undefined;
 const limit=(c:Company)=>demoRow(c.client_id)?.planned_work_count;
 const utilization=(c:Company)=>{const cap=limit(c);return demo&&cap!=null&&cap>0?Math.round(c.metrics!.registered_deliveries/cap*10000):null;};
 const adjustmentIntensity=(c:Company)=>demo?requestsPer100(c.metrics?.registered_client_requests,c.metrics?.registered_deliveries):null;
 const operationRow=(c:Company)=>!demo&&result.operations?.reviewed?result.operations.companies.find(x=>x.client_id===c.client_id):undefined;
 const fte=(c:Company)=>{const v=demo?demoRow(c.client_id)?.fte_bps:operationRow(c)?.dedication_bps;return v==null?null:v/10000;};
 const deliveryLabel=demo?"Trabalhos executados":"Entregas registradas";
 const redoLabel=demo?"Refações solicitadas pela unidade":"Refações solicitadas pelo cliente";
 const coverage=demo?"Dados fictícios":"Cobertura parcial";
 const measures:Measure[]=[
  {id:"scope",label:"Escopo contratado x Entrega realizada",format:pct,get:utilization,warn:n=>n>10000,note:demo?"Executado ÷ planejado na rede demonstrativa.":"Aguardando fonte operacional de escopo homologada."},
  {id:"done",label:deliveryLabel,format:number,get:c=>c.metrics?.registered_deliveries},
  {id:"redo",label:redoLabel,format:number,get:c=>c.metrics?.registered_client_requests},
  {id:"adjustment-intensity",label:"Solicitações por 100 entregas",format:v=>v==null?"—":number(v/100),get:adjustmentIntensity,note:demo?"Solicitações e entregas no mês. Não é percentual de peças refeitas.":"Aguardando validação da cobertura e comparabilidade dos registros."},
  {id:"fte",label:"Dedicação da equipe (FTE)",format:number,get:fte,note:demo?"Dedicação equivalente da equipe.":result.operations?.reviewed?"Equivalentes de dedicação por alocação; não mede horas trabalhadas.":"Aguardando revisão do Cadastro operacional."},
  ...(!demo?[{id:"unclassified",label:"Cartões concluídos sem classificação",format:number,get:(c:Company)=>c.metrics?.unclassified_completed_tasks,note:"Não incluídos nas entregas registradas."}]:[]),
 ];
 const attentionIds=rows.filter(c=>(utilization(c)??0)>10000).map(c=>c.client_id);
 const detail=rows.find(c=>c.client_id===selected);
 const filtered=rows.filter(c=>(!selected||c.client_id===selected)&&(!attentionOnly||attentionIds.includes(c.client_id))&&c.name.toLocaleLowerCase("pt-BR").includes(query.trim().toLocaleLowerCase("pt-BR")));
 const sum=(key:"registered_deliveries"|"registered_client_requests"|"unclassified_completed_tasks")=>filtered.length?filtered.reduce((n,c)=>n+c.metrics![key],0):null;
 const clearSelection=()=>{setSelected("");setAttentionOnly(false);};
 return <>
 {demo?<p role="status"><strong>Ambiente demonstrativo · dados fictícios.</strong> Cenário ilustrativo da rede por competência.</p>:null}
 {(demo||result.private_scenario_available===true)?<div className="orgExecutiveActions"><button type="button" className="ds-button" onClick={()=>setScenarioOpen(true)}>Simular cenário ↗</button></div>:null}
 <section className="dashboardSection" aria-label="Visão operacional">
 <header><div><span>01 / OPERACIONAL</span><h2>Indicadores operacionais</h2></div><small>{detail?detail.name:filtered.length+" empresas no recorte"}</small></header>
 <div className="dashboardMetrics orgExecutiveMetrics">
 <Metric label={deliveryLabel} value={number(sum("registered_deliveries"))} note={coverage}/>
 <Metric label={redoLabel} value={number(sum("registered_client_requests"))} note={coverage}/>
 {demo?<Metric label="Unidades acima do planejamento" value={number(filtered.filter(c=>(utilization(c)??0)>10000).length)}/>:<Metric label="Cartões concluídos sem classificação" value={number(sum("unclassified_completed_tasks"))} note="Não incluídos nas entregas registradas"/>}
 </div>
 {attentionIds.length>0?<div className="orgAttention"><div><span>ATENÇÃO GERENCIAL</span><strong>{attentionIds.length} unidade(s) acima do planejamento</strong><small>Dados demonstrativos.</small></div><button type="button" className="ds-button" onClick={()=>{setSelected("");setQuery("");setAttentionOnly(true);}}>Analisar ↗</button></div>:null}
 {!demo?<p>Contagem parcial dos registros disponíveis. Os totais não certificam todas as rodadas ou entregas do mês.</p>:null}
 </section>
 <section className="dashboardSection" aria-label="Carteira operacional">
 <header><div><span>02 / CARTEIRA</span><h2>Comparativo da carteira</h2></div><small>Todos os indicadores · clique em uma empresa para filtrar</small></header>
 <div className="usersToolbar orgExecutiveControls">
 <label className="ds-field">Ordenação<select value={ascending?"asc":"desc"} onChange={e=>setAscending(e.target.value==="asc")}><option value="desc">Maior primeiro</option><option value="asc">Menor primeiro</option></select></label>
 <label className="ds-field">Buscar empresa<input value={query} onChange={e=>{setQuery(e.target.value);setSelected("");setAttentionOnly(false);}} placeholder="Nome da empresa"/></label>
 </div>
 {detail||attentionOnly?<div className="orgAttentionFilter"><span>{detail?"Empresa selecionada: "+detail.name:"Exibindo empresas sinalizadas"}</span><button type="button" className="ds-button" onClick={clearSelection}>Ver todas</button></div>:null}
 <div className="orgPortfolioCharts">{measures.map(measure=>{
  const ranked=filtered.map(c=>({c,value:measure.get(c)})).sort((a,b)=>a.value==null?(b.value==null?a.c.name.localeCompare(b.c.name,"pt-BR"):1):b.value==null?-1:(ascending?a.value-b.value:b.value-a.value)||a.c.name.localeCompare(b.c.name,"pt-BR"));
  const max=Math.max(1,...rows.map(c=>Math.abs(measure.get(c)??0)));
  return <article className="dashboardSurface" key={measure.id} aria-label={measure.label} data-measure={measure.id}>
    <div className="dashboardCardTitle"><h3>{measure.label}</h3><small>{coverage}</small></div>
    <div className={"orgExecutiveComparison"+(ranked.length>5&&!expanded?" is-limited":"")} tabIndex={ranked.length>5&&!expanded?0:undefined} aria-label={"Empresas ordenadas: "+measure.label}>{ranked.map(({c,value})=><button type="button" className="orgExecutiveCompany" key={c.client_id} aria-label={c.name+": "+measure.format(value)} aria-pressed={selected===c.client_id} onClick={()=>setSelected(old=>old===c.client_id?"":c.client_id)}>
      <span className="orgExecutiveCompanyName">{c.name}</span>
      <span className="orgExecutiveTrack" aria-hidden="true">{value!=null?<span className={"orgExecutiveBar"+(measure.warn?.(value)?" is-warning":"")} style={{width:Math.abs(value)/max*100+"%"}}/>:null}</span>
      <strong className="orgExecutiveValue">{measure.format(value)}</strong><span aria-hidden="true">›</span>
    </button>)}</div>
    {!ranked.length?<p>Nenhuma empresa encontrada.</p>:null}
    {measure.note?<small>{measure.note}</small>:null}
  </article>;
 })}</div>
 {filtered.length>5?<div className="orgComparisonFooter"><small>{filtered.length} empresas · {expanded?"lista completa":"role para ver todas"}</small><button type="button" className="ds-button" aria-expanded={expanded} onClick={()=>setExpanded(v=>!v)}>{expanded?"Recolher":"Expandir"}</button></div>:null}
 <small>Ordenação independente em cada gráfico. Escalas preservadas ao selecionar uma empresa. Valores indisponíveis aparecem como —, nunca como zero.</small>
 {detail?<article className="dashboardSurface"><div className="dashboardCardTitle"><h3>{detail.name}</h3><small>Detalhe gerencial · somente leitura</small></div>
 <div className="dashboardMetrics">
 {demo?<><Metric label="Trabalhos planejados" value={number(limit(detail))}/><Metric label="Pessoas" value={number(demoRow(detail.client_id)?.team_size)}/></>:operationRow(detail)?<Metric label="Escopo informado" value={number(operationRow(detail)?.planned_work_count)} note="Comparabilidade com entregas ainda não homologada."/>:null}
 {measures.map(m=><Metric key={m.id} label={m.label} value={m.format(m.get(detail))}/>)}
 </div>
 {demo&&limit(detail)!=null?<p><strong>Planejamento:</strong> {number(detail.metrics!.registered_deliveries)} de {number(limit(detail))} trabalhos. {detail.metrics!.registered_deliveries>limit(detail)!?<strong>{number(detail.metrics!.registered_deliveries-limit(detail)!)} acima do planejamento.</strong>:"Dentro do limite."}</p>:null}
 {onOpenCompany&&operationalClientIds.includes(detail.client_id)?<button type="button" className="ds-button" onClick={()=>onOpenCompany(detail.client_id)}>Acessar Dashboard da empresa</button>:null}
 </article>:null}
 </section>
 <OrganizationDemand org={org} month={month} companies={rows} demo={demo} selectedCompany={selected}/>
 {scenarioOpen&&result.private_scenario_available===true?<OrganizationPrivateScenario org={org} userId={userId} month={month} selectedCompany={selected} onClose={()=>setScenarioOpen(false)}/>:null}
 {scenarioOpen&&result.private_scenario_available!==true&&demo&&result.demo_finance?<OrganizationScenario month={month} base={scenarioBase(result.demo_finance.companies)} companies={rows} onClose={()=>setScenarioOpen(false)}/>:null}
 </>;
}
