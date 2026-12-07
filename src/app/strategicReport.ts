import {clientClientPath,http} from "./api";
export type Topic="executive"|"performance"|"consumer"|"market"|"next_steps";
export type ReportNote={topic:Topic;author_name:string;body:string;updated_at:string;mine:boolean};
type Sample={status:"observed"|"no_data"|"unavailable";sample_count?:number;truncated?:boolean};
export type QualitativeEvidence={
 comments:Sample&{sentiment?:Record<string,number>};
 clipping:Sample&{articles?:{id:string;title:string;source:string;url:string|null;published_at:string|null;kind:string}[]};
 radar:{status:"historical_not_verified"};
};
export type StrategicState={captured:boolean;captured_at?:string;evidence?:QualitativeEvidence;notes:ReportNote[]};
const base=(id:string)=>clientClientPath("/studio/social-report/strategic/"+encodeURIComponent(id));
export const readStrategicReport=(id:string)=>http<StrategicState>(base(id));
export const captureStrategicReport=(id:string)=>http<StrategicState>(base(id)+"/capture",{method:"POST"});
export const saveStrategicNote=(id:string,topic:Topic,body:string)=>http<StrategicState>(base(id)+"/note",{method:"PUT",body:JSON.stringify({topic,body})});
