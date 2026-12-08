import { useEffect, useRef, useState } from "react";
import { Sparkles, Clock, FileText, RefreshCw } from "lucide-react";
import "./MuseCampaignAnalysis.css";
import { getPlan, type PlanVsActual } from "../../app/media";
import { getActiveClientId } from "../../app/activeClient";
import {
  decideMediaRecommendation, getMediaDecisionHistory, getMediaIntelligence, requestMediaIntelligence,
  type MediaIntelligence, type MediaRecommendation,
} from "../../app/api";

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
  const [days, setDays] = useState(30);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [intelligence, setIntelligence] = useState<MediaIntelligence | null>(null);
  const request = useRef<AbortController | null>(null);
  const history = intelligence?.reports ?? [];
  const result = history[0]?.result;
  const google = result?.snapshot?.sources?.google_ads;
  const meta = result?.snapshot?.sources?.meta;
  const busy = submitting || intelligence?.status === "queued" || intelligence?.status === "running";

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let initial = true;
    async function load() {
      let refreshInterval = 60_000;
      try {
        let response = await getMediaIntelligence(clientId, controller.signal);
        if (controller.signal.aborted || getActiveClientId() !== clientId) return;
        if (initial && !response.reports.length && response.status === "idle") {
          response = await requestMediaIntelligence(clientId, 30, false, controller.signal);
        }
        if (controller.signal.aborted || getActiveClientId() !== clientId) return;
        if (initial && response.reports[0]) setDays(response.reports[0].days);
        initial = false;
        setIntelligence(response);
        if (response.status === "queued" || response.status === "running") refreshInterval = 15_000;
        setError("");
      } catch {
        if (!controller.signal.aborted) setError("Não foi possível consultar a inteligência.");
      }
      if (!controller.signal.aborted) timer = setTimeout(load, refreshInterval);
    }
    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
      request.current?.abort();
    };
  }, [clientId]);

  async function run() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setSubmitting(true);
    setError("");
    try {
      const response = await requestMediaIntelligence(clientId, days, true, controller.signal);
      if (!controller.signal.aborted && getActiveClientId() === clientId) setIntelligence(response);
    } catch (cause) {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "Não foi possível solicitar nova análise.");
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setSubmitting(false);
    }
  }
  const [decisionMessage, setDecisionMessage] = useState("");
  const [pendingDecision, setPendingDecision] = useState<string | null>(null);
  const [budget, setBudget] = useState<Record<string, string>>({});
  const [events, setEvents] = useState<Record<string, Awaited<ReturnType<typeof getMediaDecisionHistory>>["events"]>>({});
  const approvalLock = useRef(false);

  async function act(item: MediaRecommendation, decision: "approve" | "dismiss" | "reconcile") {
    if (approvalLock.current || getActiveClientId() !== clientId) return;
    const value = budget[item.id] ?? String(item.proposal.proposed_daily_budget ?? "");
    const amount = decision === "approve" && item.proposal.operation === "reduce_budget" ? Number(value) : undefined;
    if (amount !== undefined && (!Number.isFinite(amount) || amount <= 0)) {
      setDecisionMessage("Informe um orçamento diário válido.");
      return;
    }
    const operation = amount === undefined ? "pausar a campanha" : `reduzir o orçamento diário para R$ ${amount.toFixed(2)}`;
    const message = decision === "dismiss" ? "Dispensar esta recomendação?"
      : decision === "reconcile" ? "Consultar a Meta para confirmar o estado atual?"
      : `Confirma ${operation} “${item.proposal.campaign_name || item.campaign_id}” na Meta?`;
    if (!window.confirm(message)) return;
    approvalLock.current = true;
    setPendingDecision(item.id);
    setDecisionMessage("");
    try {
      const response = await decideMediaRecommendation(clientId, item.id, decision, amount);
      if (getActiveClientId() !== clientId) return;
      setIntelligence(old => old && ({
        ...old, recommendations: old.recommendations.map(row => row.id === item.id ? {...row, status: response.status} : row),
      }));
      setDecisionMessage(`Decisão registrada. Situação ${response.status}.`);
    } catch {
      setDecisionMessage("Não foi possível confirmar a decisão. Consulte o histórico antes de tentar novamente.");
    } finally {
      approvalLock.current = false;
      setPendingDecision(null);
    }
  }

  async function loadHistory(id: string) {
    try {
      const response = await getMediaDecisionHistory(clientId, id);
      if (getActiveClientId() === clientId) setEvents(old => ({...old, [id]: response.events}));
    } catch {
      setDecisionMessage("Não foi possível consultar o histórico da recomendação.");
    }
  }
  const activeCount = result?.campaigns.filter(row => typeof row === "object" && row !== null && "status" in row && row.status === "ACTIVE").length ?? 0;
  return <section className="ds-section muse-panel">
    <div className="muse-header">
      <div className="muse-heading"><span className="muse-symbol"><Sparkles size={22}/></span><div>
        <span className="muse-eyebrow">INTELIGÊNCIA DE MÍDIA</span>
        <h2 className="ds-sectionTitle">Análise de campanhas</h2>
        <p className="ds-caption">Gestão das campanhas ativas com aprendizado do histórico.</p>
      </div></div>
      <span className="muse-readonly">{onManage ? "Execução com aprovação" : "Somente leitura"}</span>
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
    {history[0] ? <p className="ds-caption">Última análise {new Date(history[0].at).toLocaleString("pt-BR")}</p> : null}
    {intelligence?.next_update ? <p className="ds-caption">Próxima atualização prevista {new Date(intelligence.next_update).toLocaleString("pt-BR")}</p> : null}
    {intelligence?.failure ? <p role="status" className="ds-caption">A última tentativa encontrou uma limitação. {intelligence.status === "queued" ? "Nova tentativa agendada." : ""}</p> : null}
    {error ? <p role="alert" className="studioError">{error}</p> : null}
    {busy ? <p role="status" className="muse-empty">Atualizando inteligência… A última análise permanece disponível.</p> : null}
    {intelligence?.history.length ? <details className="muse-diagnostic">
      <summary>Decisões recentes</summary>
      {intelligence.history.map(event => <p key={event.id}>
        {new Date(event.created_at).toLocaleString("pt-BR")} · {event.status}
      </p>)}
    </details> : null}
    {result ? <div aria-live="polite">
      <div className="muse-result-header"><FileText size={20}/><div><strong>Relatório de inteligência</strong><p className="ds-caption">{result.date_range?.since} a {result.date_range?.until} · {result.campaigns.length} {result.campaigns.length === 1 ? "campanha" : "campanhas"}</p></div></div>
      {result.snapshot?.source?.read_at ? <p className="ds-caption">Dados Meta consultados em {new Date(result.snapshot.source.read_at).toLocaleString("pt-BR")}. Janelas disponíveis {result.snapshot.source.available_windows?.join(", ")} dias.</p> : null}
      {meta?.native_recommendations?.length ? <details className="muse-diagnostic">
        <summary>Recomendações oficiais da Meta</summary>
        {meta.native_recommendations.map((item, index) => <p key={item.id ?? index}>
          {item.title || item.recommendation_name || item.name || item.recommendation_type || item.id}
          {item.campaign_id ? ` · Campanha ${item.campaign_id}` : ""}
        </p>)}
      </details> : null}
      {google ? <p className="ds-caption">Google Ads {google.through ? `com dados até ${google.through}` : "sem dados para o período"}.</p> : null}
      {google?.native_recommendations?.length ? <details className="muse-diagnostic">
        <summary>Recomendações oficiais do Google Ads</summary>
        {google.native_recommendations.map(item => <p key={item.id}>
          {item.type}{item.campaign ? ` · Campanha ${item.campaign.split("/").at(-1)}` : ""}
        </p>)}
      </details> : null}
      <p className="ds-caption">{result.providers ? result.providers.join(" + ") || "IA indisponível" : "Muse"}{result.partial ? " · Relatório parcial." : ""}</p>
      <div className="muse-plan-context"><strong>{activeCount} campanhas ativas · {(result.campaigns.length - activeCount)} referências históricas</strong><p>As recomendações operacionais são direcionadas às campanhas ativas. O histórico orienta novos testes.</p></div>
      
      {decisionMessage ? <p role="status">{decisionMessage}</p> : null}
      {intelligence?.recommendations.length ? <div className="muse-recommendations">
        <h3>Prioridades das campanhas ativas</h3>
        {intelligence.recommendations.map((item, index) => {
          const proposal = item.proposal;
          return <div className="muse-recommendation" key={item.id}>
            <small>Prioridade {proposal.priority ?? index + 1} · {item.platform === "google_ads" ? "Google Ads" : "Meta Ads"} · {item.status}</small>
            <strong>{proposal.campaign_name || item.campaign_id}</strong>
            {proposal.problem ? <p>{proposal.problem}</p> : null}
            <p>{proposal.action}</p>
            <p>{proposal.reason}</p>
            <p>Risco {proposal.risk}</p>
            {proposal.expected_impact ? <p>Impacto esperado {proposal.expected_impact}</p> : null}
            {proposal.operation === "reduce_budget" ? <label>
              Orçamento diário atual R$ {proposal.current_daily_budget?.toFixed(2)}. Proposta em reais
              <input type="number" min="0.01" step="0.01"
                disabled={!onManage || item.status !== "pendente" || pendingDecision !== null}
                value={budget[item.id] ?? proposal.proposed_daily_budget ?? ""}
                onChange={event => setBudget(old => ({...old, [item.id]: event.target.value}))}/>
            </label> : proposal.operation === "pause" ? <p>Campanha ativa → pausada</p> : null}
            {onManage && item.status === "pendente" ? <div>
              {proposal.operation !== "review" ? <button className="ds-button" disabled={pendingDecision !== null}
                onClick={() => void act(item, "approve")}>Aprovar ajuste</button> : null}
              <button className="ds-button" disabled={pendingDecision !== null}
                onClick={() => void act(item, "dismiss")}>Dispensar</button>
            </div> : null}
            {onManage && item.status === "incerta" ? <button className="ds-button" disabled={pendingDecision !== null}
              onClick={() => void act(item, "reconcile")}>Consultar resultado na Meta</button> : null}
            {proposal.evidence ? <details><summary>Evidências da campanha</summary>
              <dl>{Object.entries(proposal.evidence).filter(([, value]) => value != null).map(([key, value]) =>
                <div key={key}><dt>{key}</dt><dd>{value?.toLocaleString("pt-BR")}</dd></div>)}</dl>
            </details> : null}
            <details onToggle={event => { if (event.currentTarget.open) void loadHistory(item.id); }}>
              <summary>Histórico de decisões</summary>
              {events[item.id]?.length ? events[item.id].map(event => <p key={event.id}>
                {new Date(event.created_at).toLocaleString("pt-BR")} · {event.status}
              </p>) : <p>Nenhum evento registrado.</p>}
            </details>
            {onManage && item.platform === "meta" ? <button type="button" className="ds-button" onClick={() => onManage(item.campaign_id)}>Abrir campanha</button> : null}
          </div>;
        })}
      </div> : null}
      {intelligence?.evaluations.length ? <details className="muse-diagnostic">
        <summary>Otimizações em acompanhamento</summary>
        {intelligence.evaluations.map(item => <p key={item.recommendation_id + item.days}>
          {item.days * 24} h · {item.evaluation?.classification ?? `prevista para ${new Date(item.due_at).toLocaleString("pt-BR")}`}
        </p>)}
      </details> : null}
      <details className="muse-diagnostic"><summary>Diagnóstico completo e evidências</summary><AnalysisText value={result.analysis}/></details>
      <details className="muse-diagnostic"><summary>Histórico de análises ({history.length})</summary>{history.map((entry, i) => <details key={entry.at + i}><summary>{new Date(entry.at).toLocaleString("pt-BR")} · {entry.days} dias</summary><AnalysisText value={entry.result.analysis}/></details>)}</details>
      {!intelligence?.recommendations.length ? <p className="ds-caption">Nenhuma recomendação operacional validada para campanhas ativas neste relatório.</p> : null}
      {onManage ? <button type="button" className="ds-button is-primary" onClick={() => onManage()}>Gerenciar campanhas no MugôVerso</button> : null}
      <p className="ds-caption muse-note">Análise gerada por IA. Revise as recomendações antes de alterar campanhas.</p>
    </div> : !busy && !error ? <div className="muse-empty">A primeira análise aparece aqui quando o processamento terminar.</div> : null}
  </section>;
}
