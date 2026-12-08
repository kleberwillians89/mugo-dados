import {useEffect,useRef,useState,type ReactNode} from "react";
import {getActiveClientId} from "../../app/activeClient";
import {formatMetric,reportDate,reportPeriod,sourceLabel,validReport,comparableReportMetric,type ReportKind} from "../../app/intelligenceReport";
import {type IntelligenceAnalysisRecord} from "../../app/intelligenceTypes";
import {captureStrategicReport,readStrategicReport,saveStrategicNote,loadStrategicPeriod,prepareStrategicPeriod,downloadStrategicPdf,type StrategicState,type Topic} from "../../app/strategicReport";
import {getPathForRoute,navigateToAppRoute,type AppRoute} from "../../app/routes";
import {useOptionalPeriod,type Period} from "../../app/PeriodContext";
import "../../styles/strategic-report.css";
import StrategicMemory from "./StrategicMemory";

const topicNames:Record<Topic,string>={executive:"Síntese executiva",performance:"Desempenho",consumer:"A voz do consumidor",market:"Inteligência de mercado",next_steps:"Insights e próximos passos"};
const sourceRoute=(id:string):AppRoute|null=>{
  if(id.startsWith("meta_campaign_"))return "media";
  const routes:Record<string,AppRoute>={paid_media:"media",meta:"meta",meta_ads:"media",google_ads:"google",ga4:"google",shopify:"ecommerce",fbits:"ecommerce",fbits_official:"ecommerce",commerce:"ecommerce",instagram:"channels",instagram_content:"channels",whatsapp:"whatsapp",crm:"origins",email_marketing:"email_marketing"};
  return routes[id]||null;
};
const today=()=>new Intl.DateTimeFormat("sv-SE",{timeZone:"America/Sao_Paulo",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
const prior=(kind:ReportKind)=>{
  const start=reportPeriod(kind,today()).start;
  const day=new Date(start+"T12:00:00Z");day.setUTCDate(day.getUTCDate()-1);return day.toISOString().slice(0,10);
};
const statusText=(status:string|undefined)=>status==="unavailable"?"Fonte indisponível na captura.":status==="no_data"?"Nenhum registro encontrado no período; a cobertura não está confirmada.":"";
function SourceLink({route,period,children}:{route:AppRoute;period:Period;children:ReactNode}){
  const ctx=useOptionalPeriod();
  return <a href={getPathForRoute(route)} onClick={e=>{if(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;e.preventDefault();ctx?.setPeriod(period);navigateToAppRoute(route);}}>{children} ↗</a>;
}
function TopicNote({topic,state,id,onSave,canEdit}:{topic:Topic;state:StrategicState;id:string;canEdit:boolean;onSave:(state:StrategicState)=>void}){
  const mine=state.notes.find(n=>n.topic===topic&&n.mine);
  const [body,setBody]=useState(mine?.body||"");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const client=getActiveClientId();
  useEffect(()=>{setBody(mine?.body||"");},[id,mine?.body]);
  async function save(){
    if(!canEdit||busy||getActiveClientId()!==client)return;
    setBusy(true);setError("");setNotice("");
    try{const result=await saveStrategicNote(id,topic,body);if(getActiveClientId()===client){onSave(result);setNotice("Comentário salvo nesta versão.");}}
    catch{setError("Não foi possível salvar. Seu texto continua aqui.");}
    finally{setBusy(false);}
  }
  const entries=state.notes.filter(n=>n.topic===topic&&n.body.trim());
  if(!canEdit&&!entries.length)return null;
  return <details className="strategicNote"><summary>{entries.length?"Comentários sobre a análise · "+entries.length:"Comentar análise"}</summary>
    {entries.map((n,i)=><div key={i} className="strategicNoteText"><b>{n.author_name}{n.mine?" (você)":""}</b><p>{n.body}</p><small>{reportDate(n.updated_at)}</small></div>)}
    {canEdit?<><label>Seu comentário sobre {topicNames[topic].toLowerCase()}<textarea rows={4} maxLength={3000} value={body} onChange={e=>{setBody(e.target.value);setNotice("");}} placeholder="Acrescente contexto, interpretação ou uma recomendação."/></label>
    <button type="button" className="ds-button" disabled={busy||body.trim()===(mine?.body||"")} onClick={()=>void save()}>{busy?"Salvando…":"Salvar comentário"}</button>
    {notice?<small role="status">{notice}</small>:null}{error?<p role="alert">{error}</p>:null}</>:null}
  </details>;
}
const isScopedRecord=(record:IntelligenceAnalysisRecord)=>{const marker=(record.data_quality as {commercial_report_scope?:unknown}).commercial_report_scope;return typeof marker==="string"&&marker.startsWith("commercial-report-v1:");};
type ReportAccess={restricted?:boolean;allowedRoutes?:readonly AppRoute[]};
export function StrategicDocument({record,state,onSave,canEdit,restricted=false,allowedRoutes=[]}:{record:IntelligenceAnalysisRecord;state:StrategicState;canEdit:boolean;onSave:(state:StrategicState)=>void}&ReportAccess){
  const scoped=restricted||isScopedRecord(record);
  const mayLink=(route:AppRoute)=>!scoped||allowedRoutes.includes(route);
  const link=(route:AppRoute,label:ReactNode)=>(mayLink(route)?<SourceLink route={route} period={period}>{label}</SourceLink>:null);
  const period={start:record.period_start,end:record.period_end};
  const analysis=record.analysis!;
  const metrics=record.metrics_snapshot.filter(m=>m.value!=null&&["confirmed","partial"].includes(m.status));
  const byId=new Map(metrics.map(m=>[m.id,m]));
  const insights=analysis.insights.filter(i=>i.metric_ids.length>0&&i.metric_ids.every(id=>byId.has(id)));
  const routes=[...new Set(metrics.map(m=>m.source))].map(id=>({id,route:sourceRoute(id)})).filter(x=>x.route&&mayLink(x.route));
  const evidence=state.evidence||{};
  const comments=evidence.comments,clipping=evidence.clipping;
  const sourceLinks=routes.length?<div className="strategicLinks">{routes.map(({id,route})=><SourceLink key={id} route={route!} period={period}>{sourceLabel(id)}</SourceLink>)}</div>:null;
  const sourceNames:Record<string,string>={comments:"Comentários",clipping:"Clipping",benchmark:"Benchmark",brand_context:"Contexto da Marca"};
  const sourceRoutes:Record<string,AppRoute>={comments:"engagement",clipping:"clipping",benchmark:"benchmark",brand_context:"brand_ai"};
  const synthesis=evidence.synthesis;
  const refs=synthesis?.references||{};
  const sourceFor=(eid:string)=>refs[eid]?.source||eid;
  const fieldLabels:Record<string,string>={segment:"Segmento",product_description:"Produto",audience:"Público",positioning:"Posicionamento",differentiators:"Diferenciais",goals:"Objetivos"};
  const reference=(eid:string)=>{
    const ref=refs[eid],source=sourceFor(eid);
    const suffix=eid.split(":")[1];
    const offset=suffix?suffix.charCodeAt(0)-97:-1;
    const original=source==="clipping"?clipping?.articles?.[offset]:source==="benchmark"?evidence.benchmark?.observations?.[offset]:undefined;
    return <li key={eid}>{mayLink(sourceRoutes[source])?link(sourceRoutes[source],sourceNames[source]):<b>{sourceNames[source]}</b>}
      {ref?.title?<p>{ref.title}{ref.observed_at?" · "+reportDate(ref.observed_at):""}</p>:null}
      {original?.url&&/^https?:\/\//i.test(original.url)?<a href={original.url} target="_blank" rel="noopener noreferrer">Fonte original ↗</a>:null}
      {source==="brand_context"&&ref?.fields?<><small>Contexto editorial vigente na preparação, não histórico.</small><ul>{Object.entries(ref.fields).map(([k,v])=><li key={k}>{fieldLabels[k]||k}: {v}</li>)}</ul></>:null}
      {source==="comments"&&ref?.sample_count!=null?<p>Amostra registrada: {ref.sample_count}{ref.truncated?" (limitada)":""}. {Object.entries(ref.sentiment||{}).map(([k,v])=>k+": "+v).join(" · ")}</p>:null}
    </li>;
  };
  const signals=(id:Topic)=>{
    const generated=(synthesis?.findings||[]).filter(item=>item.topic===id&&item.evidence_ids.length>0&&item.evidence_ids.every(eid=>!!refs[eid])&&item.metric_ids.length>0&&item.metric_ids.every(mid=>byId.get(mid)?.status==="confirmed"));
    return (generated.length?generated:(state.transversal||[]).filter(item=>item.topic===id)).filter(item=>item.metric_ids.length>0&&item.metric_ids.every(mid=>byId.has(mid))&&item.evidence_ids.length>0&&item.evidence_ids.every(eid=>sourceRoutes[sourceFor(eid)])).map(item=><div className="strategicInsight" key={item.id}>
      <small>{generated.includes(item)?"IA · ":""}{item.kind==="hypothesis"?"Hipótese a investigar":"Ponto de investigação"}</small><h4>{item.title}</h4><p>{item.interpretation}</p><p><b>O que recomendamos:</b> {item.recommendation}</p>
      <details><summary>Entenda as evidências</summary><ul>{item.metric_ids.map(mid=>{const m=byId.get(mid)!;return <li key={mid}>{m.label}: {formatMetric(m)} · {sourceLabel(m.source)}{comparableReportMetric(m)?" · "+m.variation_percent!.toLocaleString("pt-BR")+"% vs. base anterior":""}</li>;})}</ul><ul>{item.evidence_ids.map(reference)}</ul><p>{item.limitation}</p></details>
    </div>);
  };
  const topic=(id:Topic,index:string,children:ReactNode)=><section className="strategicTopic"><h3><span>{index}</span> {topicNames[id]}</h3>{children}{signals(id)}<TopicNote key={record.id+id} topic={id} state={state} id={record.id} onSave={onSave} canEdit={canEdit}/></section>;
  return <article className="strategicDocument">
    <header><small>MUGOVERSO · INTELIGÊNCIA ESTRATÉGICA</small><h2>Entender o que passou.<br/>Enxergar o que vem pela frente.</h2><p>{reportDate(period.start)} a {reportDate(period.end)}</p>{scoped?<p className="libHint">Análise limitada às fontes autorizadas nesta versão. Fontes ausentes não representam resultado zero.</p>:null}<small>Análise de {reportDate(record.completed_at||record.created_at)} · Evidências complementares registradas em {reportDate(state.captured_at||"")}</small></header>
    {topic("executive","01",<><p className="strategicLead">{analysis.executive.overall}</p><p><b>Prioridade:</b> {analysis.executive.priority_action}</p>{sourceLinks}{link("brand_ai","Contexto da Marca")}</>)}
    {topic("performance","02",<><p>{analysis.executive.main_change}</p>{insights.slice(0,5).map((i,n)=><div className="strategicInsight" key={n}><h4>{i.title}</h4><p>{i.interpretation}</p><details><summary>Entenda as evidências</summary><ul>{i.metric_ids.map(id=>{const m=byId.get(id)!;return <li key={id}>{m.label}: {formatMetric(m)} · {sourceLabel(m.source)}{comparableReportMetric(m)?" · "+m.variation_percent!.toLocaleString("pt-BR")+"% vs. base anterior":""}</li>;})}</ul><p>Confiança da análise: {i.confidence==="high"?"alta":i.confidence==="medium"?"média":"baixa"}.</p></details></div>)}
      {!insights.length?<p>Não há cruzamentos sustentados suficientes nesta análise.</p>:null}
      <details><summary>Todos os indicadores e cobertura</summary><ul>{record.metrics_snapshot.map(m=><li key={m.id}>{m.label}: {formatMetric(m)} · {sourceLabel(m.source)}</li>)}</ul><p>{record.data_quality.message}</p><p>Dados ausentes não equivalem a zero. As comparações utilizam a janela anterior de mesma duração do motor atual.</p></details>{sourceLinks}</>)}
    {topic("consumer","03",<><p>{comments?.status==="observed"?("Foram encontrados "+(comments?.truncated?"pelo menos ":"")+comments?.sample_count+" comentários registrados no Instagram."):comments?statusText(comments.status):"Comentários não incluídos nesta análise."}</p>
      {comments?.sentiment&&comments?.status==="observed"?<><p>{Object.entries(comments?.sentiment).map(([k,v])=>({positivo:"Positivos",neutro:"Neutros",negativo:"Negativos",misto:"Mistos",sem_analise:"Sem análise"}[k]||k)+": "+v).join(" · ")}</p><small>Classificação já existente no Mugoverso, não uma pesquisa representativa da percepção da marca.</small></>:null}
      {comments?.themes?.length?<details><summary>Temas classificados nos comentários</summary><ul>{comments?.themes.map(t=><li key={t.theme+t.sentiment}>{t.theme} · {t.sentiment} · {t.count}</li>)}</ul><small>Temas previamente classificados; não representam pesquisa de mercado.</small></details>:null}
      {(!scoped||["engagement","brand_health","whatsapp"].some(route=>mayLink(route as AppRoute)))?<><p>Consulte as fontes disponíveis para aprofundar dúvidas e objeções.</p><div className="strategicLinks">{link("engagement","Comentários")}{link("brand_health","Saúde da Marca")}{link("whatsapp","WhatsApp")}</div></>:null}</>)}
    {topic("market","04",<><p>{clipping?.status==="observed"?("Clipping: "+(clipping?.truncated?"amostra limitada a ":"")+clipping?.sample_count+" matérias do período consultadas."):clipping?statusText(clipping.status):"Clipping não incluído nesta análise."}</p>
      {clipping?.articles?.map(a=><div className="strategicInsight" key={a.id}><h4>{a.title}</h4><small>{a.source} · {reportDate(a.published_at||"")}</small>{a.url&&/^https?:\/\//i.test(a.url)?<p><a href={a.url} target="_blank" rel="noopener noreferrer">Ler a matéria original ↗</a></p>:null}</div>)}
      {evidence.benchmark?<><p>Benchmark: {evidence.benchmark.status==="observed"?"Observações registradas no período.":statusText(evidence.benchmark.status)}</p>{evidence.benchmark.observations?.map(o=><div className="strategicInsight" key={o.id}><h4>{o.title}</h4><small>Observado em {reportDate(o.observed_at)}</small>{o.url&&/^https?:\/\//i.test(o.url)?<p><a href={o.url} target="_blank" rel="noopener noreferrer">Consultar fonte original ↗</a></p>:null}</div>)}</>:<p>Benchmark: não capturado nesta versão.</p>}
      {!scoped||mayLink("radar")?<p>Radar: tendências atuais podem ser consultadas, mas não há histórico verificado para atribuí-las a este período.</p>:null}<div className="strategicLinks">{link("clipping","Clipping")}{link("radar","Radar atual")}{link("benchmark","Benchmark")}</div></>)}
    {topic("next_steps","05",<><p>{analysis.executive.opportunity}</p>{analysis.actions.filter(a=>byId.has(a.metric_id)).slice(0,5).map((a,n)=><div className="strategicInsight" key={n}><h4>{a.recommendation}</h4><p>{a.justification}</p><small>Indicador de acompanhamento: {byId.get(a.metric_id)!.label} · {sourceLabel(byId.get(a.metric_id)!.source)}</small>{a.impact_expected?<p>Resultado esperado (hipótese): {a.impact_expected}</p>:null}</div>)}{sourceLinks}<div className="strategicLinks">{link("planning","Planejamento")}{link("goals","Metas")}</div><StrategicMemory key={record.id} id={record.id} clientId={record.client_id} canEdit={canEdit} memory={evidence.memory}/></>)}
    {synthesis?.status==="insufficient_evidence"?<p className="libHint">Não há cruzamentos complementares validados pela IA nesta versão. As evidências registradas e a análise numérica continuam disponíveis.</p>:null}
    <footer>Relatório estratégico · Análise, evidências registradas e visão humana. {synthesis?"Hipóteses da IA e sinais baseados em regras são identificados separadamente.":"Cruzamentos complementares por regras de evidência."} Não comprovam causalidade. Links abrem as fontes atuais; o histórico congelado permanece nesta versão. Nenhuma recomendação é executada automaticamente.</footer>
  </article>;
}
export default function StrategicReport({clientId,canEdit,canGenerate=false,restricted=false,allowedRoutes=[]}:{clientId:string;canEdit:boolean;canGenerate?:boolean}&ReportAccess){
  const [kind,setKind]=useState<ReportKind>("monthly");
  const [reference,setReference]=useState(()=>prior("monthly"));
  const [loaded,setLoaded]=useState<{record:IntelligenceAnalysisRecord;state:StrategicState}|null>(null);
  const [confirmation,setConfirmation]=useState<string|null>(null);
  const [busy,setBusy]=useState("");
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const request=useRef<AbortController|null>(null);
  useEffect(()=>()=>request.current?.abort(),[]);
  const period=reportPeriod(kind,reference);
  const closed=period.end<today();
  const preparationKey=JSON.stringify([clientId,period.start,period.end]);
  const confirming=confirmation===preparationKey&&canGenerate&&closed;
  const shown=loaded&&(!restricted||isScopedRecord(loaded.record))&&loaded.record.client_id===clientId&&loaded.record.period_start===period.start&&loaded.record.period_end===period.end?loaded:null;
  async function load(generate:boolean){
    if(request.current||!closed||(generate&&(!canGenerate||!confirming))||getActiveClientId()!==clientId)return;
    setConfirmation(null);
    if(restricted)setLoaded(null);
    const ctrl=new AbortController();request.current=ctrl;
    setBusy(generate?"generate":"read");setError("");setNotice("");
    try{
      const response=generate?await prepareStrategicPeriod(period,ctrl.signal):await loadStrategicPeriod(period,ctrl.signal);
      if(ctrl.signal.aborted||getActiveClientId()!==clientId)return;
      if(!validReport(response.analysis,clientId,period)){setNotice(generate?"Não há análise concluída e validada. Confira a configuração de IA e a cobertura dos dados.":"Não há análise concluída para este período. Solicite a preparação a um usuário autorizado.");return;}
      const record=response.analysis;
      if(restricted&&!isScopedRecord(record)){
        setLoaded(null);setError("A versão do relatório não corresponde ao escopo autorizado.");return;
      }
      let state=await readStrategicReport(record.id);
      if(ctrl.signal.aborted||getActiveClientId()!==clientId)return;
      // Opening a report is read-only. Capture is explicit under the same
      // preparation command that generated/reused the canonical analysis.
      if(generate&&canEdit&&!state.captured)state=await captureStrategicReport(record.id);
      if(!ctrl.signal.aborted&&getActiveClientId()===clientId)setLoaded({record,state});
    }catch(e){if(!ctrl.signal.aborted&&getActiveClientId()===clientId)setError(e instanceof Error?e.message:"Não foi possível preparar o relatório.");}
    finally{if(request.current===ctrl){request.current=null;setBusy("");}}
  }
  async function exportPdf(){
    if(!shown?.state.captured||request.current||busy||getActiveClientId()!==clientId)return;
    const ctrl=new AbortController();request.current=ctrl;setBusy("export");setError("");
    try{
      const blob=await downloadStrategicPdf(shown.record.id,ctrl.signal);
      if(ctrl.signal.aborted||getActiveClientId()!==clientId)return;
      if(blob.type!=="application/pdf"||blob.size<5)throw new Error("INVALID_PDF");
      const url=URL.createObjectURL(blob),link=document.createElement("a");
      const context=shown.record.data_quality as {report_context?:{client_name?:string}};
      const company=(context.report_context?.client_name||clientId).normalize("NFKD").replace(/[\u0300-\u036f]/g,"").replace(/[^a-zA-Z0-9_-]+/g,"_").slice(0,70)||"Empresa";
      link.href=url;link.download="Relatorio_Estrategico_"+company+"_"+period.start+"_"+period.end+".pdf";
      document.body.append(link);link.click();link.remove();window.setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch{if(!ctrl.signal.aborted&&getActiveClientId()===clientId)setError("Não foi possível exportar o PDF. O relatório foi preservado.");}
    finally{if(request.current===ctrl){request.current=null;setBusy("");}}
  }
  async function capture(){
    if(!canEdit||!shown||busy||getActiveClientId()!==clientId)return;
    setBusy("capture");setError("");
    try{const state=await captureStrategicReport(shown.record.id);if(getActiveClientId()===clientId)setLoaded({...shown,state});}
    catch(e){setError(e instanceof Error?e.message:"Não foi possível registrar as evidências.");}
    finally{setBusy("");}
  }
  return <div className="strategicWorkspace"><p className="strategicIntro">Uma leitura clara dos resultados, do contexto e das próximas decisões. Aprofunde nas fontes e acrescente a visão de quem conhece o negócio.</p>
    <div className="strategicControls"><label>Período<select disabled={!!busy} value={kind} onChange={e=>{const next=e.target.value as ReportKind;setKind(next);setReference(prior(next));setConfirmation(null);setNotice("");setError("");}}><option value="weekly">Semanal</option><option value="monthly">Mensal</option></select></label>
      <label>{kind==="monthly"?"Mês":"Semana"}<input disabled={!!busy} type={kind==="monthly"?"month":"date"} value={kind==="monthly"?reference.slice(0,7):reference} max={kind==="monthly"?prior("monthly").slice(0,7):prior("weekly")} onChange={e=>{if(e.target.value){setReference(e.target.value+(kind==="monthly"?"-01":""));setConfirmation(null);setNotice("");setError("");}}}/></label>
      <button className="ds-button" type="button" disabled={!!busy||!closed} onClick={()=>void load(false)}>Consultar</button>
      {canGenerate?<button className="ds-button is-primary" type="button" disabled={!!busy||!closed||confirming} onClick={()=>{setConfirmation(preparationKey);setError("");setNotice("");}}>{busy==="generate"?"Preparando…":"Preparar relatório"}</button>:null}
    </div><small>{reportDate(period.start)} a {reportDate(period.end)} · {closed?"Período encerrado":"Escolha um período encerrado."}</small>
    <p className="strategicCostNotice"><strong>Consumo de IA:</strong> consultar relatórios salvos, comentar, registrar decisões e exportar PDF não consomem novos créditos de IA. Preparar um relatório pode consumir créditos do provedor configurado pela empresa; o valor varia conforme o modelo e os dados analisados. Prefira uma geração por período e reutilize o relatório salvo.</p>
    {confirming?<section className="strategicCostConfirm" aria-label="Confirmar preparação do relatório"><h3>Preparar relatório de {reportDate(period.start)} a {reportDate(period.end)}?</h3><p>O Mugoverso tenta reaproveitar uma análise compatível já salva. Se precisar gerar uma nova, haverá consumo de IA, inclusive se a resposta não for concluída. Deseja continuar?</p><div className="strategicControls"><button type="button" className="ds-button" onClick={()=>setConfirmation(null)}>Cancelar</button><button type="button" className="ds-button is-primary" disabled={!!busy} onClick={()=>void load(true)}>Confirmar preparação</button></div></section>:null}
    {error?<p role="alert" className="studioError">{error}</p>:null}{notice?<p role="status">{notice}</p>:null}{busy==="read"?<p role="status">Consultando análise salva…</p>:null}
    {shown&&!shown.state.captured?<p>A análise está salva. {canEdit?<button type="button" className="ds-button" disabled={!!busy} onClick={()=>void capture()}>Registrar evidências complementares</button>:"Aguardando preparação das evidências por um usuário autorizado."}</p>:null}
    {shown?.state.captured&&shown.state.evidence?<div className="strategicExport"><button type="button" className="ds-button" disabled={!!busy} onClick={()=>void exportPdf()}>{busy==="export"?"Exportando…":"Exportar PDF"}</button></div>:null}
    {shown?.state.captured&&shown.state.evidence?<StrategicDocument key={shown.record.id} record={shown.record} state={shown.state} canEdit={canEdit} restricted={restricted} allowedRoutes={allowedRoutes} onSave={state=>setLoaded(current=>current?.record.id===shown.record.id?{...current,state}:current)}/>:null}
  </div>;
}
