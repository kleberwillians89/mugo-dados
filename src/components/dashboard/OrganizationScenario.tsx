import {useState} from "react";
import Drawer from "../Drawer";
import OrganizationScenarioAdvice from "./OrganizationScenarioAdvice";
import {simulateScenario,compareScenarios,scenarioLabels,type ScenarioKind,type ScenarioAction,type ScenarioBase} from "../../app/organizationScenario";

const money=(n:number|null)=>n===null?"—":(n/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const difference=(a:number|null,b:number|null)=>a===null||b===null?null:b-a;
const signed=(n:number|null)=>n!==null&&n>0?"+"+money(n):money(n);
const measures=[["team","Custo mensal da equipe"],["other","Outras despesas mensais"],["direct","Custo direto mensal"],["extra","Custos extraordinários (uma vez)"],["periodDirect","Custo direto no período"],["media","Investimento mensal em mídia"],["periodMedia","Investimento em mídia no período"]] as const;

export default function OrganizationScenario({month,base,companies,onClose,adviceAccess}:{month:string;base:ScenarioBase[];companies:{client_id:string;name:string}[];onClose:()=>void;adviceAccess?:{org:string;userId:string}}){
 const [months,setMonths]=useState(1);
 const [kind,setKind]=useState<ScenarioKind>("hire");
 const [company,setCompany]=useState(companies[0]?.client_id??"");
 const [target,setTarget]=useState("");
 const [amount,setAmount]=useState("");
 const [alternatives,setAlternatives]=useState<Record<"A"|"B",ScenarioAction[]>>({A:[],B:[]});
 const [compare,setCompare]=useState(false);
 const [active,setActive]=useState<"A"|"B">("A");
 const actions=alternatives[active];
 const setActions=(update:ScenarioAction[]|((old:ScenarioAction[])=>ScenarioAction[]))=>setAlternatives(old=>({...old,[active]:typeof update==="function"?update(old[active]):update}));
 const selectAlternative=(next:"A"|"B")=>{setActive(next);setAmount("");setError("");setTarget("");};

 const [error,setError]=useState("");
 const name=(id:string)=>companies.find(c=>c.client_id===id)?.name??"Unidade";
 let result:ReturnType<typeof simulateScenario>|null=null,calculationError="";
 try{result=simulateScenario(base,actions,months);}catch(e){calculationError=e instanceof Error?e.message:"Cenário inválido.";}
 let comparison:ReturnType<typeof compareScenarios>|null=null,comparisonError="";
 if(compare){
   try{comparison=compareScenarios(base,alternatives.A,alternatives.B,months);}
   catch{comparisonError="Uma das alternativas contém alterações incompatíveis. Revise os cenários A e B antes de comparar.";}
 }
 function add(){
   const value=Number(amount),cents=Math.round(value*100);
   if(!amount.trim()||!Number.isFinite(value)||Math.abs(value*100-cents)>0.0001){setError("Informe um valor com até duas casas decimais.");return;}
   const next=[...actions,{kind,company,target,amount:cents}];
   try{simulateScenario(base,next,months);setActions(next);setAmount("");setError("");}
   catch(e){setError(e instanceof Error?e.message:"Cenário inválido.");}
 }
 return <Drawer open width="lg" title="Simulador de cenários" description={"Rede Shopping · dados fictícios · referência "+month} onClose={onClose}>
 <div className="orgCostDetail orgScenario">
 <p>Experimente decisões sem alterar o Cadastro. Nenhum dado é salvo e nenhuma projeção de produtividade ou receita é presumida.</p>
 <label className="ds-field">Horizonte (meses)<select value={months} onChange={e=>setMonths(Number(e.target.value))}>{Array.from({length:12},(_,i)=><option key={i+1} value={i+1}>{i+1}</option>)}</select></label>
 <p>Os valores mensais se repetem durante o horizonte escolhido; despesas extraordinárias incidem uma única vez. Não é uma previsão.</p>
 <div className="orgScenarioTabs" role="group" aria-label="Modo do simulador">
   <button type="button" className={"ds-button"+(!compare?" is-primary":"")} aria-pressed={!compare} onClick={()=>{setCompare(false);selectAlternative("A");}}>Cenário único</button>
   <button type="button" className={"ds-button"+(compare?" is-primary":"")} aria-pressed={compare} onClick={()=>setCompare(true)}>Comparar cenários</button>
 </div>
 {compare?<><p>As alternativas partem da mesma competência e usam o mesmo horizonte. O cenário B começa sem alterações; editar uma alternativa não modifica a outra.</p>
 <div className="orgScenarioTabs" role="group" aria-label="Alternativa em edição">
   {(["A","B"] as const).map(id=><button key={id} type="button" className={"ds-button"+(active===id?" is-primary":"")} aria-pressed={active===id} onClick={()=>selectAlternative(id)}>Editar cenário {id} ({alternatives[id].length})</button>)}
 </div></>:null}
 <fieldset className="orgScenarioForm"><legend>{compare?"Adicionar alteração · cenário "+active:"Adicionar alteração"}</legend>
 <label className="ds-field">Decisão<select value={kind} onChange={e=>{setKind(e.target.value as ScenarioKind);setError("");}}>{Object.entries(scenarioLabels).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
 <label className="ds-field">{kind==="transfer"?"Unidade de origem":"Unidade"}<select value={company} onChange={e=>{setCompany(e.target.value);setTarget("");setError("");}}>{companies.map(c=><option key={c.client_id} value={c.client_id}>{c.name}</option>)}</select></label>
 {kind==="transfer"?<label className="ds-field">Unidade de destino<select value={target} onChange={e=>setTarget(e.target.value)}><option value="">Selecionar</option>{companies.filter(c=>c.client_id!==company).map(c=><option key={c.client_id} value={c.client_id}>{c.name}</option>)}</select></label>:null}
 <label className="ds-field">{kind==="extra"?"Valor único (R$)":"Valor mensal (R$)"}<input type="number" min="0.01" max="10000000000" step="0.01" value={amount} onChange={e=>setAmount(e.target.value)}/></label>
 {kind==="hire"||kind==="dismiss"?<small>Informe o custo total ou a economia mensal efetivamente atribuída à unidade. Não altera pessoas, dedicação (FTE) ou capacidade de entrega.</small>:null}
 <div className="orgScenarioAdd"><button type="button" className="ds-button is-primary" disabled={actions.length>=50} onClick={add}>Adicionar ao cenário</button></div>
 </fieldset>
 {error?<p role="alert">{error}</p>:null}
 {actions.length>0?<section aria-label="Alterações simuladas"><h3>Alterações simuladas{compare?" · cenário "+active:""}</h3>{actions.map((a,i)=><div key={i} className="orgExpenseEntry"><div><strong>{scenarioLabels[a.kind]}</strong><p>{name(a.company)}{a.kind==="transfer"?" → "+name(a.target??""):""} · {money(a.amount)} {a.kind==="extra"?"uma vez":"/ mês"}</p></div><button type="button" className="ds-button" aria-label={"Remover alteração "+(i+1)} onClick={()=>{setActions(old=>old.filter((_,j)=>i!==j));setError("");}}>Remover</button></div>)}<button type="button" className="ds-button" onClick={()=>{setActions([]);setError("");}}>Reiniciar cenário</button></section>:null}
 {calculationError?<p role="alert">{calculationError} Revise as alterações.</p>:null}
 {result&&!compare?<><h3>Impacto na carteira · {months} mês(es)</h3><div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Indicador</th><th>Referência</th><th>Simulado</th><th>Diferença</th></tr></thead><tbody>{measures.map(([k,label])=><tr key={k}><th scope="row">{label}</th><td>{money(result.base[k])}</td><td>{money(result.projected[k])}</td><td>{signed(difference(result.base[k],result.projected[k]))}</td></tr>)}</tbody></table></div>
 <p>A verba de mídia é exibida separadamente e não integra o custo direto. Os valores ausentes permanecem indisponíveis.</p>
 <h3>Impacto por unidade</h3><div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Unidade</th><th>Custo direto no período</th><th>Simulado</th><th>Diferença</th></tr></thead><tbody>{result.units.map(u=><tr key={u.id}><th scope="row">{name(u.id)}</th><td>{money(u.base.periodDirect)}</td><td>{money(u.projected.periodDirect)}</td><td>{signed(difference(u.base.periodDirect,u.projected.periodDirect))}</td></tr>)}</tbody></table></div></>:null}
 {compare?<section aria-label="Comparação de cenários">
 <h3>Comparação da carteira · {months} mês(es)</h3>
 {comparisonError?<p role="alert">{comparisonError}</p>:null}
 {comparison?<><div className="dashboardMetrics orgExecutiveMetrics orgScenarioSummary">
   {(["A","B"] as const).map(id=>{const projected=id==="A"?comparison.a:comparison.b;const delta=id==="A"?comparison.deltaA:comparison.deltaB;return <article key={id} className="dashboardMetric"><span>Cenário {id} · custo direto no período</span><strong>{money(projected.periodDirect)}</strong><small>{signed(delta.periodDirect)} em relação à referência</small></article>;})}
 </div>
 <div className="usersScroll"><table className="ds-table usersTable" aria-label="Comparação consolidada"><thead><tr><th>Indicador</th><th>Referência</th><th>Cenário A</th><th>Cenário B</th><th>B − A</th></tr></thead><tbody>{measures.map(([k,label])=><tr key={k}><th scope="row">{label}</th><td>{money(comparison.reference[k])}</td><td>{money(comparison.a[k])}</td><td>{money(comparison.b[k])}</td><td>{signed(comparison.deltaBA[k])}</td></tr>)}</tbody></table></div>
 <p>B − A indica quanto o cenário B acrescenta ou reduz em relação ao A, não uma recomendação. Menor custo não comprova melhor desempenho. Mídia permanece separada do custo direto.</p>
 <h3>Comparação por unidade</h3>
 <div className="usersScroll"><table className="ds-table usersTable" aria-label="Comparação por unidade"><thead><tr><th>Unidade</th><th>Indicador no período</th><th>Referência</th><th>Cenário A</th><th>Cenário B</th><th>B − A</th></tr></thead><tbody>{comparison.units.map(u=><tr key={u.id+":direct"}><th scope="row">{name(u.id)}</th><td>Custo direto</td><td>{money(u.reference.periodDirect)}</td><td>{money(u.a.periodDirect)}</td><td>{money(u.b.periodDirect)}</td><td>{signed(u.deltaBA.periodDirect)}</td></tr>)}{comparison.units.map(u=><tr key={u.id+":media"}><th scope="row">{name(u.id)}</th><td>Mídia</td><td>{money(u.reference.periodMedia)}</td><td>{money(u.a.periodMedia)}</td><td>{money(u.b.periodMedia)}</td><td>{signed(u.deltaBA.periodMedia)}</td></tr>)}</tbody></table></div>
 <p>Alternativas em memória. Ao fechar o simulador ou trocar de competência, ambas são descartadas.</p>
 </>:null}</section>:null}
 {adviceAccess&&(compare?comparison:result)&&(alternatives.A.length>0||(compare&&alternatives.B.length>0))?
 <OrganizationScenarioAdvice key={JSON.stringify([adviceAccess,month,months,alternatives.A,compare?alternatives.B:null])}
 access={adviceAccess} month={month} months={months} a={alternatives.A} b={compare?alternatives.B:null}/>:null}
 </div></Drawer>;
}
