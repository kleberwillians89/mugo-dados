import {postOrganizationSession} from "./api";
import type {ScenarioAction} from "./organizationScenario";
export type Advice={leitura:string;riscos:string;premissas:string;proximos_passos:string};
export const adviceLabels={leitura:"Leitura financeira",riscos:"Riscos e pontos de atenção",premissas:"Premissas a validar",proximos_passos:"Próximos passos"} as const;
export async function consultScenario(userId:string,org:string,month:string,months:number,a:ScenarioAction[],b:ScenarioAction[]|null,signal:AbortSignal):Promise<Advice>{
 if(org!=="9e5a0000-0000-4000-8000-000000000001")throw new Error("Consulta indisponível.");
 const clean=(actions:ScenarioAction[])=>actions.map(x=>({kind:x.kind,company:x.company,amount:x.amount,...(x.kind==="transfer"?{target:x.target}:{})}));
 const response=await postOrganizationSession<{organization_id:string;month:string;advice:Advice}>(userId,"/"+encodeURIComponent(org)+"/scenario-advice?month="+encodeURIComponent(month+"-01"),{consent:true,months,a:clean(a),b:b===null?null:clean(b)},{signal,timeoutMs:65000});
 if(response.organization_id!==org||response.month!==month||!response.advice||Object.keys(adviceLabels).some(k=>typeof response.advice[k as keyof Advice]!=="string"||!response.advice[k as keyof Advice].trim()||response.advice[k as keyof Advice].length>1500))throw new Error("Resposta indisponível.");
 return response.advice;
}
