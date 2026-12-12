import {useEffect,useState} from "react";
import {readOrganizationExecutive,type ExecutiveSnapshot} from "../../app/organizations";
import {readFinance,type FinanceMonth,type FinanceRow} from "../../app/organizationFinance";
import "../../styles/clientExecutive.css";
import OrganizationHistory from "./OrganizationHistory";
import OrganizationScenario from "./OrganizationScenario";
import OrganizationDemand from "./OrganizationDemand";
import {scenarioBase} from "../../app/organizationScenario";
import {perDelivery,requestsPer100} from "../../app/organizationIndicators";
import OrganizationCostDetail,{total,type CostDetailKind} from "./OrganizationCostDetail";

const money=(v:number|null|undefined)=>v==null?"—":(v/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const number=(v:number|null|undefined)=>v==null?"—":v.toLocaleString("pt-BR");
const pct=(v:number|null|undefined)=>v==null?"—":number(v/100)+"%";
function monthNow(){const p=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",timeZone:"America/Sao_Paulo"}).formatToParts(new Date());return p.find(x=>x.type==="year")!.value+"-"+p.find(x=>x.type==="month")!.value;}
function Metric({label,value,note,onOpen}:{label:string;value:string;note?:string;onOpen?:()=>void}){
 const content=<><span>{label}</span><strong>{value}</strong>{note?<small>{note}</small>:null}{onOpen?<span className="orgMetricLink">Ver composição ↗</span>:null}</>;
 return onOpen?<button type="button" className="dashboardMetric orgMetricInteractive" aria-label={"Detalhar "+label} onClick={onOpen}>{content}</button>:<article className="dashboardMetric" style={{cursor:"default"}}>{content}</article>;
}
type Company=ExecutiveSnapshot["clients"][number];
type Measure={id:string;label:string;format:(v:number|null|undefined)=>string;get:(c:Company,f:FinanceRow|undefined)=>number|null|undefined;warn?:(v:number)=>boolean};

export default function OrganizationDashboard({org,userId,revision,operationalClientIds=[],onOpenCompany}:{org:string;userId:string;revision:number;operationalClientIds?:string[];onOpenCompany?:(id:string)=>void}){
 const [month,setMonth]=useState(monthNow);
 return <div className="clientExecutive orgExecutive">
   <div className="usersToolbar"><label className="ds-field">Competência<input type="month" value={month} min="2000-01" max="2100-12" onChange={e=>{if(e.target.value)setMonth(e.target.value);}}/></label></div>
   <ExecutiveMonth key={userId+":"+org+":"+month+":"+revision} org={org} userId={userId} month={month} operationalClientIds={operationalClientIds} onOpenCompany={onOpenCompany}/>
 </div>;
}
function ExecutiveMonth({org,userId,month,operationalClientIds,onOpenCompany}:{org:string;userId:string;month:string;operationalClientIds:string[];onOpenCompany?:(id:string)=>void}){
 const [result,setResult]=useState<ExecutiveSnapshot|null>(null);
 const [finance,setFinance]=useState<FinanceMonth|null>(null);
 const [error,setError]=useState(false);
 const initialComparison={selected:"",measureId:"",ascending:false,query:"",attentionOnly:false,expanded:false};
 const [comparisons,setComparisons]=useState({finance:initialComparison,operation:initialComparison});
 const [scenarioOpen,setScenarioOpen]=useState(false);
 const [costDetail,setCostDetail]=useState<{kind:CostDetailKind;company?:string;external?:boolean}|null>(null);
 useEffect(()=>{
   let alive=true;const abort=new AbortController();
   readOrganizationExecutive(userId,org,month,abort.signal).then(r=>{
     if(!alive)return;
     setResult(r);
     if(!r.demo_finance)readFinance(userId,org,month+"-01",abort.signal).then(f=>{if(alive)setFinance(f);}).catch(()=>{});
   }).catch(()=>{if(alive)setError(true);});
   return()=>{alive=false;abort.abort();};
 },[org,userId,month]);
 if(error)return <p role="alert">Não foi possível consultar a carteira. Atualize para tentar novamente.</p>;
 if(!result||result.organization_id!==org||result.month!==month)return <p role="status">Carregando Dashboard…</p>;
 const authorized=finance?.organization_id===org&&finance.month===month+"-01"?finance:null;
 const demo=Boolean(result.demo_finance);
 const financial=result.demo_finance??authorized?.calculated;
 const model=financial?.management_model??authorized?.snapshot.management_model??null;
 const commercialOnly=!demo&&authorized?.access_level==="aggregate";
 const agency=model==="agency",network=model==="network";
 // Real data is deliberately excluded until backend financial granularity is enforced.
 const canSimulate=demo&&network&&org==="9e5a0000-0000-4000-8000-000000000001";
 const rows=result.clients.filter(c=>c.status==="active"&&c.metrics);
 const financialRow=(id:string)=>financial?.companies.find(c=>c.client_id===id);
 const costRows=financial?.companies??[];
 const activeCostRows=costRows.filter(r=>rows.some(c=>c.client_id===r.client_id));
 const openCost=(kind:CostDetailKind,company?:string,external?:boolean)=>commercialOnly?undefined:()=>setCostDetail({kind,company,external});
 const sum=(key:"registered_deliveries"|"registered_client_requests"|"unclassified_completed_tasks")=>rows.reduce((n,c)=>n+c.metrics![key],0);
 const reviewed=demo||authorized?.snapshot.roster_reviewed===true;
 const deliveryLabel=demo?"Trabalhos executados":"Entregas registradas";
 const redoLabel=network?"Refações solicitadas pela unidade":"Refações solicitadas pelo cliente";
 const coverage=demo?"Dados fictícios":"Cobertura parcial";
 const limit=(r:FinanceRow|undefined)=>network?r?.planned_work_count:r?.contracted_work_count;
 const limitLabel=network?"Trabalhos planejados":"Trabalhos contratados";
 // Until account/currency coverage is proven, a real value is a declaration
 // in the authorized monthly finance snapshot, not a platform observation.
 const media=(c:Company,r:FinanceRow|undefined)=>demo?c.metrics?.media_spend_cents:r?.media_spend_cents;
 const observed=(c:Company,provider:"meta_cents"|"google_cents")=>c.metrics?.observed_media?.[provider];
 const mediaTotal=rows.length&&rows.every(c=>media(c,financialRow(c.client_id))!=null)?rows.reduce((n,c)=>n+media(c,financialRow(c.client_id))!,0):null;
 const utilization=(c:Company,r:FinanceRow|undefined)=>{const cap=limit(r);return demo&&cap!=null&&cap>0?Math.round(c.metrics!.registered_deliveries/cap*10000):null;};
 // Counts in the real executive feed are partial and not cohort-matched.
 // Demonstrate ratios only in the exact synthetic portfolio; no inferred real KPI.
 const demoRatios=canSimulate&&!commercialOnly;
 const directCostPerDelivery=(c:Company,r:FinanceRow|undefined)=>demoRatios?perDelivery(r?.direct_cost_cents,c.metrics?.registered_deliveries):null;
 const adjustmentIntensity=(c:Company)=>demoRatios?requestsPer100(c.metrics?.registered_client_requests,c.metrics?.registered_deliveries):null;
 const financialMeasures:Measure[]=[
   ...(agency?[{id:"margin",label:"Margem por cliente",format:pct,get:(_c:Company,r:FinanceRow|undefined)=>r?.margin_bps,warn:(n:number)=>n<0},{id:"profit",label:"Resultado direto",format:money,get:(_c:Company,r:FinanceRow|undefined)=>r?.contribution_cents,warn:(n:number)=>n<0},{id:"revenue",label:"Receita própria",format:money,get:(_c:Company,r:FinanceRow|undefined)=>r?.own_revenue_cents},{id:"commission",label:"Receita adicional sobre mídia",format:money,get:(_c:Company,r:FinanceRow|undefined)=>r?.media_revenue_cents}]:[]),
   {id:"cost",label:"Custo direto",format:money,get:(_c:Company,r:FinanceRow|undefined)=>r?.direct_cost_cents},
   ...(demoRatios?[{id:"unit-cost",label:"Custo direto por entrega",format:money,get:directCostPerDelivery}]:[]),
   {id:"teamcost",label:"Custo da equipe",format:money,get:(_c:Company,r:FinanceRow|undefined)=>r?.team_cost_cents},
   {id:"other",label:"Outros custos diretos",format:money,get:(_c:Company,r:FinanceRow|undefined)=>r?.other_direct_cost_cents},
   {id:"media",label:"Investimento em mídia",format:money,get:media},
   ...(!demo?[{id:"meta-observed",label:"Meta Ads · gasto registrado parcial",format:money,get:(c:Company)=>observed(c,"meta_cents")},{id:"google-observed",label:"Google Ads · gasto registrado parcial",format:money,get:(c:Company)=>observed(c,"google_cents")}]:[]),
 ].filter(m=>!commercialOnly||!["margin","profit","cost","teamcost"].includes(m.id));
 const operationalMeasures:Measure[]=[
   ...(demo?[{id:"scope",label:network?"Utilização do planejamento":"Utilização do escopo",format:pct,get:utilization,warn:(n:number)=>n>10000}]:[]),
   {id:"done",label:deliveryLabel,format:number,get:c=>c.metrics?.registered_deliveries},
   {id:"redo",label:redoLabel,format:number,get:c=>c.metrics?.registered_client_requests},
   ...(demoRatios?[{id:"adjustment-intensity",label:"Solicitações por 100 entregas",format:(v:number|null|undefined)=>v==null?"—":number(v/100),get:adjustmentIntensity}]:[]),
   ...(!demo?[{id:"unclassified",label:"Cartões concluídos sem classificação",format:number,get:(c:Company)=>c.metrics?.unclassified_completed_tasks}]:[]),
   ...(financial&&reviewed&&!commercialOnly?[{id:"fte",label:"Dedicação da equipe (FTE)",format:number,get:(_c:Company,r:FinanceRow|undefined)=>r?.fte_bps!=null?r.fte_bps/10000:null}]:[]),
 ];
 const deficitIds=rows.filter(c=>!commercialOnly&&agency&&(financialRow(c.client_id)?.margin_bps??0)<0).map(c=>c.client_id);
 const overScopeIds=rows.filter(c=>demo&&(utilization(c,financialRow(c.client_id))??0)>10000).map(c=>c.client_id);
 function renderDimension(tab:"finance"|"operation"){
 const {selected,measureId,ascending,query,attentionOnly,expanded}=comparisons[tab];
 const update=(patch:Partial<typeof initialComparison>)=>setComparisons(old=>({...old,[tab]:{...old[tab],...patch}}));
 const setSelected=(selected:string)=>update({selected});
 const setMeasureId=(measureId:string)=>update({measureId});
 const setAscending=(ascending:boolean)=>update({ascending});
 const setQuery=(query:string)=>update({query});
 const setAttentionOnly=(attentionOnly:boolean)=>update({attentionOnly});
 const detail=rows.find(c=>c.client_id===selected);
 const f=detail?financialRow(detail.client_id):undefined;
 const attentionIds=tab==="finance"?deficitIds:overScopeIds;
 const attentionMeasure=tab==="finance"?"margin":"scope";
 const measures=tab==="finance"?financialMeasures:operationalMeasures;
 const measure=measures.find(m=>m.id===measureId)??measures[0];
 const ranked=rows.map(c=>({c,value:measure.get(c,financialRow(c.client_id))})).filter(({c})=>(!attentionOnly||attentionIds.includes(c.client_id))&&c.name.toLocaleLowerCase("pt-BR").includes(query.trim().toLocaleLowerCase("pt-BR"))).sort((a,b)=>a.value==null?(b.value==null?a.c.name.localeCompare(b.c.name,"pt-BR"):1):b.value==null?-1:(ascending?a.value-b.value:b.value-a.value)||a.c.name.localeCompare(b.c.name,"pt-BR"));
 const hasNegative=ranked.some(r=>r.value!=null&&r.value<0);
 const max=Math.max(1,...ranked.map(r=>Math.abs(r.value??0)));
 return <div className="orgExecutiveDimension">
 <section className="dashboardSection" aria-label={tab==="finance"?"Visão financeira":"Visão operacional"}>
   <header><div><span>{tab==="finance"?"01 / FINANCEIRO":"03 / OPERACIONAL"}</span><h2>{tab==="finance"?"Indicadores financeiros":"Indicadores operacionais"}</h2></div><small>{rows.length} empresas ativas{model?" · "+(agency?"Agência":"Rede de empresas"):""}</small></header>
   <div className="dashboardMetrics orgExecutiveMetrics">
     {tab==="finance"&&financial?<>{agency?<><Metric label="Receita própria" value={money(financial.external_revenue_cents)}/>{!commercialOnly?<><Metric label="Custos diretos externos" value={money(financial.external_direct_cost_cents)} onOpen={financial.external_direct_cost_cents!=null?openCost("direct",undefined,true):undefined}/><Metric label="Resultado direto" value={money(financial.external_contribution_cents)}/><Metric label="Margem da carteira" value={pct(financial.external_margin_bps)} note="Margem de contribuição"/></>:null}</>:!commercialOnly?<Metric label="Custos diretos da carteira" value={money(financial.portfolio_direct_cost_cents)} onOpen={openCost("direct")}/>:null}
     {!commercialOnly?<Metric label="Custo da equipe" value={money(total(costRows,"team_cost_cents"))} onOpen={openCost("team")}/>:null}
     <Metric label="Outros custos diretos" value={money(total(costRows,"other_direct_cost_cents"))} onOpen={openCost("other")}/>
     <Metric label="Investimento em mídia" value={money(mediaTotal)} note={demo?coverage:"Valores informados · separado dos custos diretos"}/>
     {agency?<Metric label="Receita adicional sobre mídia" value={money(financial.external_media_revenue_cents)}/>:null}</>:<>
     <Metric label={deliveryLabel} value={number(sum("registered_deliveries"))} note={coverage}/>
     <Metric label={redoLabel} value={number(sum("registered_client_requests"))} note={coverage}/>
     {financial&&!commercialOnly?<Metric label="Profissionais alocados" value={reviewed?number(financial.unique_allocated_workers):"—"} note={reviewed?undefined:"Composição ainda não revisada"}/>:null}
     {!demo?<Metric label="Cartões concluídos sem classificação" value={number(sum("unclassified_completed_tasks"))} note="Não incluídos nas entregas registradas"/>:null}
     {demo?<Metric label={network?"Unidades acima do planejamento":"Clientes acima do escopo"} value={number(rows.filter(c=>(utilization(c,financialRow(c.client_id))??0)>10000).length)}/>:null}
     </>}
   </div>
   {attentionIds.length>0?<div className="orgAttention"><div><span>ATENÇÃO GERENCIAL</span><strong>{attentionIds.length} {tab==="finance"?(attentionIds.length===1?"cliente com margem negativa":"clientes com margem negativa"):(network?"unidade(s) acima do planejamento":"cliente(s) acima do escopo")}</strong><small>{tab==="finance"?"Margem de contribuição registrada.":"Dados demonstrativos; compare o planejado com o executado."}</small></div><button type="button" className="ds-button" onClick={()=>{update({measureId:attentionMeasure,ascending:tab==="finance",query:"",attentionOnly:true,selected:attentionIds[0]});}}>Analisar ↗</button></div>:null}
   {tab==="finance"&&!demo?<p>Valores registrados pelas integrações são parciais e aparecem separados por plataforma. Não substituem o investimento informado ou a base contratual de remuneração.</p>:null}
   {tab==="finance"&&financial&&!model?<p role="status">Defina o modelo gerencial no Cadastro financeiro desta competência. Sem essa definição, a rentabilidade contratual não é exibida.</p>:null}
   {tab==="operation"&&!demo?<p>Contagem parcial dos registros disponíveis. Cartões sem classificação de entregável e eventos espelhados não são somados; o total não certifica todas as rodadas ou entregas do mês.</p>:null}
   {tab==="finance"&&commercialOnly?<p role="status">Acesso financeiro gerencial: custos de pessoal, margens e dados individualizados não estão disponíveis neste nível.</p>:null}
   {tab==="finance"&&authorized&&!commercialOnly&&!reviewed?<p role="status">A composição da equipe ainda não foi confirmada nesta competência. Custos e margens incompletos não são tratados como zero.</p>:null}
 </section>
 <section className="dashboardSection" aria-label={tab==="finance"?"Carteira financeira":"Carteira operacional"}>
   <header><div><span>{tab==="finance"?"02 / CARTEIRA":"04 / CARTEIRA"}</span><h2>Comparativo da carteira</h2></div><small>Selecione uma empresa para aprofundar</small></header>
   <article className="dashboardSurface">
     <div className="usersToolbar orgExecutiveControls">
       <label className="ds-field">Indicador<select value={measure.id} onChange={e=>{setMeasureId(e.target.value);setAttentionOnly(false);}}>{measures.map(m=><option key={m.id} value={m.id}>{m.label}</option>)}</select></label>
       <label className="ds-field">Ordenação<select value={ascending?"asc":"desc"} onChange={e=>setAscending(e.target.value==="asc")}><option value="desc">Maior primeiro</option><option value="asc">Menor primeiro</option></select></label>
       <label className="ds-field">Buscar empresa<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Nome da empresa"/></label>
     </div>
     {attentionOnly?<div className="orgAttentionFilter"><span>Exibindo apenas empresas sinalizadas</span><button type="button" className="ds-button" onClick={()=>setAttentionOnly(false)}>Ver todas</button></div>:null}
     <div className={"orgExecutiveComparison"+(ranked.length>5&&!expanded?" is-limited":"")} tabIndex={ranked.length>5&&!expanded?0:undefined} aria-label="Empresas ordenadas">{ranked.map(({c,value})=><button type="button" className="orgExecutiveCompany" key={c.client_id} aria-label={c.name+": "+measure.format(value)} aria-pressed={selected===c.client_id} onClick={()=>setSelected(c.client_id)}>
       <span className="orgExecutiveCompanyName">{c.name}</span>
       <span className={"orgExecutiveTrack"+(hasNegative?" is-diverging":"")} aria-hidden="true">{value!=null?<span className={"orgExecutiveBar"+((measure.warn?.(value)||value<0)?" is-warning":"")} style={{left:hasNegative?(value<0?50-Math.abs(value)/max*50:50)+"%":"0%",width:Math.abs(value)/max*(hasNegative?50:100)+"%"}}/>:null}</span>
       <strong className="orgExecutiveValue">{measure.format(value)}</strong>
       <span aria-hidden="true">›</span>
     </button>)}</div>
     {!ranked.length?<p>Nenhuma empresa encontrada.</p>:null}
     {ranked.length>5?<div className="orgComparisonFooter"><small>{ranked.length} empresas · {expanded?"lista completa":"role para ver todas"}</small><button type="button" className="ds-button" aria-expanded={expanded} onClick={()=>update({expanded:!expanded})}>{expanded?"Recolher":"Expandir"}</button></div>:null}
     {measure.id==="unit-cost"?<p><small>Dados fictícios · custo direto alocado (sem verba de mídia) dividido pelas entregas da competência. Não representa custo de cada peça.</small></p>:null}
     {measure.id==="adjustment-intensity"?<p><small>Dados fictícios · solicitações no mês por 100 entregas no mês; não é percentual de peças refeitas. Uma peça pode ter várias solicitações.</small></p>:null}
     <small>Valores indisponíveis aparecem como —, nunca como zero.</small>
   </article>
   {detail?<article className="dashboardSurface"><div className="dashboardCardTitle"><h3>{detail.name}</h3><small>Detalhe gerencial · somente leitura</small></div>
     <div className="dashboardMetrics">
       {tab==="finance"&&financial?<>{agency?<><Metric label="Fee mensal" value={money(f?.fee_cents)}/><Metric label="Receita adicional sobre mídia" value={money(f?.media_revenue_cents)} note={f?.media_remuneration==="included"?"Incluída no fee":f?.media_remuneration==="percentage"?"Percentual sobre a base contratual":undefined}/><Metric label="Receita própria total" value={money(f?.own_revenue_cents)}/>{!commercialOnly?<><Metric label="Resultado direto" value={money(f?.contribution_cents)}/><Metric label="Margem" value={pct(f?.margin_bps)}/></>:null}</>:null}
       {!commercialOnly?<Metric label="Custo da equipe" value={money(f?.team_cost_cents)} onOpen={openCost("team",detail.client_id)}/>:null}<Metric label="Outros custos diretos" value={money(f?.other_direct_cost_cents)} onOpen={openCost("other",detail.client_id)}/>{!commercialOnly?<Metric label="Custo direto total" value={money(f?.direct_cost_cents)} onOpen={openCost("direct",detail.client_id)}/>:null}<Metric label="Investimento em mídia" value={money(media(detail,f))} note={demo?coverage:"Valor informado no Cadastro"}/>
       {demoRatios?<Metric label="Custo direto por entrega" value={money(directCostPerDelivery(detail,f))} note="Dados fictícios · custo direto sem mídia"/>:null}
       {!demo?<><Metric label="Meta Ads · gasto registrado" value={money(observed(detail,"meta_cents"))} note="BRL · cobertura não certificada"/><Metric label="Google Ads · gasto registrado" value={money(observed(detail,"google_cents"))} note="BRL · cobertura não certificada"/></>:null}</>:<>
       {financial?<><Metric label={limitLabel} value={number(limit(f))}/>{!commercialOnly?<><Metric label="Pessoas" value={reviewed?number(f?.team_size):"—"}/><Metric label="Dedicação equivalente (FTE)" value={reviewed&&f?.fte_bps!=null?number(f.fte_bps/10000):"—"}/></>:null}</>:null}
       <Metric label={deliveryLabel} value={number(detail.metrics!.registered_deliveries)} note={coverage}/><Metric label={redoLabel} value={number(detail.metrics!.registered_client_requests)} note={coverage}/>
       {demoRatios?<Metric label="Solicitações por 100 entregas" value={number(adjustmentIntensity(detail)==null?null:adjustmentIntensity(detail)!/100)} note="Não é percentual de peças refeitas · dados fictícios"/>:null}
       {!demo?<Metric label="Cartões concluídos sem classificação" value={number(detail.metrics!.unclassified_completed_tasks)} note="Fora da contagem de entregas"/>:null}</>}
     </div>
     {tab==="operation"&&demo&&limit(f)!=null?<p><strong>{network?"Planejamento":"Escopo"}:</strong> {number(detail.metrics!.registered_deliveries)} de {number(limit(f))} trabalhos. {detail.metrics!.registered_deliveries>limit(f)!?<strong>{number(detail.metrics!.registered_deliveries-limit(f)!)} acima do {network?"planejamento":"escopo"}.</strong>:"Dentro do limite."}</p>:null}
     {tab==="operation"&&!demo&&detail.metrics!.unclassified_completed_tasks>0?<p>Há {number(detail.metrics!.unclassified_completed_tasks)} cartões concluídos sem classificação de entregável. Não compare automaticamente entregas registradas com escopo até validar a unidade contratual.</p>:null}
     {onOpenCompany&&operationalClientIds.includes(detail.client_id)?<button type="button" className="ds-button" onClick={()=>onOpenCompany(detail.client_id)}>Acessar Dashboard da empresa</button>:null}
   </article>:null}
 </section>
 </div>;
 }
 return <>
 {demo?<p role="status"><strong>Ambiente demonstrativo · dados fictícios.</strong> Cenário ilustrativo da rede por competência, não representa registros financeiros editáveis.</p>:null}
 {canSimulate?<div className="orgExecutiveActions"><button type="button" className="ds-button" onClick={()=>{setCostDetail(null);setScenarioOpen(true);}}>Simular cenário ↗</button></div>:null}
 {financial?renderDimension("finance"):null}
 {financial?<OrganizationHistory key={commercialOnly?"commercial":"full"} commercialOnly={commercialOnly} org={org} userId={userId} month={month} demo={demo} agency={agency} current={financial} inline onClose={()=>{}}/>:null}
 {renderDimension("operation")}
 <OrganizationDemand org={org} month={month} companies={rows} demo={demo}/>
 {scenarioOpen&&canSimulate&&result.demo_finance?<OrganizationScenario month={month} base={scenarioBase(result.demo_finance.companies)} companies={rows} adviceAccess={result.scenario_advice_available===true?{org,userId}:undefined} onClose={()=>setScenarioOpen(false)}/>:null}
 {costDetail&&financial&&!commercialOnly?<OrganizationCostDetail key={costDetail.kind+":"+costDetail.company+":"+costDetail.external} kind={costDetail.kind} rows={costDetail.company?activeCostRows.filter(r=>r.client_id===costDetail.company):costDetail.external?costRows.filter(r=>r.kind==="external"):costRows} companyName={costDetail.company?rows.find(c=>c.client_id===costDetail.company)?.name??"Empresa":costDetail.external?"Contratos externos da competência":"Toda a carteira da competência"} demo={demo} reviewed={reviewed} onClose={()=>setCostDetail(null)}/>:null}
 </>;
}
