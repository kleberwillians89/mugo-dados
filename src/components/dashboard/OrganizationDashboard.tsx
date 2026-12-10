import { useEffect, useState } from "react";
import { readOrganizationDashboard, type OrganizationDashboard as Snapshot, type PortfolioMetrics } from "../../app/organizations";
import "../../styles/clientExecutive.css";

const labels:Record<keyof PortfolioMetrics,string>={open:"Abertas",progress:"Em andamento",approval:"Em aprovação",late:"Atrasadas",delivered:"Concluídas no mês",approved:"Aprovações no mês",changes:"Ajustes no mês"};
const fmt=(value:number)=>value.toLocaleString("pt-BR");
function monthNow(){const parts=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",timeZone:"America/Sao_Paulo"}).formatToParts(new Date());return parts.find(p=>p.type==="year")!.value+"-"+parts.find(p=>p.type==="month")!.value;}

/** Only counts; never changes the operational tenant. */
export default function OrganizationDashboard({org,userId,revision,operationalClientIds=[],onOpenCompany}:{org:string;userId:string;revision:number;operationalClientIds?:string[];onOpenCompany?:(id:string)=>void}){
  const [month,setMonth]=useState(monthNow);
  const [state,setState]=useState<{snapshot:Snapshot;userId:string;revision:number}|null>(null);
  const [error,setError]=useState(false);
  const [selected,setSelected]=useState<string|null>(null);
  useEffect(()=>{
    let alive=true;const abort=new AbortController();
    setState(null);setError(false);setSelected(null);
    readOrganizationDashboard(userId,org,month,abort.signal).then(snapshot=>{if(alive)setState({snapshot,userId,revision});}).catch(()=>{if(alive)setError(true);});
    return()=>{alive=false;abort.abort();};
  },[org,userId,month,revision]);
  const result=state?.userId===userId&&state.revision===revision&&state.snapshot.organization_id===org&&state.snapshot.month===month?state.snapshot:null;
  const rows=result?.clients||[];
  const active=rows.filter(c=>c.metrics!==null);
  const sum=(key:keyof PortfolioMetrics)=>active.reduce((n,c)=>n+(c.metrics?.[key]??0),0);
  const max=Math.max(1,...(result?.history.flatMap(h=>[h.approved,h.internal_changes,h.client_changes])||[]));
  const detail=rows.find(c=>c.client_id===selected);
  return <div className="clientExecutive">
    <div className="usersToolbar"><label className="ds-field">Mês dos resultados<input type="month" value={month} min="2000-01" max="2100-12" onChange={e=>{if(e.target.value)setMonth(e.target.value);}}/></label><small>Indicadores de fluxo: posição atual. Resultados: mês selecionado.</small></div>
    {error?<p role="alert" className="dashboardLoadError">Não foi possível consultar o Dashboard da carteira. Atualize para tentar novamente.</p>:!result?<p role="status">Carregando Dashboard…</p>:<>
      <section className="dashboardSection" aria-label="Visão consolidada"><header><div><span>01 / CARTEIRA</span><h2>Visão consolidada</h2></div><small>{active.length} de {rows.length} empresas ativas · posição em {result.as_of.split("-").reverse().join("/")}</small></header>
        <div className="dashboardMetrics">
          {(["open","progress","approval","late","delivered"] as const).map(key=><article className="dashboardMetric" style={{cursor:"default"}} key={key}><span>{labels[key]}</span><strong>{fmt(sum(key))}</strong><small>{key==="delivered"?"Tarefas concluídas no mês":"Tarefas registradas · posição atual"}</small></article>)}
        </div>
      </section>
      <section className="dashboardSection" aria-label="Resultados por empresa"><header><div><span>02 / UNIDADES</span><h2>Resultados por empresa</h2></div><small>Somente empresas da carteira</small></header>
        <article className="dashboardSurface"><div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Empresa</th>{(["open","approval","late","delivered","approved","changes"] as const).map(k=><th key={k}>{labels[k]}</th>)}</tr></thead><tbody>
          {rows.map(c=><tr key={c.client_id}><td><button type="button" className="ds-link" disabled={!c.metrics} aria-pressed={selected===c.client_id} onClick={()=>setSelected(old=>old===c.client_id?null:c.client_id)}>{c.name}</button>{c.metrics===null?<small>Não ativa</small>:null}</td>{(["open","approval","late","delivered","approved","changes"] as const).map(k=><td key={k}>{c.metrics?fmt(c.metrics[k]):"—"}</td>)}</tr>)}
        </tbody></table></div>{!rows.length?<p>Nenhuma empresa vinculada.</p>:null}</article>
        {detail?.metrics?<article className="dashboardSurface"><div className="dashboardCardTitle"><h3>{detail.name}</h3><small>Detalhe gerencial · somente leitura</small></div><ul className="dashboardStages">{(["open","progress","approval","late","delivered","changes"] as const).map(k=><li key={k}><span>{labels[k]}</span><strong>{fmt(detail.metrics![k])}</strong></li>)}</ul>{onOpenCompany&&operationalClientIds.includes(detail.client_id)?<button type="button" className="ds-button" onClick={()=>onOpenCompany(detail.client_id)}>Acessar Dashboard da empresa</button>:null}</article>:null}
      </section>
      <section className="dashboardSection" aria-label="Histórico de aprovações"><header><div><span>03 / RESULTADOS</span><h2>Aprovados × alterações</h2></div><small>Seis meses até o período selecionado</small></header>
        <article className="dashboardSurface"><div className="dashboardChart" role="img" aria-label="Eventos registrados de aprovação e ajustes por mês">
          {result.history.map(h=><div className="dashboardChartGroup" key={h.month}><div>{(["approved","internal_changes","client_changes"] as const).map((k,i)=><i key={k} className={["is-approved","is-internal","is-client"][i]} style={{height:(h[k]/max*100)+"%",minHeight:h[k]?2:0}} title={h.month+": "+h[k]+" "+["aprovações","ajustes internos","ajustes do cliente"][i]}/>)}</div><span>{h.month.slice(5)}/{h.month.slice(2,4)}</span></div>)}
        </div><div className="dashboardLegend"><span className="is-approved">Aprovados</span><span className="is-internal">Alterações internas</span><span className="is-client">Alterações do cliente</span></div><p>Contagem de eventos registrados em tarefas e no calendário, não de peças únicas. Não inclui métricas comerciais, fontes externas ou estimativas de IA.</p></article>
      </section>
    </>}
  </div>;
}
