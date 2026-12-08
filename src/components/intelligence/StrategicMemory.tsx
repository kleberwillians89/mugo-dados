import {useEffect,useState,useRef} from "react";
import {getActiveClientId} from "../../app/activeClient";
import {loadStrategicMemory,registerStrategicDecision,type Decision,type DecisionState,type PriorDecision} from "../../app/strategicReport";
import {reportDate} from "../../app/intelligenceReport";

const labels:Record<Decision,string>={adopted:"Adotada",completed:"Concluída (informada)",declined:"Não adotada",reconsider:"Reconsiderar"};
function value(n:number,format:string){return format==="currency"?n.toLocaleString("pt-BR",{style:"currency",currency:"BRL"}):n.toLocaleString("pt-BR")+(format==="percent"?"%":"");}

export default function StrategicMemory({id,clientId,canEdit,memory}:{id:string;clientId:string;canEdit:boolean;memory?:{status:string;items:PriorDecision[];truncated:boolean}}){
 const [open,setOpen]=useState(false);
 const [state,setState]=useState<DecisionState|null>(null);
 const [error,setError]=useState("");
 const [busy,setBusy]=useState(false);
 const [draft,setDraft]=useState<Record<string,Decision>>({});
 const active=useRef(true);
 const saving=useRef(false);
 useEffect(()=>{active.current=true;return()=>{active.current=false;};},[]);
 useEffect(()=>{
   if(!open)return;
   const controller=new AbortController();
   setError("");
   loadStrategicMemory(id,controller.signal).then(result=>{
     if(!controller.signal.aborted&&getActiveClientId()===clientId)setState(result);
   }).catch(()=>{if(!controller.signal.aborted)setError("Não foi possível consultar o acompanhamento.");});
   return()=>controller.abort();
 },[id,clientId,open]);
 async function save(key:string){
   const decision=draft[key];
   if(!canEdit||!decision||saving.current||getActiveClientId()!==clientId)return;
   saving.current=true;setBusy(true);setError("");
   try{
     const result=await registerStrategicDecision(id,key,decision);
     if(active.current&&getActiveClientId()===clientId){setState(result);setDraft({});}
   }catch{if(active.current)setError("Não foi possível registrar a decisão.");}
   finally{saving.current=false;if(active.current)setBusy(false);}
 }
 return <div className="strategicInsight">
   <h4>Memória estratégica</h4>
   {memory?.status==="available"?<>
     {memory.items.length?memory.items.map(item=><div className="strategicNoteText" key={item.analysis_id+item.action_key}>
       <b>{item.recommendation}</b><p>{labels[item.decision]} · {reportDate(item.recorded_at)}</p>
       <small>Relatório de {reportDate(item.period_start)} a {reportDate(item.period_end)}.</small>
       {item.comparison?<><p>{item.comparison.label}: {value(item.comparison.before,item.comparison.format)} → {value(item.comparison.after,item.comparison.format)}</p><small>{item.comparison.limitation}</small></>:<p>Sem comparação posterior validada nesta versão.</p>}
     </div>):<p>Nenhuma decisão anterior registrada até o encerramento do período.</p>}
     {memory.truncated?<small>Histórico limitado às decisões recentes recuperadas.</small>:null}
   </>:<p>{memory?.status==="not_requested"?"Histórico de outras versões não incluído nesta análise.":memory?"Histórico indisponível na preparação.":"Histórico não registrado nesta versão."}</p>}
   <details open={open} onToggle={e=>setOpen(e.currentTarget.open)}>
     <summary>Acompanhar recomendações desta versão</summary>
     {error?<p role="alert">{error}</p>:null}
     {!state&&!error?<p role="status">Consultando acompanhamento…</p>:null}
     {state?.status==="unavailable"?<p>Acompanhamento indisponível.</p>:null}
     {state?.status==="available"?<>
       <small>Decisões declaradas pela equipe; não executam ações nem comprovam resultados.</small>
       {state.candidates.length===0?<p>Não há recomendações com indicador confirmado para acompanhar.</p>:null}
       {state.candidates.map(item=>{
         const history=state.history.filter(event=>event.action_key===item.action_key);
         return <div className="strategicNoteText" key={item.action_key}>
           <b>{item.recommendation}</b><p>Indicador: {item.baseline.label} · {history[0]?labels[history[0].decision]:"Sem decisão"}</p>
           {canEdit?<><label>Registrar decisão<select disabled={busy} value={draft[item.action_key]||""} onChange={e=>setDraft(current=>({...current,[item.action_key]:e.target.value as Decision}))}><option value="">Selecione</option>{Object.entries(labels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label><button type="button" className="ds-button" disabled={busy||!draft[item.action_key]||draft[item.action_key]===history[0]?.decision} onClick={()=>void save(item.action_key)}>Registrar</button></>:null}
           {history.length?<details><summary>Histórico de decisões</summary>{history.map(event=><p key={event.id}>{labels[event.decision]} · {event.author_name} · {reportDate(event.recorded_at)}</p>)}</details>:null}
         </div>;
       })}
       {state.truncated?<small>Histórico recente limitado.</small>:null}
     </>:null}
   </details>
 </div>;
}
