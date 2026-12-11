import {useEffect,useRef,useState} from "react";
import {readFinance,saveFinance,type FinanceMonth,type FinanceSnapshot,type Worker,type Company,type ManagementModel,type DirectCostItem} from "../../app/organizationFinance";

const money=(n:number|null|undefined)=>n==null?"Não informado":(n/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const pct=(n:number|null|undefined)=>n==null?"—":(n/100).toLocaleString("pt-BR",{maximumFractionDigits:2})+"%";
function NumberField({label,value,onChange,max=10**12}:{label:string;value:number|null|undefined;onChange:(n:number|null)=>void;max?:number}){
  return <label className="ds-field">{label}<input type="number" min={0} max={max/100} step=".01" value={value==null?"":value/100} onChange={e=>{const s=e.target.value;if(!s){onChange(null);return;}const n=Math.round(Number(s)*100);if(Number.isSafeInteger(n)&&n>=0&&n<=max)onChange(n);}}/></label>;
}
export default function OrganizationFinance({org,userId,month,mode="dashboard",onMonthChange}:{org:string;userId:string;month:string;mode?:"dashboard"|"cadastro";onMonthChange?:(month:string)=>void}){
  const [data,setData]=useState<FinanceMonth|null>(null);
  const [draft,setDraft]=useState<FinanceSnapshot|null>(null);
  const [edit,setEdit]=useState(false);
  const [worker,setWorker]=useState("");
  const [company,setCompany]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState(false);
  const [revision,setRevision]=useState(0);
  const mounted=useRef(false),saving=useRef(false);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;}},[]);
  useEffect(()=>{
    let alive=true;const abort=new AbortController();
    setData(null);setDraft(null);setEdit(false);setWorker("");setCompany("");setError(false);setBusy(false);
    readFinance(userId,org,month,abort.signal).then(r=>{if(alive)setData(r);}).catch(()=>{/* No finance section without confirmed authority. */});
    return()=>{alive=false;abort.abort();};
  },[org,userId,month,revision]);
  if(!data||data.organization_id!==org||data.month!==month)return error?<section className="dashboardSection"><p role="alert">Gravação não confirmada. Consulte novamente antes de repetir.</p><button type="button" className="ds-button" onClick={()=>setRevision(r=>r+1)}>Atualizar dados financeiros</button></section>:null;
  if(data.access_level==="aggregate")return <section className="dashboardSection" aria-label="Gestão financeira"><header><div><span>GESTÃO DA ORGANIZAÇÃO</span><h2>Informações financeiras</h2></div></header><p>Acesso financeiro gerencial, somente leitura. Consulte os indicadores disponíveis no Dashboard; a edição e os dados individuais exigem autorização específica.</p></section>;
  const rows=data.calculated.companies;
  const activeDraft=draft??data.snapshot;
  const selectedWorker=activeDraft.workers.find(w=>w.user_id===worker);
  const selectedCompany=activeDraft.companies.find(c=>c.client_id===company);
  function setWorkerRecord(value:Worker|null){
    setDraft(old=>old?{...old,roster_reviewed:false,workers:[...old.workers.filter(w=>w.user_id!==worker),...(value?[value]:[])]}:old);
  }
  function setCompanyRecord(value:Company){
    setDraft(old=>old?{...old,companies:[...old.companies.filter(c=>c.client_id!==company),value]}:old);
  }
  const invalidModel=activeDraft.management_model==="network"&&activeDraft.companies.some(c=>c.kind!=="internal");
  const invalidExpenses=activeDraft.companies.some(c=>c.other_direct_cost_items!=null&&(c.other_direct_cost_items.some(i=>!i.category.trim()||!i.description.trim())||c.other_direct_cost_items.reduce((n,i)=>n+i.amount_cents,0)>10**12));
  const invalid=invalidExpenses||invalidModel||activeDraft.workers.some(w=>w.allocations.reduce((n,a)=>n+a.basis_points,0)>10000||(w.remuneration_cents!==null&&w.total_cost_cents!==null&&w.total_cost_cents<w.remuneration_cents));
  async function persist(){
    if(!data?.writable||!draft||invalid||saving.current||error)return;
    saving.current=true;setBusy(true);
    try{await saveFinance(userId,org,month,data.version,data.scope_token,draft);if(mounted.current)setRevision(r=>r+1);}
    catch{if(mounted.current){setError(true);setDraft(null);setEdit(false);setData(null);}}
    finally{saving.current=false;if(mounted.current)setBusy(false);}
  }
  return <section className="dashboardSection" aria-label="Gestão financeira">
    <header><div><span>GESTÃO DA ORGANIZAÇÃO</span><h2>{mode==="cadastro"?"Informações financeiras":"Rentabilidade da carteira"}</h2></div><small>Competência {month.slice(0,7)} · revisão {data.version}</small></header>
    {data.scope_changed?<p role="status">A equipe ou carteira mudou nesta competência. Revise as alocações e custos antes de confirmar a nova revisão. Os registros anteriores serão preservados.</p>:null}
    {onMonthChange?<label className="ds-field">Competência financeira<input type="month" min="2000-01" max="2100-12" value={month.slice(0,7)} disabled={busy} onChange={e=>{if(e.target.value)onMonthChange(e.target.value+"-01");}}/></label>:null}
    {mode==="dashboard"?<>
    <div className="dashboardMetrics">{([["Receita contratada",data.calculated.external_revenue_cents],["Custos diretos externos",data.calculated.external_direct_cost_cents],["Contribuição externa",data.calculated.external_contribution_cents],["Centros de custo internos",data.calculated.internal_direct_cost_cents],["Custo não alocado",data.calculated.unallocated_cost_cents]] as const).map(([label,n])=><article key={label} className="dashboardMetric" style={{cursor:"default"}}><span>{label}</span><strong>{money(n)}</strong></article>)}</div>
    <article className="dashboardSurface"><p>Margem externa: <b>{pct(data.calculated.external_margin_bps)}</b> · {data.calculated.unique_allocated_workers} profissionais alocados. Valores incompletos não são tratados como zero. Margem de contribuição, não lucro líquido.</p>
      <div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Cliente</th><th>Equipe / FTE</th><th>Fee</th><th>Custo equipe</th><th>Custos diretos</th><th>Contribuição</th><th>Margem</th></tr></thead><tbody>{rows.map(r=><tr key={r.client_id}><td>{data.companies.find(c=>c.client_id===r.client_id)?.name||r.client_id}{r.kind==="internal"?<small>Centro interno</small>:null}</td><td>{r.team_size} / {r.fte_bps==null?"—":(r.fte_bps/10000).toLocaleString("pt-BR")}</td><td>{money(r.fee_cents)}</td><td>{money(r.team_cost_cents)}</td><td>{money(r.direct_cost_cents)}</td><td>{money(r.contribution_cents)}</td><td>{pct(r.margin_bps)}</td></tr>)}</tbody></table></div>
      {rows.filter(r=>r.team.length).map(r=><details key={r.client_id}><summary>Equipe · {data.companies.find(c=>c.client_id===r.client_id)?.name||r.client_id}</summary>{r.team.map(w=><p key={w.user_id}>{data.workers.find(u=>u.user_id===w.user_id)?.name||w.user_id} · {pct(w.allocation_bps)} · {money(w.allocated_cost_cents)}</p>)}</details>)}
      </article></>:null}
    {data.writable?<button className="ds-button" type="button" disabled={busy} onClick={()=>{setDraft(structuredClone(data.snapshot));setEdit(v=>!v);}}>{edit?"Fechar cadastro financeiro":"Editar cadastro financeiro"}</button>:<p>Somente leitura. Revisões de competências anteriores com composição alterada ficam preservadas.</p>}
    {edit&&draft?<article className="dashboardSurface"><h3>Cadastro financeiro mensal</h3><p>Campos opcionais. Selecione apenas profissionais da equipe; clientes com acesso não são incluídos automaticamente.</p>
      <fieldset disabled={busy||error}><legend>Modelo gerencial da competência</legend><label className="ds-field">Modelo<select value={draft.management_model??""} onChange={e=>setDraft({...draft,management_model:(e.target.value||null) as ManagementModel|null})}><option value="">Não definido</option><option value="agency">Agência</option><option value="network">Rede de empresas</option></select></label><p>O modelo é registrado na revisão mensal; não altera competências anteriores. Para rede, configure todas as unidades como centros internos.</p></fieldset>
      <fieldset disabled={busy||error}><legend>Equipe</legend><label className="ds-field">Profissional<select value={worker} onChange={e=>setWorker(e.target.value)}><option value="">Selecionar</option>{data.workers.map(w=><option key={w.user_id} value={w.user_id}>{w.name}{w.active===false?" (histórico do mês)":""}</option>)}</select></label>
      {worker&&!selectedWorker?<button type="button" className="ds-button" onClick={()=>setWorkerRecord({user_id:worker,kind:"employee",remuneration_cents:null,total_cost_cents:null,allocations:[]})}>Incluir na equipe</button>:null}
      {selectedWorker?<><label className="ds-field">Vínculo<select value={selectedWorker.kind} onChange={e=>setWorkerRecord({...selectedWorker,kind:e.target.value as Worker["kind"]})}><option value="employee">Funcionário</option><option value="contractor">Prestador</option><option value="partner">Sócio</option><option value="other">Outro</option></select></label>
      <label className="ds-field">Setor de custo (competência)<input maxLength={60} value={selectedWorker.department??""} onChange={e=>setWorkerRecord({...selectedWorker,department:e.target.value||null})}/></label>
      <NumberField label="Remuneração mensal (R$)" value={selectedWorker.remuneration_cents} onChange={n=>setWorkerRecord({...selectedWorker,remuneration_cents:n})}/>
      <NumberField label="Custo mensal total (R$)" value={selectedWorker.total_cost_cents} onChange={n=>setWorkerRecord({...selectedWorker,total_cost_cents:n})}/>
      {data.companies.map(c=><NumberField key={c.client_id} label={"Alocação (%) · "+c.name} max={10000} value={selectedWorker.allocations.find(a=>a.client_id===c.client_id)?.basis_points??null} onChange={n=>setWorkerRecord({...selectedWorker,allocations:[...selectedWorker.allocations.filter(a=>a.client_id!==c.client_id),...(n?[{client_id:c.client_id,basis_points:n}]:[])]})}/>)}
      <p>Total alocado: {pct(selectedWorker.allocations.reduce((n,a)=>n+a.basis_points,0))}</p><button type="button" className="ds-button" onClick={()=>setWorkerRecord(null)}>Retirar da equipe desta competência</button></>:null}
      </fieldset><fieldset disabled={busy||error}><legend>Contrato / centro de custo</legend><label className="ds-field">Empresa<select value={company} onChange={e=>setCompany(e.target.value)}><option value="">Selecionar</option>{data.companies.map(c=><option key={c.client_id} value={c.client_id}>{c.name}{c.active===false?" (histórico do mês)":""}</option>)}</select></label>
      {company&&!selectedCompany?<button type="button" className="ds-button" onClick={()=>setCompanyRecord({client_id:company,kind:draft.management_model==="network"?"internal":"external",fee_cents:null,other_direct_cost_cents:null,target_margin_bps:null})}>Configurar empresa</button>:null}
      {selectedCompany?<><label className="ds-field">Classificação<select value={selectedCompany.kind} onChange={e=>setCompanyRecord({...selectedCompany,kind:e.target.value as Company["kind"],fee_cents:e.target.value==="internal"?null:selectedCompany.fee_cents,contracted_work_count:e.target.value==="internal"?null:selectedCompany.contracted_work_count,target_margin_bps:e.target.value==="internal"?null:selectedCompany.target_margin_bps,media_remuneration:e.target.value==="internal"?null:selectedCompany.media_remuneration,media_rate_bps:e.target.value==="internal"?null:selectedCompany.media_rate_bps,media_base_cents:e.target.value==="internal"?null:selectedCompany.media_base_cents})}><option value="external" disabled={draft.management_model==="network"}>Contrato externo</option><option value="internal">Centro de custo interno</option></select></label>
      {selectedCompany.kind==="external"?<><NumberField label="Fee mensal (R$)" value={selectedCompany.fee_cents} onChange={n=>setCompanyRecord({...selectedCompany,fee_cents:n})}/><label className="ds-field">Trabalhos contratados por mês (opcional)<input type="number" min={0} max={1000000} step={1} value={selectedCompany.contracted_work_count??""} onChange={e=>{const v=e.target.value;const n=Number(v);if(!v||(Number.isSafeInteger(n)&&n>=0&&n<=1000000))setCompanyRecord({...selectedCompany,contracted_work_count:v?n:null});}}/></label><label className="ds-field">Remuneração sobre mídia<select value={selectedCompany.media_remuneration??""} onChange={e=>setCompanyRecord({...selectedCompany,media_remuneration:(e.target.value||null) as Company["media_remuneration"],media_rate_bps:e.target.value==="percentage"?selectedCompany.media_rate_bps:null,media_base_cents:e.target.value==="percentage"?selectedCompany.media_base_cents:null})}><option value="">Não informado</option><option value="none">Sem remuneração adicional</option><option value="included">Incluída no fee</option><option value="percentage">Percentual adicional sobre a base contratual</option></select></label>
      {selectedCompany.media_remuneration==="percentage"?<><NumberField label="Percentual de remuneração (%)" max={10000} value={selectedCompany.media_rate_bps} onChange={n=>setCompanyRecord({...selectedCompany,media_rate_bps:n})}/><NumberField label="Base contratual de cálculo no mês (R$)" value={selectedCompany.media_base_cents} onChange={n=>setCompanyRecord({...selectedCompany,media_base_cents:n})}/></>:null}
      <NumberField label="Margem desejada (%)" max={10000} value={selectedCompany.target_margin_bps} onChange={n=>setCompanyRecord({...selectedCompany,target_margin_bps:n})}/></>:null}
      {selectedCompany.kind==="internal"?<label className="ds-field">Trabalhos planejados no mês (opcional)<input type="number" min={0} max={1000000} step={1} value={selectedCompany.planned_work_count??""} onChange={e=>{const v=e.target.value;const n=Number(v);if(!v||(Number.isSafeInteger(n)&&n>=0&&n<=1000000))setCompanyRecord({...selectedCompany,planned_work_count:v?n:null});}}/></label>:null}
      <NumberField label="Investimento em mídia informado (R$)" value={selectedCompany.media_spend_cents} onChange={n=>setCompanyRecord({...selectedCompany,media_spend_cents:n})}/>
      {selectedCompany.other_direct_cost_items==null?<><NumberField label="Outros custos diretos, sem verba de mídia (R$)" value={selectedCompany.other_direct_cost_cents} onChange={n=>setCompanyRecord({...selectedCompany,other_direct_cost_cents:n})}/>
      <button type="button" className="ds-button" onClick={()=>{const items=selectedCompany.other_direct_cost_cents!=null&&selectedCompany.other_direct_cost_cents>0?[{category:"Não discriminado",description:"Saldo anteriormente informado",amount_cents:selectedCompany.other_direct_cost_cents}]:selectedCompany.other_direct_cost_cents==null?[{category:"",description:"",amount_cents:0}]:[];setCompanyRecord({...selectedCompany,other_direct_cost_items:items,other_direct_cost_cents:items.reduce((n,i)=>n+i.amount_cents,0)});}}>Discriminar despesas</button></>:<DirectCosts items={selectedCompany.other_direct_cost_items} onChange={items=>setCompanyRecord({...selectedCompany,other_direct_cost_items:items,other_direct_cost_cents:items.reduce((n,i)=>n+i.amount_cents,0)})} onSummary={()=>setCompanyRecord({...selectedCompany,other_direct_cost_items:null})}/>}</>:null}</fieldset>
      <label><input type="checkbox" checked={draft.roster_reviewed} disabled={busy} onChange={e=>setDraft({...draft,roster_reviewed:e.target.checked})}/> Revisei a composição da equipe e suas alocações nesta competência</label>
      {invalid?<p role="alert">Confira o modelo gerencial, a classificação das empresas, os custos e as alocações: o total não pode exceder 100%.</p>:null}
      <button type="button" className="ds-button is-primary" disabled={busy||invalid||error} onClick={()=>void persist()}>Salvar revisão mensal</button>
    </article>:null}
  </section>;
}

function DirectCosts({items,onChange,onSummary}:{items:DirectCostItem[];onChange:(items:DirectCostItem[])=>void;onSummary:()=>void}){
  function update(index:number,patch:Partial<DirectCostItem>){onChange(items.map((i,j)=>j===index?{...i,...patch}:i));}
  return <section aria-label="Despesas discriminadas"><h4>Outros custos diretos</h4><p>Não inclua a verba de mídia nem o custo da equipe novamente. O total é calculado pelos lançamentos.</p>
  {items.map((i,j)=><div key={j} className="orgExpenseEntry"><label className="ds-field">Categoria<input maxLength={60} value={i.category} onChange={e=>update(j,{category:e.target.value})}/></label><label className="ds-field">Descrição<input maxLength={160} value={i.description} onChange={e=>update(j,{description:e.target.value})}/></label><NumberField label="Valor (R$)" value={i.amount_cents} onChange={n=>{if(n!=null)update(j,{amount_cents:n});}}/><button type="button" className="ds-button" onClick={()=>onChange(items.filter((_,k)=>k!==j))}>Remover despesa</button></div>)}
  <p><strong>Total: {money(items.reduce((n,i)=>n+i.amount_cents,0))}</strong></p><button type="button" className="ds-button" disabled={items.length>=100} onClick={()=>onChange([...items,{category:"",description:"",amount_cents:0}])}>Adicionar despesa</button> <button type="button" className="ds-button" onClick={onSummary}>Voltar ao valor agregado</button></section>;
}

export function OrganizationFinanceCadastro({org,userId,revision}:{org:string;userId:string;revision:number}){
  const [month,setMonth]=useState(()=>{
    const p=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",timeZone:"America/Sao_Paulo"}).formatToParts(new Date());
    return p.find(x=>x.type==="year")!.value+"-"+p.find(x=>x.type==="month")!.value+"-01";
  });
  return <OrganizationFinance key={userId+":"+org+":"+month+":"+revision} org={org} userId={userId} month={month} mode="cadastro" onMonthChange={setMonth}/>;
}
