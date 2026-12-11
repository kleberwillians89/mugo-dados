import {useState} from "react";
import Drawer from "../Drawer";
import {simulateScenario,scenarioLabels,type ScenarioKind,type ScenarioAction,type ScenarioBase} from "../../app/organizationScenario";

const money=(n:number|null)=>n===null?"—":(n/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const difference=(a:number|null,b:number|null)=>a===null||b===null?null:b-a;
const signed=(n:number|null)=>n!==null&&n>0?"+"+money(n):money(n);
const measures=[["team","Custo mensal da equipe"],["other","Outras despesas mensais"],["direct","Custo direto mensal"],["extra","Custos extraordinários (uma vez)"],["periodDirect","Custo direto no período"],["media","Investimento mensal em mídia"],["periodMedia","Investimento em mídia no período"]] as const;

export default function OrganizationScenario({month,base,companies,onClose}:{month:string;base:ScenarioBase[];companies:{client_id:string;name:string}[];onClose:()=>void}){
 const [months,setMonths]=useState(1);
 const [kind,setKind]=useState<ScenarioKind>("hire");
 const [company,setCompany]=useState(companies[0]?.client_id??"");
 const [target,setTarget]=useState("");
 const [amount,setAmount]=useState("");
 const [actions,setActions]=useState<ScenarioAction[]>([]);
 const [error,setError]=useState("");
 const name=(id:string)=>companies.find(c=>c.client_id===id)?.name??"Unidade";
 let result:ReturnType<typeof simulateScenario>|null=null,calculationError="";
 try{result=simulateScenario(base,actions,months);}catch(e){calculationError=e instanceof Error?e.message:"Cenário inválido.";}
 function add(){
   const value=Number(amount),cents=Math.round(value*100);
   if(!amount.trim()||!Number.isFinite(value)||Math.abs(value*100-cents)>0.0001){setError("Informe um valor com até duas casas decimais.");return;}
   const next=[...actions,{kind,company,target,amount:cents}];
   try{simulateScenario(base,next,months);setActions(next);setAmount("");setError("");}
   catch(e){setError(e instanceof Error?e.message:"Cenário inválido.");}
 }
 return <Drawer open width="lg" title="Simulador de cenários" description={"Rede Shopping · dados fictícios · referência "+month} onClose={onClose}>
 <div className="orgCostDetail">
 <p>Experimente decisões sem alterar o Cadastro. Nenhum dado é salvo e nenhuma projeção de produtividade ou receita é presumida.</p>
 <label className="ds-field">Horizonte (meses)<select value={months} onChange={e=>setMonths(Number(e.target.value))}>{Array.from({length:12},(_,i)=><option key={i+1} value={i+1}>{i+1}</option>)}</select></label>
 <p>Os valores mensais se repetem durante o horizonte escolhido; despesas extraordinárias incidem uma única vez. Não é uma previsão.</p>
 <fieldset><legend>Adicionar alteração</legend>
 <label className="ds-field">Decisão<select value={kind} onChange={e=>{setKind(e.target.value as ScenarioKind);setError("");}}>{Object.entries(scenarioLabels).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
 <label className="ds-field">{kind==="transfer"?"Unidade de origem":"Unidade"}<select value={company} onChange={e=>{setCompany(e.target.value);setTarget("");setError("");}}>{companies.map(c=><option key={c.client_id} value={c.client_id}>{c.name}</option>)}</select></label>
 {kind==="transfer"?<label className="ds-field">Unidade de destino<select value={target} onChange={e=>setTarget(e.target.value)}><option value="">Selecionar</option>{companies.filter(c=>c.client_id!==company).map(c=><option key={c.client_id} value={c.client_id}>{c.name}</option>)}</select></label>:null}
 <label className="ds-field">{kind==="extra"?"Valor único (R$)":"Valor mensal (R$)"}<input type="number" min="0.01" max="10000000000" step="0.01" value={amount} onChange={e=>setAmount(e.target.value)}/></label>
 {kind==="hire"||kind==="dismiss"?<small>Informe o custo total ou a economia mensal efetivamente atribuída à unidade. Não altera pessoas, dedicação (FTE) ou capacidade de entrega.</small>:null}
 <button type="button" className="ds-button is-primary" disabled={actions.length>=50} onClick={add}>Adicionar ao cenário</button>
 </fieldset>
 {error?<p role="alert">{error}</p>:null}
 {actions.length>0?<section aria-label="Alterações simuladas"><h3>Alterações simuladas</h3>{actions.map((a,i)=><div key={i} className="orgExpenseEntry"><div><strong>{scenarioLabels[a.kind]}</strong><p>{name(a.company)}{a.kind==="transfer"?" → "+name(a.target??""):""} · {money(a.amount)} {a.kind==="extra"?"uma vez":"/ mês"}</p></div><button type="button" className="ds-button" aria-label={"Remover alteração "+(i+1)} onClick={()=>{setActions(old=>old.filter((_,j)=>i!==j));setError("");}}>Remover</button></div>)}<button type="button" className="ds-button" onClick={()=>{setActions([]);setError("");}}>Reiniciar cenário</button></section>:null}
 {calculationError?<p role="alert">{calculationError} Revise as alterações.</p>:null}
 {result?<><h3>Impacto na carteira · {months} mês(es)</h3><div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Indicador</th><th>Referência</th><th>Simulado</th><th>Diferença</th></tr></thead><tbody>{measures.map(([k,label])=><tr key={k}><th scope="row">{label}</th><td>{money(result.base[k])}</td><td>{money(result.projected[k])}</td><td>{signed(difference(result.base[k],result.projected[k]))}</td></tr>)}</tbody></table></div>
 <p>A verba de mídia é exibida separadamente e não integra o custo direto. Os valores ausentes permanecem indisponíveis.</p>
 <h3>Impacto por unidade</h3><div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Unidade</th><th>Custo direto no período</th><th>Simulado</th><th>Diferença</th></tr></thead><tbody>{result.units.map(u=><tr key={u.id}><th scope="row">{name(u.id)}</th><td>{money(u.base.periodDirect)}</td><td>{money(u.projected.periodDirect)}</td><td>{signed(difference(u.base.periodDirect,u.projected.periodDirect))}</td></tr>)}</tbody></table></div></>:null}
 </div></Drawer>;
}
