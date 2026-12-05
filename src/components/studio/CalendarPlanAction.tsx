import { useEffect,useState,useRef } from "react";
import { getPathForRoute } from "../../app/routes";
import { getActiveClientId } from "../../app/activeClient";
import { actCalendarPlan,getCalendarPlan,PLAN_STATUS,PLAN_ACTION,type PlanState } from "../../app/calendarPlan";
import { addDays,fromKey } from "../../app/studioCalendar";

export default function CalendarPlanAction({start,end,revision,disabled}:{start:string;end:string;revision:string;disabled:boolean}){
  const clientId=getActiveClientId();
  const key=clientId+":"+start+":"+end+":"+revision;
  const [loaded,setLoaded]=useState<{key:string;state:PlanState}|null>(null);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [busy,setBusy]=useState(false);
  const sending=useRef(false);
  const [retry,setRetry]=useState(0);
  useEffect(()=>{
    let alive=true;setError("");setNotice("");
    getCalendarPlan(start,end).then(state=>{if(alive&&getActiveClientId()===clientId)setLoaded({key,state});})
      .catch(e=>{if(alive)setError(e instanceof Error?e.message:"Não foi possível consultar a aprovação do calendário.");});
    const refresh=()=>setRetry(n=>n+1);
    window.addEventListener("focus",refresh);
    return()=>{alive=false;window.removeEventListener("focus",refresh);};
  },[key,retry]);
  const state=loaded?.key===key?loaded.state:null;
  const review=state?.review;
  const awaitingForward=review?.status==="internal_approved"&&!state?.changed;
  const canSubmit=Boolean(state?.count&&(!review||state.changed||review.status==="changes"));
  const weekly=end===addDays(start,7);
  const period=weekly?"Semana de "+fromKey(start).toLocaleDateString("pt-BR",{day:"2-digit",month:"2-digit"})+" a "+fromKey(addDays(end,-1)).toLocaleDateString("pt-BR",{day:"2-digit",month:"2-digit"}):fromKey(start).toLocaleDateString("pt-BR",{month:"long",year:"numeric"});
  async function send(){
    if(!state||disabled||sending.current||busy||!canSubmit||getActiveClientId()!==clientId)return;
    sending.current=true;setBusy(true);setError("");setNotice("");
    try{
      const result=await actCalendarPlan(start,end,review?.version||0,"submit");
      if(getActiveClientId()===clientId){setLoaded({key,state:result});setNotice("Versão do calendário enviada à Aprovação Interna. As peças não foram alteradas.");}
    }catch(e){setError(e instanceof Error?e.message:"Não foi possível encaminhar o calendário.");}
    finally{sending.current=false;setBusy(false);}
  }
  return <div className="calendarReviewActions">
    <small>{period} · {state?state.count+" pautas no planejamento":"Consultando aprovação…"}{review?" · v"+review.version+" · "+PLAN_STATUS[review.status]:""}{state?.changed?" · Alterações ainda não submetidas":""}</small>
    <button className="ds-button is-primary" type="button" disabled={disabled||busy||!canSubmit} onClick={()=>void send()}>{busy?"Enviando…":"Enviar para Aprovação Interna"}</button>
    {awaitingForward?<p>Calendário aprovado internamente. <a href={getPathForRoute("internal_approval")}>Encaminhar na Aprovação Interna</a>.</p>:null}
    {review?.history.length?<details><summary>Histórico do calendário</summary>{review.history.map(e=><p key={e.id}>v{e.version} · {(PLAN_ACTION[e.action]||e.action)}{e.comment?" — "+e.comment:""}</p>)}</details>:null}
    {error?<p role="alert">{error} <button className="ds-link" type="button" onClick={()=>setRetry(n=>n+1)}>Tentar novamente</button></p>:null}
    {notice?<p role="status">{notice}</p>:null}
  </div>;
}