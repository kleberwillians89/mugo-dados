import {useEffect,useRef,useState} from "react";
import {readOperationConfig,saveOperationConfig,type OperationConfig,type OperationSnapshot,type OperationWorker,type OperationCompany} from "../../app/organizationOperations";
import {demandDepartments,type DemandDepartment} from "../../app/organizationDemand";

function monthNow(){const p=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",timeZone:"America/Sao_Paulo"}).formatToParts(new Date());return p.find(x=>x.type==="year")!.value+"-"+p.find(x=>x.type==="month")!.value+"-01";}
function Quantity({label,value,max,scale=1,step=1,onChange}:{label:string;value:number|null;max:number;scale?:number;step?:number;onChange:(v:number|null)=>void}){
 return <label className="ds-field">{label}<input type="number" min={0} max={max/scale} step={step} value={value===null?"":value/scale} onChange={e=>{if(!e.target.value){onChange(null);return;}const n=Math.round(Number(e.target.value)*scale);if(Number.isSafeInteger(n)&&n>=0&&n<=max)onChange(n);}}/></label>;
}
export default function OrganizationOperationsCadastro({org,userId,revision}:{org:string;userId:string;revision:number}){
 const [month,setMonth]=useState(monthNow);
 return <section className="dashboardSection" aria-label="Cadastro operacional"><header><div><h2>Cadastro operacional</h2><small>Equipe, disponibilidade e escopo · sem valores financeiros</small></div></header>
 <label className="ds-field">Competência operacional<input type="month" min="2000-01" max="2100-12" value={month.slice(0,7)} onChange={e=>{if(e.target.value)setMonth(e.target.value+"-01");}}/></label>
 <Configuration key={org+":"+userId+":"+month+":"+revision} org={org} userId={userId} month={month}/>
 </section>;
}
function Configuration({org,userId,month}:{org:string;userId:string;month:string}){
 const [data,setData]=useState<OperationConfig|null>(null),[draft,setDraft]=useState<OperationSnapshot|null>(null);
 const [worker,setWorker]=useState(""),[company,setCompany]=useState(""),[revision,setRevision]=useState(0);
 const [newDepartment,setNewDepartment]=useState<DemandDepartment|"">("");
 const [error,setError]=useState(false),[busy,setBusy]=useState(false);
 const alive=useRef(false),saving=useRef(false);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 useEffect(()=>{let active=true;const abort=new AbortController();readOperationConfig(userId,org,month,abort.signal).then(r=>{if(active){setData(r);setError(false);}}).catch(()=>{if(active)setError(true);});return()=>{active=false;abort.abort();};},[org,userId,month,revision]);
 if(error)return <article className="dashboardSurface"><p role="alert">Cadastro não confirmado. Atualize antes de tentar novamente.</p><button className="ds-button" onClick={()=>{setData(null);setDraft(null);setError(false);setRevision(v=>v+1);}}>Atualizar cadastro operacional</button></article>;
 if(!data)return <p role="status">Carregando cadastro operacional…</p>;
 const w=draft?.workers.find(x=>x.user_id===worker),c=draft?.companies.find(x=>x.client_id===company);
 const setW=(v:OperationWorker|null)=>setDraft(old=>old?{...old,reviewed:false,workers:[...old.workers.filter(x=>x.user_id!==worker),...(v?[v]:[])]}:old);
 const setC=(v:OperationCompany|null)=>setDraft(old=>old?{...old,reviewed:false,companies:[...old.companies.filter(x=>x.client_id!==company),...(v?[v]:[])]}:old);
 const invalid=!!draft&&(draft.workers.some(x=>x.allocations.reduce((n,a)=>n+a.basis_points,0)>10000||!data.workers.some(p=>p.user_id===x.user_id)||x.allocations.some(a=>!data.companies.some(p=>p.client_id===a.client_id)))||draft.companies.some(x=>!data.companies.some(p=>p.client_id===x.client_id)||draft.model==="network"&&x.kind!=="internal"));
 async function persist(){
  if(!data||!draft||invalid||saving.current)return;
  saving.current=true;setBusy(true);
  try{await saveOperationConfig(userId,org,month,data,draft);if(alive.current){setDraft(null);setData(null);setRevision(v=>v+1);}}catch{if(alive.current)setError(true);}finally{saving.current=false;if(alive.current)setBusy(false);}
 }
 return <article className="dashboardSurface">
 <p>{data.snapshot.workers.length} profissionais configurados · {data.snapshot.companies.length} empresas com escopo configurado · revisão {data.version}</p>
 {data.scope_changed?<p role="status">A composição mudou. Revise as alocações e os vínculos antes de salvar.</p>:null}
 <button type="button" className="ds-button" disabled={busy} onClick={()=>{setDraft(draft?null:structuredClone(data.snapshot));setWorker("");setCompany("");setNewDepartment("");}}>{draft?"Fechar cadastro operacional":"Editar cadastro operacional"}</button>
 {draft?<fieldset disabled={busy}>
 <label className="ds-field">Modelo<select value={draft.model??""} onChange={e=>setDraft({...draft,reviewed:false,model:(e.target.value||null) as OperationSnapshot["model"]})}><option value="">Não definido</option><option value="agency">Agência</option><option value="network">Rede de empresas</option></select></label>
 <h3>Equipe</h3>
 <label className="ds-field">Profissional<select value={worker} onChange={e=>{setWorker(e.target.value);setNewDepartment("");}}><option value="">Selecionar</option>{data.workers.map(x=><option key={x.user_id} value={x.user_id}>{x.name}</option>)}{draft.workers.filter(x=>!data.workers.some(p=>p.user_id===x.user_id)).map(x=><option key={x.user_id} value={x.user_id}>Vínculo anterior · {x.user_id}</option>)}</select></label>
 {worker&&!w?<><label className="ds-field">Departamento inicial<select value={newDepartment} onChange={e=>setNewDepartment(e.target.value as DemandDepartment|"")}><option value="">Selecionar</option>{demandDepartments.map(d=><option key={d}>{d}</option>)}</select></label><button type="button" className="ds-button" disabled={!newDepartment} onClick={()=>{if(newDepartment)setW({user_id:worker,department:newDepartment,weekly_minutes:null,allocations:[]});}}>Incluir na equipe</button></>:null}
 {w?<><label className="ds-field">Departamento gerencial<select value={w.department} onChange={e=>setW({...w,department:e.target.value as DemandDepartment})}>{demandDepartments.map(d=><option key={d}>{d}</option>)}</select></label>
 <Quantity label="Disponibilidade produtiva semanal (horas)" value={w.weekly_minutes} scale={60} max={10080} step={0.25} onChange={n=>setW({...w,weekly_minutes:n})}/>
 <small>Horas disponíveis para a operação; não representa controle de jornada.</small>
 {data.companies.map(x=><Quantity key={x.client_id} label={"Dedicação (%) · "+x.name} value={w.allocations.find(a=>a.client_id===x.client_id)?.basis_points??null} scale={100} max={10000} step={0.01} onChange={n=>setW({...w,allocations:[...w.allocations.filter(a=>a.client_id!==x.client_id),...(n?[{client_id:x.client_id,basis_points:n}]:[])]})}/>)}
 {w.allocations.filter(a=>!data.companies.some(p=>p.client_id===a.client_id)).map(a=><button key={a.client_id} type="button" className="ds-button" onClick={()=>setW({...w,allocations:w.allocations.filter(x=>x.client_id!==a.client_id)})}>Remover alocação de vínculo anterior</button>)}
 <p>Total de dedicação: {w.allocations.reduce((n,a)=>n+a.basis_points,0)/100}%</p><button type="button" className="ds-button" onClick={()=>setW(null)}>Retirar da equipe desta competência</button></>:null}
 <h3>Escopo por empresa</h3>
 <label className="ds-field">Empresa<select value={company} onChange={e=>setCompany(e.target.value)}><option value="">Selecionar</option>{data.companies.map(x=><option key={x.client_id} value={x.client_id}>{x.name}</option>)}{draft.companies.filter(x=>!data.companies.some(p=>p.client_id===x.client_id)).map(x=><option key={x.client_id} value={x.client_id}>Vínculo anterior · {x.client_id}</option>)}</select></label>
 {company&&!c?<button type="button" className="ds-button" onClick={()=>setC({client_id:company,kind:draft.model==="network"?"internal":"external",planned_work_count:null})}>Configurar empresa</button>:null}
 {c?<><label className="ds-field">Classificação<select value={c.kind} onChange={e=>setC({...c,kind:e.target.value as OperationCompany["kind"]})}><option value="external" disabled={draft.model==="network"}>Cliente externo</option><option value="internal">Unidade interna</option></select></label><Quantity label={c.kind==="internal"?"Trabalhos planejados no mês":"Trabalhos contratados no mês"} value={c.planned_work_count} max={1000000} onChange={n=>setC({...c,planned_work_count:n})}/><button type="button" className="ds-button" onClick={()=>setC(null)}>Retirar configuração da empresa</button></>:null}
 <p><label><input type="checkbox" checked={draft.reviewed} onChange={e=>setDraft({...draft,reviewed:e.target.checked})}/> Revisei a disponibilidade, dedicação e escopo desta competência</label></p>
 {invalid?<p role="alert">Confira os vínculos, a classificação e o total de dedicação (máximo 100%).</p>:null}
 <button type="button" className="ds-button is-primary" disabled={invalid||busy} onClick={()=>void persist()}>Salvar revisão operacional</button>
 </fieldset>:null}
 </article>;
}
