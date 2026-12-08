import {clientClientPath,http,downloadStrategicReportFile} from "./api";
export type Topic="executive"|"performance"|"consumer"|"market"|"next_steps";
export type ReportNote={topic:Topic;author_name:string;body:string;updated_at:string;mine:boolean};
type Sample={status:"observed"|"no_data"|"unavailable";sample_count?:number;truncated?:boolean};
export type QualitativeEvidence={
 comments?:Sample&{sentiment?:Record<string,number>;themes?:{theme:string;sentiment:string;count:number}[]};
 clipping?:Sample&{articles?:{id:string;title:string;source:string;url:string|null;published_at:string|null;kind:string}[]};
 benchmark?:Sample&{observations?:{id:string;title:string;category:string;observed_at:string;url:string|null}[]};
 radar?:{status:"historical_not_verified"};
 memory?:{status:"available"|"unavailable"|"not_requested";items:PriorDecision[];truncated:boolean};
 synthesis?:{version:string;status:"available"|"insufficient_evidence";references:Record<string,StrategicReference>;findings:TransversalSignal[]};
};
export type StrategicReference={source:"comments"|"clipping"|"benchmark"|"brand_context";title?:string;observed_at?:string;updated_at?:string;fields?:Record<string,string>;sample_count?:number;truncated?:boolean;sentiment?:Record<string,number>;themes?:{theme:string;sentiment:string;count:number}[]};
export type TransversalSignal={id:string;topic:Topic;kind:"hypothesis"|"investigate";title:string;interpretation:string;recommendation:string;limitation:string;metric_ids:string[];evidence_ids:string[]};
export type StrategicState={transversal?:TransversalSignal[];captured:boolean;captured_at?:string;evidence?:QualitativeEvidence;notes:ReportNote[]};
const base=(id:string)=>clientClientPath("/studio/social-report/strategic/"+encodeURIComponent(id));
export const readStrategicReport=(id:string)=>http<StrategicState>(base(id));
export const captureStrategicReport=(id:string)=>http<StrategicState>(base(id)+"/capture",{method:"POST"});
export const downloadStrategicPdf=(id:string,signal?:AbortSignal)=>downloadStrategicReportFile(id,{signal});
export const saveStrategicNote=(id:string,topic:Topic,body:string)=>http<StrategicState>(base(id)+"/note",{method:"PUT",body:JSON.stringify({topic,body})});

import type {IntelligenceAnalysisRecord} from "./intelligenceTypes";
import type {Period} from "./PeriodContext";
import {humanizeAnalysisRecord} from "./technicalText";
const strategicBase=()=>clientClientPath("/studio/social-report/strategic");
export async function loadStrategicPeriod(period:Period, signal?:AbortSignal){
 const query=new URLSearchParams({start:period.start,end:period.end});
 const result=await http<{analysis:IntelligenceAnalysisRecord|null}>(strategicBase()+"/period?"+query,{signal});
 return {...result,analysis:humanizeAnalysisRecord(result.analysis)};
}
export async function prepareStrategicPeriod(period:Period,signal?:AbortSignal){
 const result=await http<{analysis:IntelligenceAnalysisRecord|null}>(strategicBase()+"/prepare",{method:"POST",body:JSON.stringify(period),signal,timeoutMs:100_000});
 return {...result,analysis:humanizeAnalysisRecord(result.analysis)};
}

export type Decision="adopted"|"completed"|"declined"|"reconsider";
export type DecisionCandidate={action_key:string;recommendation:string;metric_id:string;baseline:{label:string;value:number;format:string;source:string}};
export type DecisionEvent=DecisionCandidate&{id:string;analysis_id:string;decision:Decision;author_name:string;recorded_at:string;period_start:string;period_end:string};
export type PriorDecision={analysis_id:string;action_key:string;decision:Decision;recommendation:string;metric_id:string;period_start:string;period_end:string;recorded_at:string;comparison?:{before:number;after:number;label:string;format:string;source:string;limitation:string}|null};
export type DecisionState={status:"available"|"unavailable";candidates:DecisionCandidate[];history:DecisionEvent[];truncated:boolean};
export const loadStrategicMemory=(id:string,signal?:AbortSignal)=>http<DecisionState>(base(id)+"/memory",{signal});
export const registerStrategicDecision=(id:string,action_key:string,decision:Decision)=>http<DecisionState>(base(id)+"/memory",{method:"POST",body:JSON.stringify({action_key,decision})});
