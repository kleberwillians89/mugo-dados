import {demandDepartments,type DemandDepartment} from "./organizationDemand";
import {readOrganizationSession,postOrganizationSession} from "./api";
export type Dept=DemandDepartment;
export type Allocation={client_id:string;basis_points:number};
export type Worker={id:string;name:string;department:Dept;minutes:number|null;allocations:Allocation[]};
export type Company={id:string;name:string;deliveries:number|null;requests:number|null};
export type Reference={companies:Company[];workers:Worker[];demands:{client_id:string;department:Dept;minutes:number}[];reviewed:boolean;fictional:boolean};
export type Session={organization_id:string;month:string;reference:Reference;ai:{available:boolean;provider:string;model:string}};
export type Message={role:"user"|"assistant";text:string};
export type Action={kind:"hire"|"freelance"|"move"|"dismiss"|"replace"|"fee"|"scope"|"lose_client"|"new_client";client_id:string|null;target_id:string|null;worker_id:string|null;department:Dept|null;bps:number|null;minutes:number|null;cents:number|null;one_time_cents:number|null;label:string};
export type Scenario={id:string;title:string;actions:Action[]};
export type Premise={kind:"fee"|"other"|"worker_cost"|"demand"|"availability";subject_id:string;department:Dept|null;value:number};
export type Answer={reply:string;scenarios:Scenario[];premises:Premise[]};
export const labels:Record<Action["kind"],string>={hire:"Contratar",freelance:"Contratar freelancer",move:"Realocar dedicação",dismiss:"Simular desligamento",replace:"Substituir profissional",fee:"Alterar fee",scope:"Alterar demanda",lose_client:"Perder cliente",new_client:"Novo cliente"};
const max=10**12;
const integer=(n:unknown,limit=max):n is number=>typeof n==="number"&&Number.isSafeInteger(n)&&n>=0&&n<=limit;
const nullable=(n:unknown,limit=max)=>n===null||integer(n,limit);
const dept=(d:unknown):d is Dept=>demandDepartments.includes(d as Dept);
const key=(c:string,d:Dept)=>JSON.stringify([c,d]);
const has=(o:object,k:string)=>Object.prototype.hasOwnProperty.call(o,k);
const validId=(v:unknown):v is string=>typeof v==="string"&&v.length>0&&v.length<=200;
function validReference(r:Reference){
 if(!r||!Array.isArray(r.companies)||!Array.isArray(r.workers)||!Array.isArray(r.demands)||typeof r.reviewed!=="boolean"||typeof r.fictional!=="boolean")return false;
 const ids=new Set(r.companies.map(c=>c.id));
 return ids.size===r.companies.length&&r.companies.every(c=>validId(c.id)&&typeof c.name==="string"&&nullable(c.deliveries)&&nullable(c.requests))&&
 new Set(r.workers.map(w=>w.id)).size===r.workers.length&&r.workers.every(w=>validId(w.id)&&typeof w.name==="string"&&dept(w.department)&&nullable(w.minutes,1000000)&&Array.isArray(w.allocations)&&new Set(w.allocations.map(a=>a.client_id)).size===w.allocations.length&&w.allocations.every(a=>ids.has(a.client_id)&&integer(a.basis_points,10000)&&a.basis_points>0)&&w.allocations.reduce((s,a)=>s+a.basis_points,0)<=10000)&&
 r.demands.every(d=>ids.has(d.client_id)&&dept(d.department)&&integer(d.minutes,1000000));
}
export function validPremise(p:Premise,r:Reference){
 return !!p&&integer(p.value)&&(
 p.kind==="fee"||p.kind==="other"?p.department===null&&r.companies.some(c=>c.id===p.subject_id):
 p.kind==="worker_cost"||p.kind==="availability"?p.department===null&&r.workers.some(w=>w.id===p.subject_id)&&(p.kind!=="availability"||p.value<=1000000):
 p.kind==="demand"&&dept(p.department)&&p.value<=1000000&&r.companies.some(c=>c.id===p.subject_id));
}
export function validScenario(s:Scenario){
 return !!s&&typeof s.id==="string"&&s.id!=="current"&&/^[A-Za-z0-9_-]{1,24}$/.test(s.id)&&typeof s.title==="string"&&s.title.length>0&&s.title.length<=160&&Array.isArray(s.actions)&&s.actions.length>0&&s.actions.length<=20&&s.actions.every(a=>!!a&&has(labels,a.kind)&&[a.client_id,a.target_id,a.worker_id].every(v=>v===null||validId(v))&&(a.department===null||dept(a.department))&&nullable(a.bps,10000)&&(a.bps===null||a.bps>0)&&nullable(a.minutes,1000000)&&nullable(a.cents)&&nullable(a.one_time_cents)&&typeof a.label==="string"&&a.label.length<=160);
}
const path=(org:string,month:string,route:string)=>"/"+encodeURIComponent(org)+"/"+route+"?month="+encodeURIComponent(month+"-01");
export async function openPrivateScenario(user:string,org:string,month:string,signal?:AbortSignal){
 const r=await readOrganizationSession<Session>(user,path(org,month,"scenario-session"),signal);
 if(r.organization_id!==org||r.month!==month||!validReference(r.reference)||r.reference.fictional!==(org==="9e5a0000-0000-4000-8000-000000000001")||typeof r.ai?.available!=="boolean")throw new Error("Sessão indisponível");
 return r;
}
export async function askPrivateScenario(user:string,org:string,month:string,messages:Message[],scenarios:Scenario[],signal:AbortSignal){
 const r=await postOrganizationSession<{organization_id:string;month:string;answer:Answer}>(user,path(org,month,"scenario-chat"),{consent:true,messages,scenarios},{signal,timeoutMs:90000});
 const a=r.answer;
 if(r.organization_id!==org||r.month!==month||!a||typeof a.reply!=="string"||!Array.isArray(a.scenarios)||a.scenarios.length>8||!a.scenarios.every(validScenario)||new Set(a.scenarios.map(s=>s.id)).size!==a.scenarios.length||!Array.isArray(a.premises)||a.premises.length>50)throw new Error("Resposta inválida");
 return a;
}
export const premiseKey=(p:Pick<Premise,"kind"|"subject_id"|"department">)=>JSON.stringify([p.kind,p.subject_id,p.department]);
type PWorker=Worker&{cost:number|null};
type PCompany=Company&{fee:number|null;other:number|null;active:boolean};
const sum=(values:(number|null)[])=>values.some(x=>x===null)?null:values.reduce<number>((s,v)=>s+(v??0),0);
const diff=(a:number|null,b:number|null)=>a===null||b===null?null:a-b;
function portion(w:Worker,n:number|null,id:string){
 const ordered=[...w.allocations].sort((a,b)=>a.client_id.localeCompare(b.client_id));
 let before=0;for(const a of ordered){
  if(a.client_id===id)return n===null?null:Math.round(n*(before+a.basis_points)/10000)-Math.round(n*before/10000);
  before+=a.basis_points;
 }
 return 0;
}
function unassigned(w:PWorker){
 const bps=w.allocations.reduce((s,a)=>s+a.basis_points,0);
 return bps===10000?0:w.cost===null?null:w.cost-Math.round(w.cost*bps/10000);
}
export function project(reference:Reference,premises:Premise[],actions:Action[]){
 const values=new Map(premises.filter(p=>validPremise(p,reference)).map(p=>[premiseKey(p),p.value]));
 const get=(kind:Premise["kind"],subject_id:string,department:Dept|null=null)=>values.get(premiseKey({kind,subject_id,department}))??null;
 const workers:PWorker[]=reference.workers.map(w=>({...w,allocations:w.allocations.map(a=>({...a})),minutes:get("availability",w.id)??w.minutes,cost:get("worker_cost",w.id)}));
 const companies:PCompany[]=reference.companies.map(c=>({...c,fee:get("fee",c.id),other:get("other",c.id),active:true}));
 const demands=new Map<string,number|null>();
 for(const c of companies)for(const d of demandDepartments)demands.set(key(c.id,d),get("demand",c.id,d)??reference.demands.find(x=>x.client_id===c.id&&x.department===d)?.minutes??null);
 let once:number|null=0;
 const issues:string[]=[];
 const complete=reference.reviewed;
 const fail=()=>{throw new Error("Ação incompatível com a estrutura ou premissa ausente. Revise na conversa.");};
 const company=(id:string|null)=>companies.find(c=>c.id===id&&c.active);
 const worker=(id:string|null)=>workers.find(w=>w.id===id);
 const addOnce=(n:number|null)=>{once=once===null||n===null?null:once+n;};
 actions.forEach((a,i)=>{
  const c=company(a.client_id),w=worker(a.worker_id);
  if(a.kind==="hire"||a.kind==="freelance"){
   if(!c||!a.department)fail();
   workers.push({id:"scenario-worker-"+i,name:a.label||labels[a.kind],department:a.department!,minutes:a.minutes,cost:a.cents,allocations:[{client_id:c!.id,basis_points:10000}]});
   addOnce(a.one_time_cents);
  }else if(a.kind==="move"){
   const target=company(a.target_id),from=w?.allocations.find(x=>x.client_id===a.client_id);
   if(!w||!c||!target||target.id===c.id||!from||!a.bps||a.bps>from.basis_points)fail();
   from!.basis_points-=a.bps!;
   const existing=w!.allocations.find(x=>x.client_id===target!.id);
   if(existing)existing.basis_points+=a.bps!;else w!.allocations.push({client_id:target!.id,basis_points:a.bps!});
   w!.allocations=w!.allocations.filter(x=>x.basis_points>0);
  }else if(a.kind==="dismiss"){
   if(!w)fail();
   workers.splice(workers.indexOf(w!),1);addOnce(a.one_time_cents);
  }else if(a.kind==="replace"){
   if(!w)fail();
   w!.minutes=a.minutes;w!.cost=a.cents;w!.name=a.label||"Substituto";addOnce(a.one_time_cents);
  }else if(a.kind==="fee"){
   if(!c)fail();c!.fee=a.cents;
  }else if(a.kind==="scope"){
   if(!c||!a.department)fail();demands.set(key(c!.id,a.department!),a.minutes);
  }else if(a.kind==="lose_client"){
   if(!c)fail();c!.active=false;c!.fee=0;
   // Other recurring costs may continue after losing the account.
   for(const person of workers)person.allocations=person.allocations.filter(x=>x.client_id!==c!.id);
   for(const d of demandDepartments)demands.set(key(c!.id,d),0);
  }else if(a.kind==="new_client"){
   if(!a.client_id?.startsWith("new:")||companies.some(x=>x.id===a.client_id)||!a.label.trim())fail();
   companies.push({id:a.client_id!,name:a.label,deliveries:null,requests:null,fee:a.cents,other:null,active:true});
   for(const d of demandDepartments)demands.set(key(a.client_id!,d),null);
  }
 });
 const rows=companies.map(c=>{
  const departments=demandDepartments.map(d=>{
   const assigned=workers.filter(w=>w.department===d&&w.allocations.some(a=>a.client_id===c.id));
   const capacity=complete?sum(assigned.map(w=>portion(w,w.minutes,c.id))):null;
   const demand=demands.get(key(c.id,d))??null;
   return {department:d,capacity,demand,delta:diff(capacity,demand),occupation:demand===null||capacity===null||capacity===0?null:demand/capacity*100};
  });
  const team=complete?sum(workers.flatMap(w=>w.allocations.filter(a=>a.client_id===c.id).map(a=>portion(w,w.cost,a.client_id)))):null;
  const direct=sum([team,c.other]);
  const contribution=diff(c.fee,direct);
  return {...c,departments,team,direct,contribution,margin:contribution===null||!c.fee?null:contribution/c.fee*100};
 });
 const team=complete?sum(workers.map(w=>w.cost)):null;
 const unallocated=complete?sum(workers.map(w=>unassigned(w))):null;
 const total=sum([team,sum(companies.map(c=>c.other))]);
 const revenue=sum(companies.map(c=>c.fee));
 if(!complete)issues.push("Equipe de referência ainda não revisada. Capacidade e custo total indisponíveis.");
 if(once===null)issues.push("Custos únicos de contratação, transição ou desligamento não informados.");
 if(rows.some(c=>c.departments.some(d=>d.delta!==null&&d.delta<0)))issues.push("Existe déficit projetado em pelo menos um departamento. Confira também os clientes de origem.");
 if(rows.some(c=>c.departments.some(d=>d.demand!==null&&d.capacity===null)))issues.push("Há demanda sem capacidade conhecida.");
 return {rows,team,unallocated,total,revenue,contribution:diff(revenue,total),once,issues};
}
