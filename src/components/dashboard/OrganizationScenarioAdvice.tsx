import {useEffect,useRef,useState} from "react";
import {consultScenario,adviceLabels,type Advice} from "../../app/organizationScenarioAdvice";
import type {ScenarioAction} from "../../app/organizationScenario";

export default function OrganizationScenarioAdvice({access,month,months,a,b}:{access:{org:string;userId:string};month:string;months:number;a:ScenarioAction[];b:ScenarioAction[]|null}){
 const [confirmed,setConfirmed]=useState(false);
 const [answer,setAnswer]=useState<Advice|null>(null);
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState(false);
 const request=useRef<AbortController|null>(null);
 useEffect(()=>()=>{request.current?.abort();},[]);
 async function ask(){
   if(!confirmed||request.current||answer)return;
   const ctrl=new AbortController();request.current=ctrl;setBusy(true);setError(false);
   // A failure may have consumed credits. Every retry requires renewed consent.
   setConfirmed(false);
   try{const result=await consultScenario(access.userId,access.org,month,months,a,b,ctrl.signal);if(!ctrl.signal.aborted)setAnswer(result);}
   catch{if(!ctrl.signal.aborted)setError(true);}
   finally{if(request.current===ctrl){request.current=null;if(!ctrl.signal.aborted)setBusy(false);}}
 }
 return <section aria-label="Consulta opcional à Mugô IA">
 <h3>Mugô IA · análise gerencial</h3>
 <p>Consulta opcional das hipóteses fictícias e dos resultados recalculados. O provedor de IA recebe esses dados e a consulta pode consumir créditos. Nenhuma decisão será executada.</p>
 {!answer?<><label><input type="checkbox" checked={confirmed} disabled={busy} onChange={e=>setConfirmed(e.target.checked)}/> Autorizo esta consulta à IA</label>
 <button type="button" className="ds-button" disabled={!confirmed||busy} onClick={()=>void ask()}>{busy?"Consultando…":"Consultar Mugô IA"}</button></>:null}
 {error?<p role="alert">Não foi possível concluir a consulta. Uma tentativa pode ter consumido créditos. Autorize novamente somente se desejar repetir.</p>:null}
 {answer?<><p role="status">Análise gerada por IA · hipóteses fictícias, sujeitas a revisão humana.</p>
 {Object.entries(adviceLabels).map(([k,label])=><div key={k}><h4>{label}</h4><p style={{whiteSpace:"pre-wrap"}}>{answer[k as keyof Advice]}</p></div>)}
 <small>Alterar o cenário ou fechar a tela descarta a análise. Os valores calculados no simulador são a referência numérica.</small></>:null}
 </section>;
}
