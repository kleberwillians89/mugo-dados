// Pure synthetic planning reference. Never use these defaults for a real tenant.
export const DEMO_ORG="9e5a0000-0000-4000-8000-000000000001";
const IDS=["demo-rede-shopping-1","demo-rede-shopping-2"] as const;
export const demandDepartments=["Social Media","Redação","Atendimento","Planejamento","Produção","Mídia","Relacionamento"] as const;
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
type DemoWork={types:string[];quantities:number[][];reference:number[];samples:number[];capacities:number[]};
const shared=(reference:number[],capacities:number[]):DemoWork=>({types,quantities,reference,samples:[85,120,42,36,12],capacities});
// Fictional department-specific work mixes: not every social deliverable
// requires media buying, production or strategic planning.
const work:Record<DemandDepartment,DemoWork>={
 "Social Media":shared([25,48,110,195,380],[60,68]),
 "Redação":{types:["Roteiro","Texto publicitário","Texto institucional","Revisão de texto"],quantities:[[4,8,2,5],[6,9,3,7]],reference:[90,45,120,20],samples:[26,42,18,35],capacities:[25,28]},
 "Atendimento":{types:["Briefing","Alinhamento","Acompanhamento de demanda","Reunião"],quantities:[[4,8,15,4],[5,9,18,5]],reference:[30,20,15,45],samples:[24,40,60,20],capacities:[20,20]},
 "Planejamento":{types:["Planejamento editorial","Planejamento de campanha","Pesquisa e diagnóstico","Revisão estratégica"],quantities:[[1,2,2,2],[1,2,3,3]],reference:[180,240,120,90],samples:[18,14,22,16],capacities:[18,23]},
 "Produção":{types:["Captação de imagem","Captação de vídeo","Edição de vídeo","Produção de campanha","Organização de evento"],quantities:[[2,2,5,2,1],[3,3,8,2,1]],reference:[120,180,90,240,180],samples:[20,16,32,12,14],capacities:[28,30]},
 "Mídia":{types:["Planejamento de mídia","Configuração de campanha","Otimização","Relatório de mídia"],quantities:[[1,2,8,1],[1,2,12,1]],reference:[120,90,45,120],samples:[18,24,60,18],capacities:[16,18]},
 "Relacionamento":{types:["Monitoramento de comentários","Resposta a interações","Tratamento de ocorrência","Relatório de relacionamento"],quantities:[[12,40,4,2],[15,50,6,2]],reference:[20,5,30,90],samples:[40,120,24,16],capacities:[16,20]},
};
export function demoDemand(org:string,clients:{client_id:string;name:string}[],department:DemandDepartment,month:string){
 if(org!==DEMO_ORG||clients.length!==2||IDS.some(id=>!clients.some(c=>c.client_id===id))||month!=="2026-12")return null;
 const fixture=work[department];
 if(!fixture)return null;
 return IDS.map((id,i)=>({
  id,name:clients.find(c=>c.client_id===id)!.name,capacityMinutes:fixture.capacities[i]*60,
  items:fixture.types.map((type,j)=>({type,quantity:fixture.quantities[i][j],typicalMinutes:fixture.reference[j],samples:fixture.samples[j]}))
 }));
}


export type KanbanDemandRow={client_id:string;department:DemandDepartment|null;work_type:string|null;calendar_linked:boolean;quantity:number;samples:number;historical_count:number;typical_minutes:number|null};
export type KanbanDemand={coverage:"partial";history_months:6;rows:KanbanDemandRow[]};
export function validKanbanDemand(value:KanbanDemand,clients:{client_id:string;status:string}[]){
 const count=(v:unknown)=>typeof v==="number"&&Number.isSafeInteger(v)&&v>=0;
 const allowed=["Roteiro de vídeo","Texto livre","Texto de post","Legenda","Artigo / blog","E-mail","Release","Texto de campanha","Reels","Carrossel","Post estático","Story","Vídeo"];
 if(!value||value.coverage!=="partial"||value.history_months!==6||!Array.isArray(value.rows))return false;
 const seen=new Set<string>();
 const refs=new Map<string,string>();
 return value.rows.every(r=>{
  if(!r||!clients.some(c=>c.client_id===r.client_id&&c.status==="active")||!(r.department===null||demandDepartments.includes(r.department))||!(r.work_type===null||allowed.includes(r.work_type))||typeof r.calendar_linked!=="boolean"||!count(r.quantity)||r.quantity===0||!count(r.samples)||!count(r.historical_count)||r.samples>r.historical_count)return false;
  if(r.typical_minutes!==null&&(!count(r.typical_minutes)||r.typical_minutes<1||r.typical_minutes>480||r.calendar_linked||r.department===null||r.work_type===null||r.samples<10||r.samples*5<r.historical_count*4))return false;
  const key=JSON.stringify([r.client_id,r.department,r.work_type,r.calendar_linked]);if(seen.has(key))return false;seen.add(key);
  const group=JSON.stringify([r.department,r.work_type,r.calendar_linked]);
  const ref=JSON.stringify([r.samples,r.historical_count,r.typical_minutes]);
  if(refs.has(group)&&refs.get(group)!==ref)return false;refs.set(group,ref);return true;
 });
}
export function aggregateKanbanDemand(rows:KanbanDemandRow[]){
 const grouped=new Map<string,{type:string;quantity:number;typicalMinutes:number|null;samples:number;historicalCount:number}>();
 for(const row of rows){
  const key=JSON.stringify([row.work_type,row.calendar_linked]);
  const prev=grouped.get(key);
  const label=(row.work_type??"Tipo não identificado")+(row.calendar_linked?" · Calendário":"");
  const value={type:label,quantity:row.quantity,typicalMinutes:row.typical_minutes,samples:row.samples,historicalCount:row.historical_count};
  if(prev){
   if(prev.typicalMinutes!==value.typicalMinutes||prev.samples!==value.samples||prev.historicalCount!==value.historicalCount)throw new Error("Referência divergente.");
   prev.quantity+=row.quantity;
  }else grouped.set(key,value);
 }
 const items=[...grouped.values()].sort((a,b)=>b.quantity-a.quantity||a.type.localeCompare(b.type,"pt-BR"));
 return {...estimateDemand(items),historical:items.map(r=>r.historicalCount)};
}
