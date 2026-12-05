import { http,clientClientPath } from "./api";
import { taskChanged } from "./crm";

export type CalendarPlanPost = {id:string;title:string;channel:string|null;format:string|null;pillar:string|null;day:string;time:string};
export type CalendarPlanStatus = "internal_review"|"internal_approved"|"final_review"|"approved"|"changes";
export type CalendarPlanReview = {
  id:string;period_start:string;period_end:string;version:number;status:CalendarPlanStatus;
  snapshot:CalendarPlanPost[];updated_at:string;
  history:{id:string;action:string;version:number;actor_name?:string;comment?:string;created_at:string}[];
};
export type PlanState={review:CalendarPlanReview|null;changed:boolean;count:number};
type Action="submit"|"forward"|"internal_approve"|"internal_changes"|"final_approve"|"final_changes";
const base=(final=false)=>clientClientPath(final?"/studio/approvals/calendar-plans":"/studio/calendar/plan-reviews");
export function getCalendarPlan(start:string,end:string){
  return http<PlanState>(base()+"/state?start="+encodeURIComponent(start)+"&end="+encodeURIComponent(end));
}
export function listCalendarPlans(month:string,final:boolean){
  return http<{reviews:CalendarPlanReview[]}>(base(final)+"?month="+encodeURIComponent(month));
}
export function actCalendarPlan(start:string,end:string,version:number,action:Action,comment?:string){
  return http<PlanState>(base(action.startsWith("final_")),{method:"POST",body:JSON.stringify({start,end,version,action,comment:comment||null})}).then(taskChanged);
}
export const PLAN_STATUS:Record<CalendarPlanStatus,string>={
  internal_review:"Em aprovação interna",internal_approved:"Aprovado internamente",final_review:"Em aprovação final",approved:"Aprovado na etapa final",changes:"Ajustes solicitados"
};
export const PLAN_ACTION:Record<string,string>={submit:"Enviado para aprovação interna",internal_approve:"Aprovado internamente",internal_changes:"Ajuste interno solicitado",forward:"Enviado para aprovação final",final_approve:"Aprovado na etapa final",final_changes:"Ajuste final solicitado"};
