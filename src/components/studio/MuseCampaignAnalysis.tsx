import { useEffect, useRef, useState } from "react";
import { Sparkles, Clock, FileText, RefreshCw } from "lucide-react";
import "./MuseCampaignAnalysis.css";
import Drawer from "../Drawer";
import GoogleCampaignQuickActions from "./GoogleCampaignQuickActions";
import { getActiveClientId } from "../../app/activeClient";
import {
  decideMediaRecommendation, getMediaDecisionHistory, getMediaIntelligence, requestMediaIntelligence,
  type MediaIntelligence, type MediaRecommendation,
} from "../../app/api";

const failureMessages: Record<string, string> = {
  AI_UNAVAILABLE: "A última tentativa não recebeu resposta da IA.",
  ANALYSIS_HTTP_404: "A análise não encontrou campanhas com dados para o período selecionado.",
  ANALYSIS_TIMEOUT: "A última análise excedeu o tempo de processamento.",
  PARTIAL_ANALYSIS: "A última tentativa gerou uma análise parcial.",
};

function formatGoalValue(metric: "roas" | "cpc", value: number | null) {
  if (value === null) return "sem dado comparável";
  return metric === "roas" ? `${value.toLocaleString("pt-BR", {maximumFractionDigits: 2})}×`
    : value.toLocaleString("pt-BR", {style: "currency", currency: "BRL"});
}

const evidenceLabels: Record<string, string> = {
  spend: "Investimento", investido: "Investimento", cpc: "Custo por clique", link_cpc: "Custo por clique no link",
  cpm: "Custo por mil impressões", ctr: "Taxa de cliques", ctr_pct: "Taxa de cliques", roas: "ROAS",
  leads: "Leads", reach: "Alcance", clicks: "Cliques", cliques: "Cliques", revenue: "Receita atribuída",
  frequency: "Frequência", purchases: "Compras", thruplays: "ThruPlays", impressions: "Impressões",
  impressoes: "Impressões", link_clicks: "Cliques no link", video_plays: "Reproduções de vídeo",
  video_views: "Visualizações de vídeo", cost_per_purchase: "Custo por compra", cost_per_thruplay: "Custo por ThruPlay",
  conversoes: "Conversões", valor_de_conversoes: "Valor das conversões",
};

function CampaignSignals({ item }: { item: MediaRecommendation }) {
  const evidence = item.proposal.evidence ?? {};
  const stages = [
    { label: "Entrega", value: item.platform === "google_ads" ? evidence.impressoes : evidence.impressions, unit: "impressões" },
    { label: "Cliques", value: item.platform === "google_ads" ? evidence.cliques : evidence.clicks },
    { label: "Sessões", value: null },
    { label: "Compras", value: item.platform === "meta" && (evidence.purchases ?? 0) > 0 ? evidence.purchases : null },
  ];
  return <dl className="muse-signals" aria-label="Dados por etapa da campanha">
    {stages.map(({ label, value, unit }) => <div key={label}>
      <dt>{label}</dt>
      <dd>{typeof value === "number" && Number.isFinite(value)
        ? [value.toLocaleString("pt-BR"), unit].filter(Boolean).join(" ")
        : "Sem dado confirmado"}</dd>
    </div>)}
  </dl>;
}

function inlineText(value: string) {
  return value.split(/(\*\*[^*]+\*\*)/g).map((part, i) => part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong> : part);
}

function diagnosisSummary(analysis: string) {
  const diagnosis = analysis.match(/^#{1,6} Diagnóstico[^\n]*\n([\s\S]*?)(?=^#{1,6} |(?![\s\S]))/im)?.[1] ?? analysis;
  const firstParagraph = diagnosis.trim().split(/\n\s*\n/).find(block => block && !block.startsWith("#")) ?? "";
  return firstParagraph.length > 420
    ? firstParagraph.slice(0, 420).replace(/\s+\S*$/, "") + "…"
    : firstParagraph;
}

function AnalysisText({ value }: { value: string }) {
  return <div className="muse-report">{value.split(/\n\s*\n/).filter(block => block.trim()).map((block, i) => <div className="muse-report-block" key={i}>{block.split("\n").filter(line => line.trim()).map((line, j) => {
    const clean = line.trim();
    if (/^#{1,6}\s/.test(clean) || /^\*\*[^*]+\*\*:?$/.test(clean)) return <h3 key={j}>{inlineText(clean.replace(/^#{1,6}\s+/, ""))}</h3>;
    if (/^[-*•]\s/.test(clean)) return <div className="muse-bullet" key={j}>{inlineText(clean.slice(2))}</div>;
    return <p key={j}>{inlineText(clean)}</p>;
  })}</div>)}</div>;
}

export default function MuseCampaignAnalysis({ clientId, onManage, onGoogle, campaignFocus, onClearFocus }: {
  clientId: string;
  onManage?: (campaignId: string, suggestion?: { action: string; reason?: string }) => void;
  campaignFocus?: { platform: MediaRecommendation["platform"]; id: string; name: string };
  onClearFocus?: () => void;
  onGoogle?: (campaignId: string) => void;
}) {
  const [days, setDays] = useState(30);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [intelligence, setIntelligence] = useState<MediaIntelligence | null>(null);
  const request = useRef<AbortController | null>(null);
  const refreshStatusSoon = useRef<(() => void) | null>(null);
  const history = intelligence?.reports ?? [];
  const result = history[0]?.result;
  const summary = result ? diagnosisSummary(result.analysis) : "";
  const planGoals = result?.snapshot?.plan_goals ?? [];
  const google = result?.snapshot?.sources?.google_ads;
  const meta = result?.snapshot?.sources?.meta;
  const queued = intelligence?.status === "queued";
  const running = intelligence?.status === "running";
  const due = queued && !!intelligence?.next_update && Date.parse(intelligence.next_update) <= Date.now();
  const busy = submitting || running || (queued && !due);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let initial = true;
    async function load() {
      let refreshInterval = 60_000;
      try {
        let response = await getMediaIntelligence(clientId, controller.signal);
        if (controller.signal.aborted || getActiveClientId() !== clientId) return;
        if (initial && !campaignFocus && !response.reports.length && response.status === "idle") {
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
    refreshStatusSoon.current = () => {
      clearTimeout(timer);
      timer = setTimeout(load, 2_000);
    };
    void load();
    return () => {
      refreshStatusSoon.current = null;
      controller.abort();
      clearTimeout(timer);
      request.current?.abort();
    };
  }, [clientId, campaignFocus]);

  async function run() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setSubmitting(true);
    setError("");
    try {
      const response = await requestMediaIntelligence(clientId, days, true, controller.signal);
      if (!controller.signal.aborted && getActiveClientId() === clientId) {
        setIntelligence(response);
        refreshStatusSoon.current?.();
      }
    } catch (cause) {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "Não foi possível solicitar nova análise.");
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setSubmitting(false);
    }
  }
  const [decisionMessage, setDecisionMessage] = useState("");
  const [pendingDecision, setPendingDecision] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [legacyReview, setLegacyReview] = useState<MediaRecommendation["proposal"] | null>(null);
  const [editingGoogleId, setEditingGoogleId] = useState<string | null>(null);
  const editingGoogle = intelligence?.recommendations.find(item => item.id === editingGoogleId && item.platform === "google_ads");
  const [editedBudget, setEditedBudget] = useState("");
  const [editError, setEditError] = useState("");
  const editing = intelligence?.recommendations.find(item => item.id === editingId && item.status === "pendente");
  const [events, setEvents] = useState<Record<string, Awaited<ReturnType<typeof getMediaDecisionHistory>>["events"]>>({});
  const approvalLock = useRef(false);

  async function act(item: MediaRecommendation, decision: "approve" | "dismiss" | "reconcile") {
    if (approvalLock.current || getActiveClientId() !== clientId) return;
    const amount = decision === "approve" && item.proposal.operation === "reduce_budget" ? Number(editedBudget) : undefined;
    if (amount !== undefined && (!Number.isFinite(amount) || amount <= 0)) {
      setEditError("Informe um orçamento diário válido.");
      return;
    }
    if (decision !== "approve" && !window.confirm(
      decision === "dismiss" ? "Dispensar esta recomendação?" : "Consultar a Meta para confirmar o estado atual?",
    )) return;
    approvalLock.current = true;
    setPendingDecision(item.id);
    setDecisionMessage("");
    try {
      const response = await decideMediaRecommendation(clientId, item.id, decision, amount);
      if (getActiveClientId() !== clientId) return;
      setIntelligence(old => old && ({
        ...old, recommendations: old.recommendations.map(row => row.id === item.id ? {...row, status: response.status} : row),
      }));
      setDecisionMessage(response.status === "executada" ? "Alteração confirmada pela plataforma." : `Decisão registrada. Situação ${response.status}.`);
      setEditingId(null);
    } catch {
      setEditingId(null);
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
  const [showAllSuggestions, setShowAllSuggestions] = useState(false);
  const openedFocus = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (!campaignFocus || !onManage || !intelligence) return;
    const key = `${campaignFocus.platform}:${campaignFocus.id}`;
    if (openedFocus.current === key) return;
    openedFocus.current = key;
    const proposal = intelligence.recommendations.find(item => item.platform === campaignFocus.platform
      && item.campaign_id === campaignFocus.id && item.status === "pendente");
    if (proposal?.platform === "google_ads") setEditingGoogleId(proposal.id);
    if (proposal?.platform === "meta" && (proposal.proposal.operation === "pause" || proposal.proposal.operation === "reduce_budget")) {
      setEditedBudget(String(proposal.proposal.proposed_daily_budget ?? ""));
      setEditingId(proposal.id);
    }
  }, [campaignFocus, intelligence, onManage]);

  const recommendations = (intelligence?.recommendations ?? []).filter(item =>
    !campaignFocus || (item.campaign_id === campaignFocus.id && item.platform === campaignFocus.platform)
  ).sort((a, b) => Number(b.status === "pendente") - Number(a.status === "pendente")
    || (a.proposal.priority ?? Infinity) - (b.proposal.priority ?? Infinity));
  const legacySuggestions = (result?.snapshot ? [] : result?.recommendations ?? []).filter(item =>
    !campaignFocus || (campaignFocus.platform === "meta" && item.campaign_id === campaignFocus.id));
  const visibleRecommendations = showAllSuggestions ? recommendations : recommendations.slice(0, 3);
  const visibleLegacySuggestions = showAllSuggestions ? legacySuggestions : legacySuggestions.slice(0, Math.max(0, 3 - visibleRecommendations.length));
  const pending = recommendations.filter(item => item.status === "pendente"
    && (item.platform === "meta" && ["pause", "reduce_budget"].includes(item.proposal.operation ?? "")));
  return <section className="ds-section muse-panel">
    <div className="muse-header">
      <div className="muse-heading"><span className="muse-symbol"><Sparkles size={22}/></span><div>
        <h2 className="ds-sectionTitle">{campaignFocus?.name ?? "O que fazer agora"}</h2>
      </div></div>
      <span className="muse-readonly">{onManage ? "Execução com aprovação" : "Somente leitura"}</span>
    </div>
    <div className="muse-toolbar">
      <label><Clock size={16}/> Período <select value={days} disabled={submitting || queued || running} onChange={e => { setDays(Number(e.target.value)); setError(""); }}>
        <option value={7}>7 dias</option><option value={30}>30 dias</option><option value={90}>90 dias</option>
      </select></label>
      <button type="button" className="ds-button is-primary muse-action" disabled={busy} onClick={() => void run()}>{busy ? <RefreshCw size={16} className="muse-spin"/> : <Sparkles size={16}/>} {submitting ? "Solicitando…" : running ? "Analisando…" : due ? "Tentar agora" : queued ? "Na fila" : result ? "Atualizar com IA" : "Analisar com IA"}</button>
    </div>
    {history[0] ? <p className="ds-caption">Última análise {new Date(history[0].at).toLocaleString("pt-BR")}</p> : null}
    {intelligence?.next_update ? <p className="ds-caption">{queued ? "Disponível para processamento a partir de" : "Próxima atualização prevista"} {new Date(intelligence.next_update).toLocaleString("pt-BR")}</p> : null}
    {intelligence?.failure ? <p role="status" className="ds-caption">{failureMessages[intelligence.failure] ?? "A última tentativa não concluiu a análise."} {queued ? "Nova tentativa agendada." : ""}</p> : null}
    {error ? <p role="alert" className="studioError">{error}</p> : null}
    {running ? <p role="status" className="muse-empty">Atualizando inteligência… {result ? "A última análise permanece disponível." : ""}</p> : null}
    {queued ? <p role="status" className="muse-empty">{due ? "A análise está pronta para uma nova tentativa." : "Análise na fila."} Você já pode ajustar campanhas.</p> : null}
    {campaignFocus ? <div className="muse-actions">
      <button type="button" className="ds-button" onClick={onClearFocus}>Ver todas as sugestões</button>
      {campaignFocus.platform === "meta" && onManage ? <button type="button" className="ds-button"
        onClick={() => onManage(campaignFocus.id)}>Ajustar manualmente</button> : null}
      {campaignFocus.platform === "google_ads" && onGoogle ? <button type="button" className="ds-button"
        onClick={() => onGoogle(campaignFocus.id)}>Abrir ajustes no Google Ads</button> : null}
    </div> : null}
    {summary && !campaignFocus ? <div className="muse-summary">
      <h3>O que a análise encontrou</h3>
      <p>{inlineText(summary)}</p>
    </div> : null}
    {planGoals.map(goal => <p key={goal.metric} className="muse-change-preview">
      <strong>Cliques no mês</strong> · Meta {goal.target.toLocaleString("pt-BR")} · Realizado {goal.actual === null
        ? "cobertura insuficiente" : goal.actual.toLocaleString("pt-BR")} até {goal.through.split("-").reverse().join("/")}
    </p>)}
    {intelligence && !recommendations.length && !legacySuggestions.length ? <div className="muse-queue-status">
      <strong>{pending.length ? `${pending.length} ${pending.length === 1 ? "ajuste aguardando aprovação" : "ajustes aguardando aprovação"}` : "Nenhum ajuste executável aguardando aprovação"}</strong>
      <p>{campaignFocus ? "Ainda não há sugestões para esta campanha. Os ajustes manuais estão disponíveis acima." : "As sugestões aparecem aqui quando a análise encontra uma oportunidade."}</p>
    </div> : null}
    {decisionMessage ? <p role="status">{decisionMessage}</p> : null}
    {recommendations.length ? <div className="muse-recommendations">
      <h3>{pending.length ? `Sugestões prioritárias · ${pending.length} aguardando aprovação` : "Sugestões prioritárias"}</h3>
      {visibleRecommendations.map((item) => {
        const proposal = item.proposal;
        const actionableMeta = item.platform === "meta" && item.status === "pendente"
          && (proposal.operation === "pause" || proposal.operation === "reduce_budget");
        return <article className="muse-recommendation" key={item.id}>
          <div className="muse-priority-copy">
            <header className="muse-card-heading">
              <strong>{proposal.campaign_name || item.campaign_id}</strong>
              <small>{item.platform === "google_ads" ? "Google Ads" : "Meta Ads"} · {item.status}</small>
            </header>
            <p>{proposal.action}</p>
            {proposal.reason ? <p className="ds-caption">{proposal.reason}</p> : null}
            {proposal.goal_reference ? <p className="muse-change-preview">
              <strong>{proposal.goal_reference.metric === "roas" ? "ROAS" : "CPC"}</strong>
              {" · Referência do plano "}{formatGoalValue(proposal.goal_reference.metric, proposal.goal_reference.target)}
              {" · Realizado na campanha "}{formatGoalValue(proposal.goal_reference.metric, proposal.goal_reference.actual)}
              {proposal.goal_reference.period ? ` · ${proposal.goal_reference.period.since.split("-").reverse().join("/")} a ${proposal.goal_reference.period.until.split("-").reverse().join("/")}` : ""}
            </p> : null}
            {proposal.operation === "reduce_budget" ? <p className="muse-change-preview">
              R$ {proposal.current_daily_budget?.toFixed(2)} → R$ {proposal.proposed_daily_budget?.toFixed(2)} por dia
            </p> : null}
          </div>
          <footer className="muse-actions">
            {onManage && actionableMeta ? <button type="button" className="ds-button is-primary"
              disabled={pendingDecision !== null} onClick={() => {
                setEditedBudget(String(proposal.proposed_daily_budget ?? ""));
                setEditError("");
                setEditingId(item.id);
              }}><Sparkles size={15} aria-hidden="true" /> Editar com sugestão da IA</button> : null}
            {onGoogle && item.platform === "google_ads" ? <button type="button"
              className={onManage ? "ds-button is-primary" : "ds-button"}
              onClick={() => onManage ? setEditingGoogleId(item.id) : onGoogle(item.campaign_id)}>
              {onManage ? <><Sparkles size={15} aria-hidden="true" /> Editar com sugestão da IA</> : "Consultar campanha"}
            </button> : null}
            {onManage && item.platform === "meta" && !actionableMeta && item.status !== "incerta" ? <button type="button" className="ds-button"
              onClick={() => onManage(item.campaign_id, proposal)}>Abrir campanha na Meta</button> : null}
            {onManage && item.status === "incerta" ? <button type="button" className="ds-button" disabled={pendingDecision !== null}
              onClick={() => void act(item, "reconcile")}>Consultar resultado na Meta</button> : null}
          </footer>
          <details onToggle={event => { if (event.currentTarget.open) void loadHistory(item.id); }}>
            <summary>Ver detalhes</summary>
            <div className="muse-detail-content">
              <CampaignSignals item={item} />
              <div className="muse-findings">
                {[
                  ["O que aconteceu", proposal.problem],
                  ["Risco", proposal.risk],
                  ["Impacto esperado", proposal.expected_impact],
                ].filter(([, description]) => Boolean(description)).map(([label, description]) =>
                  <section key={label}><h4>{label}</h4><p>{description}</p></section>)}
              </div>
              {proposal.evidence && Object.values(proposal.evidence).some(value => value != null) ? <details className="muse-evidence">
                <summary>Métricas da análise</summary>
                <dl className="muse-signals">{Object.entries(proposal.evidence).filter(([, value]) => value != null).map(([key, value]) =>
                  <div key={key}><dt>{evidenceLabels[key] ?? key.replaceAll("_", " ")}</dt><dd>{value?.toLocaleString("pt-BR")}</dd></div>)}</dl>
              </details> : null}
              {events[item.id]?.length ? <section className="muse-evidence">
                <h4>Histórico da sugestão</h4>
                {events[item.id].map(event => <p key={event.id}>{new Date(event.created_at).toLocaleString("pt-BR")} · {event.status}</p>)}
              </section> : null}
            </div>
            {onManage && item.status === "pendente" ? <button type="button" className="ds-button"
              disabled={pendingDecision !== null} onClick={() => void act(item, "dismiss")}>Dispensar sugestão</button> : null}
          </details>
        </article>;
      })}
    </div> : null}
    {visibleLegacySuggestions.length ? <div className="muse-recommendations">
      <h3>Sugestões do relatório salvo</h3>
      <p className="ds-caption">Abra a campanha e revise o estado atual antes de ajustar.</p>
      {visibleLegacySuggestions.map((suggestion, index) => <div className="muse-recommendation" key={`${suggestion.campaign_id}:${index}`}>
        <div className="muse-priority-copy">
          <strong>{suggestion.campaign_name || suggestion.campaign_id}</strong>
          <p>{suggestion.action}</p>
          <p className="ds-caption">{suggestion.reason}</p>
        </div>
        {onManage && /^\d+$/.test(suggestion.campaign_id) ? <button type="button" className="ds-button"
          onClick={() => setLegacyReview(suggestion)}>Revisar sugestão da IA</button> : null}
      </div>)}
    </div> : null}
    {recommendations.length + legacySuggestions.length > 3 ? <button type="button" className="ds-button"
      onClick={() => setShowAllSuggestions(value => !value)}>{showAllSuggestions ? "Mostrar prioridades" : "Ver mais sugestões"}</button> : null}
    {!campaignFocus && intelligence?.history.length ? <details className="muse-diagnostic">
      <summary>Decisões recentes</summary>
      {intelligence.history.map(event => <p key={event.id}>
        {new Date(event.created_at).toLocaleString("pt-BR")} · {event.status}
      </p>)}
    </details> : null}
    {result && !campaignFocus ? <div aria-live="polite">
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
      {intelligence?.evaluations.length ? <details className="muse-diagnostic">
        <summary>Otimizações em acompanhamento</summary>
        {intelligence.evaluations.map(item => <p key={item.recommendation_id + item.days}>
          {item.days * 24} h · {item.evaluation?.classification ?? `prevista para ${new Date(item.due_at).toLocaleString("pt-BR")}`}
        </p>)}
      </details> : null}
      <details className="muse-diagnostic"><summary>Diagnóstico completo e evidências</summary><AnalysisText value={result.analysis}/></details>
      <details className="muse-diagnostic"><summary>Histórico de análises ({history.length})</summary>{history.map((entry, i) => <details key={entry.at + i}><summary>{new Date(entry.at).toLocaleString("pt-BR")} · {entry.days} dias</summary><AnalysisText value={entry.result.analysis}/></details>)}</details>
      <p className="ds-caption muse-note">Análise gerada por IA. Revise as recomendações antes de alterar campanhas.</p>
    </div> : !result && !campaignFocus && !busy && !error ? <div className="muse-empty">A primeira análise aparece aqui quando o processamento terminar.</div> : null}
    <Drawer open={!!editing} title="Editar com sugestão da IA"
      description={editing?.proposal.campaign_name || editing?.campaign_id}
      onClose={() => { if (!pendingDecision) setEditingId(null); }}
      footer={editing ? <>
        <button type="button" className="ds-button" disabled={!!pendingDecision} onClick={() => setEditingId(null)}>Cancelar</button>
        <button type="button" className="ds-button is-primary" disabled={!!pendingDecision}
          onClick={() => void act(editing, "approve")}>{pendingDecision ? "Confirmando…" : "Confirmar alteração na Meta"}</button>
      </> : null}>
      {editing ? <div className="muse-edit-proposal">
        <p><strong>Motivo</strong> {editing.proposal.reason}</p>
        {editing.proposal.operation === "reduce_budget" ? <>
          <p><strong>Orçamento diário atual</strong> R$ {editing.proposal.current_daily_budget?.toFixed(2)}</p>
          <p><strong>Sugestão da IA</strong> R$ {editing.proposal.proposed_daily_budget?.toFixed(2)} por dia</p>
          <label>Novo orçamento diário (R$)
            <input type="number" min="0.01" step="0.01" value={editedBudget} disabled={!!pendingDecision}
              onChange={event => { setEditedBudget(event.target.value); setEditError(""); }} />
          </label>
        </> : <p><strong>Alteração</strong> Campanha ativa → pausada</p>}
        {editing.proposal.risk ? <p><strong>Risco</strong> {editing.proposal.risk}</p> : null}
        {editError ? <p role="alert">{editError}</p> : null}
      </div> : null}
    </Drawer>
    <Drawer open={!!editingGoogle && !!onManage} width="lg" title="Editar com sugestão da IA · Google Ads"
      description={editingGoogle?.proposal.campaign_name || editingGoogle?.campaign_id} onClose={() => setEditingGoogleId(null)}>
      {editingGoogle ? <div className="muse-edit-proposal">
        <p><strong>Sugestão da IA</strong> {editingGoogle.proposal.action}</p>
        <p><strong>Motivo</strong> {editingGoogle.proposal.reason}</p>
        <section className="muse-search-review">
          <h3>Termos de pesquisa</h3>
          <p>No Google Ads, abra Campanhas → Insights e relatórios → Termos de pesquisa e filtre pela campanha acima. Revise as buscas que acionaram seus anúncios e ajuste as palavras-chave ou adicione negativas.</p>
          <a className="ds-button" href="https://ads.google.com/" target="_blank" rel="noopener noreferrer">Abrir Google Ads</a>
        </section>
        <GoogleCampaignQuickActions key={editingGoogle.id} clientId={clientId}
          campaignId={editingGoogle.campaign_id} expectedAccountId={editingGoogle.account_id} lockCampaign canAct={!!onManage} />
      </div> : null}
    </Drawer>
    <Drawer open={!!legacyReview && !!onManage} title="Revisar sugestão da IA"
      description={legacyReview?.campaign_name || legacyReview?.campaign_id}
      onClose={() => setLegacyReview(null)}
      footer={legacyReview && onManage ? <button type="button" className="ds-button is-primary"
        onClick={() => onManage(legacyReview.campaign_id, legacyReview)}>Abrir ajustes da campanha</button> : null}>
      {legacyReview ? <div className="muse-edit-proposal">
        <p>{legacyReview.action}</p>
        <p>{legacyReview.reason}</p>
        <p className="ds-caption">Confira o estado atual da campanha antes de aplicar o ajuste.</p>
      </div> : null}
    </Drawer>
  </section>;
}
