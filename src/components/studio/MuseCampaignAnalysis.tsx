import { useEffect, useRef, useState } from "react";
import { Sparkles, Clock, FileText, RefreshCw } from "lucide-react";
import "./MuseCampaignAnalysis.css";
import { getPlan, type PlanVsActual } from "../../app/media";
import { getActiveClientId } from "../../app/activeClient";
import { analyzeMetaMuse } from "../../app/api";
import { approveMetaReduction, approveMetaPause } from "../../app/metaAds";

function inlineText(value: string) {
  return value.split(/(\*\*[^*]+\*\*)/g).map((part, i) => part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong> : part);
}

function AnalysisText({ value }: { value: string }) {
  return <div className="muse-report">{value.split(/\n\s*\n/).filter(block => block.trim()).map((block, i) => <div className="muse-report-block" key={i}>{block.split("\n").filter(line => line.trim()).map((line, j) => {
    const clean = line.trim();
    if (/^#{1,6}\s/.test(clean) || /^\*\*[^*]+\*\*:?$/.test(clean)) return <h3 key={j}>{inlineText(clean.replace(/^#{1,6}\s+/, ""))}</h3>;
    if (/^[-*•]\s/.test(clean)) return <div className="muse-bullet" key={j}>{inlineText(clean.slice(2))}</div>;
    return <p key={j}>{inlineText(clean)}</p>;
  })}</div>)}</div>;
}

type Report = Awaited<ReturnType<typeof analyzeMetaMuse>>;
const reports = new Map<string, { result: Report; at: string; days: number }[]>();

export default function MuseCampaignAnalysis({ clientId, onManage }: { clientId: string; onManage?: (campaignId?: string) => void }) {
  const [plan, setPlan] = useState<PlanVsActual | null>(null);
  const [planError, setPlanError] = useState(false);
  useEffect(() => {
    let active = true;
    const now = new Date();
    const month = `${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,"0")}`;
    setPlan(null); setPlanError(false);
    getPlan(month).then(value => { if (active && getActiveClientId() === clientId) setPlan(value); })
      .catch(() => { if (active) setPlanError(true); });
    return () => { active = false; };
  }, [clientId]);
  const [days, setDays] = useState(() => reports.get(clientId)?.[0]?.days ?? 30);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [history, setHistory] = useState(() => reports.get(clientId) ?? []);
  const [result, setResult] = useState<Report | null>(() => reports.get(clientId)?.[0]?.result ?? null);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  async function run() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true); setError("");
    try {
      const response = await analyzeMetaMuse(clientId, days, controller.signal);
      if (!controller.signal.aborted && getActiveClientId() === clientId) {
        const next = [{ result: response, at: new Date().toISOString(), days }, ...(reports.get(clientId) ?? [])].slice(0, 5);
        reports.set(clientId, next); setHistory(next); setResult(response);
      }
    } catch (cause) {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "Não foi possível analisar.");
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  const [approval, setApproval] = useState<Record<string, string>>({});
  const approvalLock = useRef(false);
  async function approve(campaignId: string, current: number, proposed: number) {
    if (approvalLock.current || getActiveClientId() !== clientId) return;
    if (!window.confirm(`Confirma reduzir a verba diária de R$ ${current.toFixed(2)} para R$ ${proposed.toFixed(2)} na Meta?`)) return;
    approvalLock.current = true;
    setApproval(old => ({...old, [campaignId]: "Executando…"}));
    try {
      const response = await approveMetaReduction(clientId, campaignId, current, proposed);
      setApproval(old => ({...old, [campaignId]: response.meta_confirmed ? "Alteração confirmada pela Meta." : "Confira o orçamento na Meta."}));
    } catch {
      setApproval(old => ({...old, [campaignId]: "Não foi possível confirmar. Confira a Meta e atualize a análise antes de tentar novamente."}));
    } finally { approvalLock.current = false; }
  }
  async function pause(campaignId: string, name: string) {
    if (approvalLock.current || getActiveClientId() !== clientId) return;
    if (!window.confirm(`Confirma pausar a campanha inteira "${name}" na Meta?`)) return;
    approvalLock.current = true;
    setApproval(old => ({...old, [campaignId]: "Executando…"}));
    try {
      const response = await approveMetaPause(clientId, campaignId);
      setApproval(old => ({...old, [campaignId]: response.meta_confirmed ? "Pausa confirmada pela Meta." : "Confira o status na Meta."}));
    } catch {
      setApproval(old => ({...old, [campaignId]: "Não foi possível confirmar. Confira a Meta e atualize a análise."}));
    } finally { approvalLock.current = false; }
  }
  const activeCount = result?.campaigns.filter(row => typeof row === "object" && row !== null && "status" in row && row.status === "ACTIVE").length ?? 0;
  return <section className="ds-section muse-panel">
    <div className="muse-header">
      <div className="muse-heading"><span className="muse-symbol"><Sparkles size={22}/></span><div>
        <span className="muse-eyebrow">INTELIGÊNCIA DE MÍDIA · META + MUGÔ IA</span>
        <h2 className="ds-sectionTitle">Análise de campanhas</h2>
        <p className="ds-caption">Gestão das campanhas ativas com aprendizado do histórico.</p>
      </div></div>
      <span className="muse-readonly">Somente leitura</span>
    </div>
    <div className="muse-plan-context">
      <strong>Orçamento do mês</strong>
      {plan?.plan?.status === "aprovado" ? <><p>{plan.plan.budget.toLocaleString("pt-BR", {style:"currency",currency:"BRL"})} · Plano aprovado</p>
        {plan.channels.map(channel => <p key={channel.channel}>{channel.label}: realizado {channel.spent.toLocaleString("pt-BR",{style:"currency",currency:"BRL"})} / planejado {channel.planned_spend == null ? "—" : channel.planned_spend.toLocaleString("pt-BR",{style:"currency",currency:"BRL"})}</p>)}</> : <p>{planError ? "Não foi possível consultar o planejamento." : plan ? "Nenhum plano aprovado neste mês." : "Consultando planejamento…"}</p>}
      <small>Referência para revisão humana; ainda não é um limite automático de execução.</small>
    </div>
    <div className="muse-toolbar">
      <label><Clock size={16}/> Período <select value={days} disabled={busy} onChange={e => { setDays(Number(e.target.value)); setError(""); }}>
        <option value={7}>7 dias</option><option value={30}>30 dias</option><option value={90}>90 dias</option>
      </select></label>
      <button type="button" className="ds-button is-primary muse-action" disabled={busy} onClick={() => void run()}>{busy ? <RefreshCw size={16} className="muse-spin"/> : <Sparkles size={16}/>} {busy ? "Analisando…" : result ? "Atualizar análise" : "Analisar campanhas com IA"}</button>
    </div>
    {error ? <p role="alert" className="studioError">{error}</p> : null}
    {busy ? <p role="status" className="muse-empty">Atualizando inteligência… A última análise permanece disponível.</p> : null}
    {result ? <div aria-live="polite">
      <div className="muse-result-header"><FileText size={20}/><div><strong>Relatório de inteligência</strong><p className="ds-caption">{result.date_range?.since} a {result.date_range?.until} · {result.campaigns.length} {result.campaigns.length === 1 ? "campanha" : "campanhas"}</p></div></div>
      <p className="ds-caption">{result.providers ? result.providers.join(" + ") || "IA indisponível" : "Muse"}{result.partial ? " · Relatório parcial." : ""}</p>
      <div className="muse-plan-context"><strong>{activeCount} campanhas ativas · {(result.campaigns.length - activeCount)} referências históricas</strong><p>As recomendações operacionais são direcionadas às campanhas ativas. O histórico orienta novos testes.</p></div>
      <div className="muse-summary"><h3>Diagnóstico da gestão</h3><AnalysisText value={result.analysis.split(/\n##\s+(?:Evidências|Próximas ações|Limitações)/i)[0]}/></div>
      {result.recommendations?.length ? <div className="muse-recommendations"><h3>Prioridades das campanhas ativas</h3>{result.recommendations.map((item,i) => <div className="muse-recommendation" key={`${item.campaign_id}-${i}`}><small>Prioridade {i+1} · Meta Ads</small><strong>{item.campaign_name || item.campaign_id}</strong><p>{item.action}</p>{item.operation === "reduce_budget" && typeof item.current_daily_budget === "number" && typeof item.proposed_daily_budget === "number" ? <div className="muse-plan-context"><strong>Proposta de redução diária</strong><p>{item.current_daily_budget.toLocaleString("pt-BR",{style:"currency",currency:"BRL"})} → {item.proposed_daily_budget.toLocaleString("pt-BR",{style:"currency",currency:"BRL"})}</p>{onManage && !approval[item.campaign_id] ? <button type="button" className="ds-button" onClick={() => void approve(item.campaign_id, item.current_daily_budget!, item.proposed_daily_budget!)}>Aprovar redução na Meta</button> : null}{approval[item.campaign_id] ? <p role="status">{approval[item.campaign_id]}</p> : null}</div> : item.operation === "pause" ? <div><p><strong>Proposta: pausar campanha inteira</strong></p>{onManage && !approval[item.campaign_id] ? <button type="button" className="ds-button" onClick={() => void pause(item.campaign_id, item.campaign_name || item.campaign_id)}>Aprovar pausa na Meta</button> : null}{approval[item.campaign_id] ? <p role="status">{approval[item.campaign_id]}</p> : null}</div> : null}<p><strong>Justificativa:</strong> {item.reason}</p><p><strong>Risco:</strong> {item.risk}</p><small>Alterações exigem confirmação do gestor.</small>{onManage ? <button type="button" className="ds-button" onClick={() => onManage(item.campaign_id)}>Revisar verba e criativos desta campanha</button> : null}</div>)}</div> : null}
      <details className="muse-diagnostic"><summary>Relatório completo e evidências</summary><AnalysisText value={result.analysis}/></details>
      <details className="muse-diagnostic"><summary>Histórico desta sessão ({history.length})</summary>{history.map((entry, i) => <details key={entry.at + i}><summary>{new Date(entry.at).toLocaleString("pt-BR")} · {entry.days} dias</summary><AnalysisText value={entry.result.analysis}/></details>)}</details>
      {!result.recommendations?.length ? <p className="ds-caption">Nenhuma recomendação operacional validada para campanhas ativas neste relatório.</p> : null}
      {onManage ? <button type="button" className="ds-button is-primary" onClick={() => onManage()}>Revisar campanhas no Meta Ads</button> : null}
      <p className="ds-caption muse-note">Análise gerada por IA. Revise as recomendações antes de alterar campanhas.</p>
    </div> : !busy && !error ? <div className="muse-empty">Selecione o período e gere uma análise das suas campanhas Meta.</div> : null}
  </section>;
}
