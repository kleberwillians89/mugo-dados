import {useEffect,useState} from "react";
import Drawer from "../Drawer";
import {readFinance,type FinanceMonth} from "../../app/organizationFinance";
import {readOrganizationExecutive} from "../../app/organizations";
type Calculation=FinanceMonth["calculated"];
type Point={month:string;cost:number|null;team:number|null;other:number|null;media:number|null;revenue:number|null;result:number|null};
const money=(n:number|null)=>n==null?"—":(n/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL",maximumFractionDigits:0});
export function precedingMonths(month:string,count=6){
 const [y,m]=month.split("-").map(Number);
 return Array.from({length:count},(_,i)=>y*12+m-1-(count-1-i)).filter(n=>n>=2000*12).map(n=>Math.floor(n/12)+"-"+String(n%12+1).padStart(2,"0"));
}
function point(month:string,c:Calculation|undefined,agency:boolean,commercialOnly=false):Point{
 return {month,team:!commercialOnly&&c?.companies?.length&&c.companies.every(r=>r.team_cost_cents!=null)?c.companies.reduce((n,r)=>n+r.team_cost_cents!,0):null,cost:commercialOnly?null:c?.portfolio_direct_cost_cents??null,other:c?.companies?.length&&c.companies.every(r=>r.other_direct_cost_cents!=null)?c.companies.reduce((n,r)=>n+r.other_direct_cost_cents!,0):null,media:c?.portfolio_media_spend_cents??null,revenue:agency?c?.external_revenue_cents??null:null,result:agency&&!commercialOnly?c?.external_contribution_cents??null:null};
}
export default function OrganizationHistory({org,userId,month,demo,agency,current,onClose,commercialOnly=false,inline=false}:{org:string;userId:string;month:string;demo:boolean;agency:boolean;commercialOnly?:boolean;inline?:boolean;current:Calculation;onClose:()=>void}){
 const [points,setPoints]=useState<Point[]|null>(null);
 const [unavailable,setUnavailable]=useState(0);
 const [expanded,setExpanded]=useState(false);
 const [metric,setMetric]=useState<"cost"|"team"|"other"|"media"|"revenue"|"result">(commercialOnly?"media":"cost");
 useEffect(()=>{
   const abort=new AbortController();let alive=true;
   async function run(){
     const list:Point[]=[];let failures=0;
     for(const m of precedingMonths(month)){
       if(abort.signal.aborted)return;
       if(m===month){list.push(point(m,current,agency,commercialOnly));continue;}
       try{
         if(demo){const data=await readOrganizationExecutive(userId,org,m,abort.signal);if(!data.demo_finance)throw new Error("demo scope");list.push(point(m,data.demo_finance,agency));}
         else{const data=await readFinance(userId,org,m+"-01",abort.signal);
           // Only recorded revisions with the same management model are comparable.
           list.push(point(m,data.version>0&&data.calculated.management_model===current.management_model&&(commercialOnly||data.access_level!=="aggregate")?data.calculated:undefined,agency,commercialOnly));
         }
       }catch{if(abort.signal.aborted)return;failures++;list.push(point(m,undefined,agency));}
     }
     if(alive){setPoints(list);setUnavailable(failures);}
   }
   void run();return()=>{alive=false;abort.abort();};
 },[org,userId,month,demo,agency,current,commercialOnly]);
 const values=points?.map(p=>p[metric])??[];
 const known=values.filter((n):n is number=>n!=null);
 const min=Math.min(0,...known),max=Math.max(1,...known),range=max-min;
 const x=(i:number)=>48+i*400/Math.max(1,values.length-1);
 const y=(n:number)=>18+(max-n)/range*150;
 const labels={team:"Custo da equipe",other:"Outros custos diretos",cost:"Custos diretos da carteira",media:"Investimento em mídia",revenue:"Receita própria",result:"Resultado direto"};
 const metrics:typeof metric[]=commercialOnly?(agency?["revenue","other","media"]:["other","media"]):agency?["revenue","cost","result"]:["cost","team","media"];
 function mini(k:typeof metric){
   const vals=points?.map(p=>p[k])??[];
   const valid=vals.filter((v):v is number=>v!=null);
   const lo=Math.min(0,...valid),hi=Math.max(1,...valid),px=(i:number)=>12+i*196/Math.max(1,vals.length-1),py=(v:number)=>10+(hi-v)/(hi-lo)*65;
   return <button key={k} type="button" className="dashboardSurface orgHistoryMini" aria-label={"Aprofundar "+labels[k]} onClick={()=>{setMetric(k);setExpanded(true);}}>
    <strong>{labels[k]}</strong><span>{money(vals.at(-1)??null)}</span>
    {points&&valid.length?<svg viewBox="0 0 220 96" role="img" aria-label={"Evolução de "+labels[k]}>
     {[10,42,75].map(y=><line key={y} x1="12" x2="208" y1={y} y2={y} stroke="#dfe6e7"/>)}
     {vals.map((v,i)=>v!=null&&i>0&&vals[i-1]!=null?<line key={i} x1={px(i-1)} x2={px(i)} y1={py(vals[i-1]!)} y2={py(v)} stroke="#0c4160" strokeWidth="2"/>:null)}
     {points.map((p,i)=><g key={p.month}>{vals[i]!=null?<circle cx={px(i)} cy={py(vals[i]!)} r="3" fill="#b79830"><title>{p.month+": "+money(vals[i])}</title></circle>:null}<text x={px(i)} y="91" fontSize="8" textAnchor="middle" fill="#647681">{p.month.slice(5)}</text></g>)}
    </svg>:<small>{points?"Sem valores registrados":"Consultando competências…"}</small>}
    <small>Até seis competências · Aprofundar ↗</small>
   </button>;
 }
 return <>{inline?<section className="dashboardSection" aria-label="Evolução financeira resumida"><header><div><h2>Evolução financeira</h2></div><button type="button" className="ds-button" onClick={()=>setExpanded(true)}>Evolução financeira ↗</button></header><div className="orgHistoryMiniGrid">{metrics.map(mini)}</div><small>{demo?"Série demonstrativa, não representa histórico real.":"Somente competências registradas e comparáveis. Lacunas não são estimadas."}{unavailable>0?" "+unavailable+" competência(s) indisponíveis.":""}</small></section>:null}
 <Drawer open={!inline||expanded} title="Evolução financeira" description={demo?"Série inteiramente fictícia · seis competências":"Até seis competências registradas · escopo de cada mês"} width="lg" onClose={inline?()=>setExpanded(false):onClose}>
 <div className="orgCostDetail">
 <label className="ds-field">Indicador<select value={metric} onChange={e=>setMetric(e.target.value as typeof metric)}>{!commercialOnly?<option value="cost">{labels.cost}</option>:null}{!commercialOnly?<option value="team">{labels.team}</option>:null}<option value="other">{labels.other}</option><option value="media">{labels.media}</option>{agency?<><option value="revenue">{labels.revenue}</option>{!commercialOnly?<option value="result">{labels.result}</option>:null}</>:null}</select></label>
 {!points?<p role="status">Consultando competências…</p>:!known.length?<p>Não há valores registrados para este indicador.</p>:<>
 <svg className="orgHistoryChart" viewBox="0 0 480 210" role="img" aria-label={"Evolução de "+labels[metric]}>
 {[0,1,2,3].map(i=><g key={i}><line x1="48" x2="448" y1={18+i*50} y2={18+i*50} stroke="#dfe6e7"/><text x="42" y={22+i*50} textAnchor="end" fontSize="8" fill="#647681">{Math.round((max-range*i/3)/100).toLocaleString("pt-BR",{notation:"compact"})}</text></g>)}
 {values.map((v,i)=>v!=null&&i>0&&values[i-1]!=null?<line key={i} x1={x(i-1)} y1={y(values[i-1]!)} x2={x(i)} y2={y(v)} stroke="#0c4160" strokeWidth="3" strokeLinecap="round"/>:null)}
 {points.map((p,i)=><g key={p.month}>{p[metric]!=null?<circle cx={x(i)} cy={y(p[metric]!)} r="4" fill="#b79830"><title>{p.month+": "+money(p[metric])}</title></circle>:null}<text x={x(i)} y="190" fontSize="9" textAnchor="middle" fill="#647681">{p.month.slice(5)+"/"+p.month.slice(2,4)}</text></g>)}
 </svg>
 <div className="orgHistoryValues">{points.map(p=><div key={p.month}><span>{p.month.slice(5)+"/"+p.month.slice(0,4)}</span><strong>{money(p[metric])}</strong></div>)}</div>
 </>}
 {unavailable>0?<p role="status">{unavailable} competência(s) não puderam ser consultadas. Valores ausentes não foram estimados.</p>:null}
 <p>{demo?"Série demonstrativa, não representa histórico real.":"Lacunas indicam ausência de registro, cobertura insuficiente ou competência não comparável. Mudanças de carteira podem afetar os totais; não é uma comparação de carteira constante."}</p>
 </div></Drawer></>;
}
