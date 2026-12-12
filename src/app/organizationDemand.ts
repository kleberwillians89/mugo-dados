// Pure synthetic planning reference. Never use these defaults for a real tenant.
export const DEMO_ORG="9e5a0000-0000-4000-8000-000000000001";
const IDS=["demo-rede-shopping-1","demo-rede-shopping-2"] as const;
export const demandDepartments=["Criação","Redação","Atendimento"] as const;
export type DemandDepartment=typeof demandDepartments[number];
export type DemandItem={type:string;quantity:number;typicalMinutes:number|null;samples:number};
export function estimateDemand(items:DemandItem[]){
 const valid=(v:number)=>Number.isSafeInteger(v)&&v>=0;
 const rows=items.map(r=>{
  if(!valid(r.quantity)||!valid(r.samples)||r.typicalMinutes!==null&&!valid(r.typicalMinutes))throw new Error("Referência inválida.");
  const minutes=r.quantity===0?0:r.typicalMinutes!==null&&r.samples>=10?r.quantity*r.typicalMinutes:null;
  if(minutes!==null&&!Number.isSafeInteger(minutes))throw new Error("Referência inválida.");
  return {...r,minutes};
 });
 const quantity=rows.reduce((n,r)=>n+r.quantity,0);
 const covered=rows.reduce((n,r)=>n+(r.minutes!==null?r.quantity:0),0);
 const knownMinutes=rows.reduce((n,r)=>n+(r.minutes??0),0);
 if(![quantity,covered,knownMinutes].every(valid))throw new Error("Referência inválida.");
 return {rows,quantity,covered,knownMinutes,totalMinutes:rows.length&&covered===quantity?knownMinutes:null};
}
const types=["Story","Post estático","Carrossel","Reels","Campanha"];
// Planned counts match December's synthetic network plan (50 and 45).
const quantities=[[15,20,8,5,2],[10,15,10,8,2]];
const reference:Record<DemandDepartment,number[]>={"Criação":[25,48,110,195,380],"Redação":[15,25,45,60,100],"Atendimento":[10,15,20,30,60]};
const samples=[85,120,42,36,12];
const capacities:Record<DemandDepartment,number[]>={"Criação":[60,68],"Redação":[25,28],"Atendimento":[20,20]};
export function demoDemand(org:string,clients:{client_id:string;name:string}[],department:DemandDepartment,month:string){
 if(org!==DEMO_ORG||clients.length!==2||IDS.some(id=>!clients.some(c=>c.client_id===id))||month!=="2026-12")return null;
 return IDS.map((id,i)=>({
  id,name:clients.find(c=>c.client_id===id)!.name,capacityMinutes:capacities[department][i]*60,
  items:types.map((type,j)=>({type,quantity:quantities[i][j],typicalMinutes:reference[department][j],samples:samples[j]}))
 }));
}
