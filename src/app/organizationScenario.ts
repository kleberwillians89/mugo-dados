// Pure, read-only simulation of declared monthly allocations. All amounts are integer BRL cents.
import type {FinanceRow} from "./organizationFinance";

export type ScenarioKind="hire"|"dismiss"|"teamIncrease"|"teamDecrease"|"transfer"|"expenseIncrease"|"expenseDecrease"|"mediaIncrease"|"mediaDecrease"|"extra";
export type ScenarioAction={kind:ScenarioKind;company:string;target?:string;amount:number};
export type ScenarioBase={id:string;team:number|null;other:number|null;media:number|null};
type Unit=ScenarioBase & {extra:number};
export const scenarioLabels:Record<ScenarioKind,string>={
 hire:"Contratar (custo alocado)",dismiss:"Desligar (economia alocada)",teamIncrease:"Aumentar custo da equipe",teamDecrease:"Reduzir custo da equipe",transfer:"Redistribuir custo entre unidades",expenseIncrease:"Aumentar despesa direta",expenseDecrease:"Reduzir despesa direta",mediaIncrease:"Aumentar investimento em mídia",mediaDecrease:"Reduzir investimento em mídia",extra:"Custo extraordinário único",
};
const MAX=10**12;
const valid=(n:number|null):n is number=>n!==null&&Number.isSafeInteger(n)&&n>=0&&n<=MAX;
const sum=(values:(number|null)[])=>values.every(valid)?values.reduce<number>((a,b)=>a+b!,0):null;
export const scenarioBase=(rows:FinanceRow[]):ScenarioBase[]=>rows.map(r=>({id:r.client_id,team:r.team_cost_cents??null,other:r.other_direct_cost_cents??null,media:r.media_spend_cents??null}));
export function scenarioTotals(units:Unit[],months:number){
 const team=sum(units.map(u=>u.team)),other=sum(units.map(u=>u.other)),media=sum(units.map(u=>u.media)),extra=sum(units.map(u=>u.extra));
 const direct=team===null||other===null?null:team+other;
 return {team,other,media,extra,direct,periodDirect:direct===null||extra===null?null:direct*months+extra,periodMedia:media===null?null:media*months};
}
export function simulateScenario(base:ScenarioBase[],actions:ScenarioAction[],months:number){
 if(!Number.isInteger(months)||months<1||months>12||!base.length||base.length>100||actions.length>50||new Set(base.map(u=>u.id)).size!==base.length)throw new Error("Cenário inválido.");
 if(base.some(u=>[u.team,u.other,u.media].some(n=>n!==null&&!valid(n))))throw new Error("Valores de referência inválidos.");
 const original=base.map(u=>({...u,extra:0})),units=original.map(u=>({...u}));
 function adjust(u:Unit,key:"team"|"other"|"media"|"extra",delta:number){
   const old=u[key];
   if(old===null)throw new Error("Valor de referência indisponível. Não é possível presumir zero.");
   const next=old+delta;
   if(!valid(next))throw new Error("A alteração excede o saldo disponível ou o limite permitido.");
   u[key]=next;
 }
 for(const a of actions){
   const u=units.find(v=>v.id===a.company);
   if(!u||!valid(a.amount)||a.amount===0)throw new Error("Informe uma unidade e um valor positivo válido.");
   switch(a.kind){
     case "hire":case "teamIncrease":adjust(u,"team",a.amount);break;
     case "dismiss":case "teamDecrease":adjust(u,"team",-a.amount);break;
     case "transfer":{
       const target=units.find(v=>v.id===a.target);
       if(!target||target===u)throw new Error("Selecione outra unidade para receber o custo.");
       adjust(u,"team",-a.amount);adjust(target,"team",a.amount);break;
     }
     case "expenseIncrease":adjust(u,"other",a.amount);break;
     case "expenseDecrease":adjust(u,"other",-a.amount);break;
     case "mediaIncrease":adjust(u,"media",a.amount);break;
     case "mediaDecrease":adjust(u,"media",-a.amount);break;
     case "extra":adjust(u,"extra",a.amount);break;
     default:throw new Error("Alteração inválida.");
   }
 }
 return {base:scenarioTotals(original,months),projected:scenarioTotals(units,months),units:units.map(u=>({id:u.id,base:scenarioTotals(original.filter(v=>v.id===u.id),months),projected:scenarioTotals([u],months)}))};
}


export type ScenarioComparison = ReturnType<typeof compareScenarios>;
export function compareScenarios(base:ScenarioBase[],a:ScenarioAction[],b:ScenarioAction[],months:number){
 // Each alternative starts at the same unmodified competence; neither is
 // applied to the other's output. An invalid alternative cannot be ranked.
 const first=simulateScenario(base,a,months),second=simulateScenario(base,b,months);
 const diff=(x:number|null,y:number|null)=>x===null||y===null?null:y-x;
 const delta=(x:typeof first.projected,y:typeof first.projected)=>{
   return {team:diff(x.team,y.team),other:diff(x.other,y.other),media:diff(x.media,y.media),
           extra:diff(x.extra,y.extra),direct:diff(x.direct,y.direct),
           periodDirect:diff(x.periodDirect,y.periodDirect),periodMedia:diff(x.periodMedia,y.periodMedia)};
 };
 return {reference:first.base,a:first.projected,b:second.projected,deltaA:delta(first.base,first.projected),
   deltaB:delta(first.base,second.projected),deltaBA:delta(first.projected,second.projected),
   units:first.units.map((u,i)=>({id:u.id,reference:u.base,a:u.projected,b:second.units[i].projected,
     deltaBA:delta(u.projected,second.units[i].projected)}))};
}
