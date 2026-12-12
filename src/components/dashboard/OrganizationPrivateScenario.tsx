import {useEffect,useRef,useState} from "react";
import Drawer from "../Drawer";
import {demandDepartments} from "../../app/organizationDemand";
import {openPrivateScenario,askPrivateScenario,project,validPremise,premiseKey,labels,type Session,type Message,type Scenario,type Premise,type Dept,type Action} from "../../app/privateScenario";
import {beginPrivateSession} from "../../app/errorMonitoring";

const money=(n:number|null)=>n===null?"—":(n/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const hours=(n:number|null)=>n===null?"—":(n/60).toLocaleString("pt-BR",{maximumFractionDigits:1})+" h";
const percent=(n:number|null)=>n===null?"—":n.toLocaleString("pt-BR",{maximumFractionDigits:1})+"%";
const blank=(kind:Action["kind"],over:Partial<Action>):Action=>({kind,client_id:null,target_id:null,worker_id:null,department:null,bps:null,minutes:null,cents:null,one_time_cents:null,label:"",...over});
export default function OrganizationPrivateScenario({org,userId,month,selectedCompany,onClose}:{org:string;userId:string;month:string;selectedCompany?:string;onClose:()=>void}){
 const [session,setSession]=useState<Session|null>(null),[error,setError]=useState("");
 const [full,setFull]=useState(false);
 useEffect(()=>{
  const release=beginPrivateSession();
  const abort=new AbortController();
  openPrivateScenario(userId,org,month,abort.signal).then(r=>{if(!abort.signal.aborted)setSession(r);}).catch(()=>{if(!abort.signal.aborted)setError("Não foi possível abrir a sessão privada.");});
  return()=>{abort.abort();release();};
 },[org,userId,month]);
 return <Drawer open title="Simulador de Cenários" description="Gestão estratégica · sessão temporária" width="lg" onClose={onClose}>
 <div className={"privateScenario"+(full?" privateScenarioFull":"")}>
 <div className="privateScenarioTop"><button className="ds-button" type="button" onClick={()=>setFull(v=>!v)}>{full?"Sair da tela cheia":"Tela cheia"}</button><button className="ds-button" type="button" onClick={onClose}>Encerrar sessão</button></div>
 {error?<p role="alert">{error}</p>:!session?<p role="status">Preparando referência operacional…</p>:<Workspace session={session} userId={userId} selectedCompany={selectedCompany}/>}
 </div></Drawer>;
}
function Workspace({session,userId,selectedCompany}:{session:Session;userId:string;selectedCompany?:string}){
 const r=session.reference;
 const [messages,setMessages]=useState<Message[]>([]),[draft,setDraft]=useState(""),[consent,setConsent]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState("");
 const [scenarios,setScenarios]=useState<Scenario[]>([]),[pinned,setPinned]=useState<string[]>([]);
 const [premises,setPremises]=useState<Premise[]>([]),[pending,setPending]=useState<Premise[]>([]);
 const [client,setClient]=useState(r.companies.some(c=>c.id===selectedCompany)?selectedCompany!:r.companies[0]?.id??"");
 const [dep,setDep]=useState<Dept>("Social Media"),[showPremises,setShowPremises]=useState(false);
 const abort=useRef<AbortController|null>(null),alive=useRef(true),counter=useRef(0),scroll=useRef<HTMLDivElement>(null);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;abort.current?.abort();};},[]);
 useEffect(()=>{if(scroll.current)scroll.current.scrollTop=scroll.current.scrollHeight;},[messages,busy]);
 const baseline=project(r,premises,[]);
 const updates=(items:Premise[])=>setPremises(old=>[...old.filter(p=>!items.some(n=>premiseKey(n)===premiseKey(p))),...items]);
 const displayName=(id:string)=>r.companies.find(c=>c.id===id)?.name??r.workers.find(w=>w.id===id)?.name??"Hipótese local";
 function setValue(kind:Premise["kind"],subject_id:string,department:Dept|null,raw:string,scale:number){
  const p={kind,subject_id,department,value:Math.round(Number(raw)*scale)};
  if(!raw.trim()){setPremises(old=>old.filter(x=>premiseKey(x)!==premiseKey(p)));return;}
  if(validPremise(p,r))updates([p]);
 }
 function field(kind:Premise["kind"],id:string,department:Dept|null,label:string,scale=100,placeholder="Não informado"){
  const p=premises.find(p=>premiseKey(p)===premiseKey({kind,subject_id:id,department}));
  return <label className="ds-field" key={premiseKey({kind,subject_id:id,department})}>{label}<input type="number" autoComplete="off" min={0} step={scale===100?"0.01":"0.25"} placeholder={placeholder} value={p?p.value/scale:""} onChange={e=>setValue(kind,id,department,e.target.value,scale)}/></label>;
 }
 function seedDemo(){
  if(!r.fictional)return;
  const w=r.workers.find(w=>w.department===dep&&w.allocations.some(a=>a.client_id!==client));
  const src=w?.allocations.find(a=>a.client_id!==client);
  const items:Scenario[]=[
   {id:"demo-A",title:"Contratar profissional",actions:[blank("hire",{client_id:client,department:dep,minutes:9600,cents:500000,one_time_cents:null,label:"Novo profissional"})]},
   {id:"demo-B",title:"Contratar freelancer",actions:[blank("freelance",{client_id:client,department:dep,minutes:2400,cents:250000,one_time_cents:0,label:"Freelancer no mês"})]},
  ];
  if(w&&src)items.push({id:"demo-C",title:"Compartilhar "+w.name,actions:[blank("move",{worker_id:w.id,client_id:src.client_id,target_id:client,bps:2500})]});
  setScenarios(items);setPinned([]);
 }
 async function send(){
  const text=draft.trim();
  if(!text||!session.ai.available||!consent||abort.current||scenarios.length>12)return;
  const next:Message[]=[...messages,{role:"user",text}];
  if(next.length>24||next.reduce((n,m)=>n+m.text.length,0)>40000){setError("Limite desta conversa atingido. Encerre a sessão para iniciar outra.");return;}
  const controller=new AbortController();abort.current=controller;setBusy(true);setError("");setDraft("");setMessages(next);
  try{
   const result=await askPrivateScenario(userId,session.organization_id,session.month,next,scenarios,controller.signal);
   if(!alive.current||controller.signal.aborted)return;
   const candidates=result.scenarios.filter(s=>!pinned.includes(s.id));
   const existing=new Set(scenarios.map(s=>s.id));
   if(scenarios.length+candidates.filter(s=>!existing.has(s.id)).length>12)throw new Error("limit");
   // Invalid operational actions cannot produce a displayed numerical result.
   // Missing premises are allowed; unknown values remain null.
   for(const s of candidates)project(r,premises,s.actions);
   setScenarios(old=>[...old.map(s=>candidates.find(c=>c.id===s.id)??s),...candidates.filter(s=>!old.some(o=>o.id===s.id))]);
   setPending(old=>[...old,...result.premises.filter(p=>validPremise(p,r))].slice(-50));
   setMessages([...next,{role:"assistant",text:result.reply+(result.scenarios.some(s=>pinned.includes(s.id))?"\nCenários fixados foram preservados.":"")}]);
  }catch{if(alive.current&&!controller.signal.aborted){setError("Resposta indisponível ou hipótese incompatível. A conversa e os cenários anteriores foram preservados. Revise e tente novamente.");setDraft(text);setMessages(messages);}}
  finally{if(abort.current===controller)abort.current=null;if(alive.current)setBusy(false);}
 }
 const results=scenarios.map(s=>{try{return {s,p:project(r,premises,s.actions)};}catch{return {s,p:null};}});
 const all=[{s:{id:"current",title:"Situação atual",actions:[]},p:baseline},...results];
 const selectedBaseline=baseline.rows.find(c=>c.id===client)?.departments.find(d=>d.department===dep);
 return <>
 <p className="privateScenarioNotice"><strong>Ambiente de simulação temporária.</strong> O Mugoverso não guarda esta conversa nem as premissas financeiras da sessão. O texto que enviar à IA e as hipóteses anteriores da conversa passam pelo servidor e pelo provedor configurado, sujeito às políticas deste. Valores digitados no painel de premissas não são enviados à IA automaticamente. Nenhuma decisão é executada.</p>
 <div className="privateScenarioLayout">
 <main className="privateScenarioBoard">
 <div className="privateScenarioFilters"><label className="ds-field">Empresa<select value={client} onChange={e=>setClient(e.target.value)}>{r.companies.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label><label className="ds-field">Departamento<select value={dep} onChange={e=>setDep(e.target.value as Dept)}>{demandDepartments.map(d=><option key={d}>{d}</option>)}</select></label></div>
 <article className="dashboardSurface"><h3>Situação atual {r.fictional?"· exemplo fictício":""}</h3>
 {!r.reviewed?<p role="status">Cadastro operacional ainda não revisado. Sem presumir capacidade ou demanda. Informe premissas e revise o Cadastro para simulações completas.</p>:null}
 <div className="dashboardMetrics orgExecutiveMetrics">{[["Demanda assumida",hours(selectedBaseline?.demand??null)],["Capacidade nominal",hours(selectedBaseline?.capacity??null)],["Ocupação sob premissas",percent(selectedBaseline?.occupation??null)]].map(([label,value])=><article key={label} className="dashboardMetric"><span>{label}</span><strong>{value}</strong></article>)}</div>
 <small>Demanda em horas é premissa gerencial, não medição de jornada. Valores desconhecidos aparecem como —.</small>
 </article>
 <div className="privateScenarioTop"><button className="ds-button" onClick={()=>setShowPremises(v=>!v)} aria-expanded={showPremises}>{showPremises?"Ocultar premissas":"Premissas privadas (opcional)"}</button>{r.fictional&&scenarios.length===0?<button className="ds-button" onClick={seedDemo}>Carregar exemplos fictícios</button>:null}</div>
 {showPremises?<article className="dashboardSurface"><h3>Premissas locais · não enviadas automaticamente</h3><div className="privateScenarioFields">
 {client&&field("fee",client,null,"Fee mensal (R$)")}{client&&field("other",client,null,"Outros custos diretos mensais (R$)")}{client&&field("demand",client,dep,"Demanda de trabalho no mês (h)",60,selectedBaseline?.demand==null?"Não informado":String(selectedBaseline.demand/60))}
 {r.workers.filter(w=>w.allocations.some(a=>a.client_id===client)).map(w=><div key={w.id}><strong>{w.name} · {w.department}</strong>{field("worker_cost",w.id,null,"Custo total mensal (R$)")}{field("availability",w.id,null,"Disponibilidade produtiva no mês (h)",60,w.minutes===null?"Não informado":String(w.minutes/60))}</div>)}
 </div><button className="ds-button" disabled={busy} onClick={()=>{setPremises([]);setPending([]);}}>Limpar premissas locais</button></article>:null}
 {pending.length>0?<article className="dashboardSurface"><h3>Premissas extraídas da conversa</h3><p>Confira os valores antes de aplicá-los a todas as alternativas.</p>{pending.map((p,i)=><p key={i}>{displayName(p.subject_id)} · {p.kind==="fee"?"Fee":p.kind==="other"?"Outros custos":p.kind==="worker_cost"?"Custo do profissional":p.kind==="demand"?"Demanda "+p.department:"Disponibilidade"}: {p.kind==="demand"||p.kind==="availability"?hours(p.value):money(p.value)}</p>)}<button className="ds-button is-primary" onClick={()=>{updates(pending);setPending([]);}}>Confirmar premissas</button> <button className="ds-button" onClick={()=>setPending([])}>Descartar</button></article>:null}
 <h3>Alternativas em discussão</h3>
 {!scenarios.length?<p>Converse com a IA para construir alternativas. Nenhuma alteração real será realizada.</p>:null}
 <div className="privateScenarioCards">{results.map(({s,p})=><article className="dashboardSurface" key={s.id}><div className="privateScenarioTop"><h3>{s.title}</h3><button className="ds-button" aria-pressed={pinned.includes(s.id)} disabled={busy} onClick={()=>setPinned(old=>old.includes(s.id)?old.filter(x=>x!==s.id):[...old,s.id])}>{pinned.includes(s.id)?"Desfixar":"Fixar"}</button></div>
 {s.actions.map((a,i)=><p key={i}>{labels[a.kind]} · {[a.worker_id&&displayName(a.worker_id),a.client_id&&displayName(a.client_id),a.target_id&&"→ "+displayName(a.target_id),a.department,a.bps!==null?a.bps/100+"%":null,a.minutes!==null?hours(a.minutes):null,a.cents!==null?money(a.cents)+" / mês":null,a.one_time_cents!==null?money(a.one_time_cents)+" único":null,a.label].filter(Boolean).join(" · ")}</p>)}
 {p?p.issues.map(x=><small key={x}>{x}</small>):<p role="alert">Hipótese incompatível. Revise na conversa.</p>}
 <div className="privateScenarioTop"><button className="ds-button" disabled={busy||scenarios.length>=12} onClick={()=>{let id="copy-"+(++counter.current);while(scenarios.some(x=>x.id===id))id="copy-"+(++counter.current);setScenarios(old=>[...old,{...s,id,title:s.title+" (cópia)"}]);}}>Duplicar</button><button className="ds-button" disabled={busy} onClick={()=>{setScenarios(old=>old.filter(x=>x.id!==s.id));setPinned(old=>old.filter(x=>x!==s.id));}}>Excluir</button></div></article>)}</div>
 {scenarios.length>0?<article className="dashboardSurface"><h3>Comparativo consolidado · mensal</h3><div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Indicador</th>{all.map(({s})=><th key={s.id}>{s.title}</th>)}</tr></thead><tbody>
 {["Demanda","Capacidade","Ocupação","Déficit / saldo","Fee do cliente","Custos diretos do cliente","Contribuição do cliente","Margem do cliente","Custo total da empresa","Custo de equipe não alocado","Contribuição da empresa","Custos únicos"].map((label,i)=><tr key={label}><th>{label}</th>{all.map(({s,p})=>{const row=p?.rows.find(c=>c.id===client),d=row?.departments.find(d=>d.department===dep);const values=[hours(d?.demand??null),hours(d?.capacity??null),percent(d?.occupation??null),hours(d?.delta??null),money(row?.fee??null),money(row?.direct??null),money(row?.contribution??null),percent(row?.margin??null),money(p?.total??null),money(p?.unallocated??null),money(p?.contribution??null),money(p?.once??null)];return <td key={s.id}>{values[i]}</td>;})}</tr>)}</tbody></table></div>
 <small>Contribuição direta, não lucro líquido. Custos únicos separados. Custos não alocados permanecem na empresa.</small>
 <h3>Capacidade e demanda · {dep}</h3>
 <div className="privateScenarioChart">{all.map(({s,p})=>{const d=p?.rows.find(c=>c.id===client)?.departments.find(d=>d.department===dep);
 const max=Math.max(1,...all.flatMap(({p})=>{const row=p?.rows.find(c=>c.id===client)?.departments.find(d=>d.department===dep);return [row?.capacity??0,row?.demand??0];}));
 return <div key={s.id}><strong>{s.title}</strong>{[["Capacidade",d?.capacity??null],["Demanda",d?.demand??null]].map(([label,v])=><div key={label as string} className="privateScenarioChartRow"><small>{label}</small><span className="privateScenarioTrack">{v!==null?<span style={{width:100*Number(v)/max+"%",background:label==="Capacidade"?"#0c4160":"#c79830"}}/>:null}</span><strong>{hours(v as number|null)}</strong></div>)}</div>;})}</div>
 <h3>Impacto nos clientes · {dep}</h3><div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Cliente</th>{all.map(({s})=><th key={s.id}>{s.title}</th>)}</tr></thead><tbody>{[...new Map(all.flatMap(({p})=>p?.rows.map(c=>[c.id,c.name] as const)??[])).entries()].map(([id,name])=><tr key={id}><th>{name}</th>{all.map(({s,p})=>{const row=p?.rows.find(c=>c.id===id),d=row?.departments.find(d=>d.department===dep);return <td key={s.id}>{d?<>{hours(d.capacity)} capacidade / {hours(d.demand)} demanda<br/>{percent(d.occupation)} ocupação<br/>{money(row?.contribution??null)} contribuição</>:"—"}</td>;})}</tr>)}</tbody></table></div></article>:null}
 </main>
 <aside className="privateScenarioChat" aria-label="Conversa com Mugô IA">
 <h3>Mugô IA</h3><small>{session.ai.provider} · {session.ai.model}</small>
 {!session.ai.available?<p role="status">IA indisponível: configure uma API própria válida na empresa de referência desta organização. Não utilizaremos a chave de outro cliente ou da plataforma.</p>:null}
 <div className="privateScenarioMessages" ref={scroll} aria-live="polite">
 {messages.length===0?<p>Qual decisão vamos avaliar? Podemos discutir contratações, freelancers, realocações, escopo e renegociações.</p>:messages.map((m,i)=><div key={i} className={"privateScenarioMessage "+m.role}><strong>{m.role==="user"?"Gestor":"Mugô IA"}</strong><p>{m.text}</p></div>)}
 {busy?<p role="status">Analisando as hipóteses…</p>:null}
 </div>
 {error?<p role="alert">{error}</p>:null}
 <label className="privateScenarioConsent"><input type="checkbox" checked={consent} disabled={busy||!session.ai.available} onChange={e=>setConsent(e.target.checked)}/> Autorizo o envio desta conversa e das hipóteses em discussão ao meu provedor de IA.</label>
 <form onSubmit={e=>{e.preventDefault();void send();}}><label className="ds-field">Continue a discussão<textarea autoComplete="off" rows={4} maxLength={8000} value={draft} disabled={!session.ai.available||busy} onChange={e=>setDraft(e.target.value)} placeholder="E se compartilharmos um profissional e contratarmos um freelancer?"/></label><button type="submit" className="ds-button is-primary" disabled={busy||!consent||!draft.trim()||!session.ai.available}>Enviar</button></form>
 </aside>
 </div></>;
}
