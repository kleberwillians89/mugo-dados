import { useEffect, useMemo, useRef, useState } from "react";
import { getActiveClientId, getActiveClientName } from "../../app/activeClient";
import { approveMetaPause, analyzeMetaCampaignPerformance, readMetaCampaignOverview, readMetaCampaignPerformance, type MetaPerformanceAnalysis, type MetaPerformancePeriod, type MetaOverviewCampaign } from "../../app/metaAds";
import "./MediaClientCampaigns.css";

type CampaignRow = MetaOverviewCampaign;
export type CampaignFilter = "all" | "active" | "paused" | "finished" | "review" | "issues" | "other";

export function campaignCategory(c: Pick<MetaOverviewCampaign, "status" | "stop_time">, now = Date.now()): Exclude<CampaignFilter, "all"> {
  const status = String(c.status || "").toUpperCase();
  // A data de término prevalece sobre o status de veiculação retornado pela Meta.
  if (status === "ARCHIVED" || status === "DELETED" ||
      (c.stop_time && Number.isFinite(Date.parse(c.stop_time)) && Date.parse(c.stop_time) <= now)) return "finished";
  if (status === "ACTIVE") return "active";
  if (status === "PAUSED" || status === "CAMPAIGN_PAUSED" || status === "ADSET_PAUSED") return "paused";
  if (status === "PENDING_REVIEW" || status === "IN_PROCESS") return "review";
  if (["WITH_ISSUES", "DISAPPROVED", "ACCOUNT_PAYMENT_ISSUE", "ACCOUNT_NOT_ACTIVE"].includes(status)) return "issues";
  return "other";
}

const FILTERS: { value: CampaignFilter; label: string }[] = [
  { value: "all", label: "Todos os status" },
  { value: "active", label: "Ativas" },
  { value: "paused", label: "Pausadas" },
  { value: "finished", label: "Encerradas / arquivadas" },
  { value: "review", label: "Em análise" },
  { value: "issues", label: "Com problemas" },
  { value: "other", label: "Sem entrega confirmada" },
];
const labelFor = (state: CampaignFilter) => ({
  all: "Todos", active: "Ativa (anúncio apto)", paused: "Pausada", finished: "Encerrada",
  review: "Em análise", issues: "Com problemas", other: "Sem anúncio ativo / não verificado",
})[state];
function campaignStatusLabel(campaign: CampaignRow, category = campaignCategory(campaign)) {
  if (category === "issues" && campaign.status === "ACCOUNT_PAYMENT_ISSUE") return "Pagamento pendente na Meta";
  if (category === "issues" && campaign.status === "ACCOUNT_NOT_ACTIVE") return "Conta Meta indisponível";
  return labelFor(category);
}
const money = (value: number | null) => value == null ? "—" : value.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

const number = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 });
const METRICS = [
  ["spend", "Investimento", "money"], ["reach", "Alcance", "number"],
  ["impressions", "Impressões", "number"], ["frequency", "Frequência", "number"],
  ["video_views", "Visualizações de vídeo", "number"], ["video_plays", "Reproduções de vídeo", "number"], ["thruplays", "ThruPlays", "number"],
  ["cost_per_thruplay", "Custo por ThruPlay", "money"], ["clicks", "Cliques", "number"],
  ["link_clicks", "Cliques no link", "number"], ["ctr", "CTR", "percent"],
  ["cpc", "CPC", "money"], ["link_cpc", "CPC do link", "money"], ["cpm", "CPM", "money"],
  ["leads", "Leads", "number"], ["cost_per_lead", "Custo por lead", "money"],
  ["purchases", "Compras", "number"], ["cost_per_purchase", "Custo por compra", "money"],
  ["revenue", "Receita atribuída", "money"], ["roas", "ROAS", "ratio"],
] as const;
function displayMetric(value: number | null | undefined, format: typeof METRICS[number][2]) {
  if (value == null) return "—";
  if (format === "money") return money(value);
  return number.format(value) + (format === "percent" ? "%" : format === "ratio" ? "×" : "");
}
const day = (iso: string) => iso.split("-").reverse().join("/");

export default function MediaClientCampaigns({ onIntelligence, onManage, onEditWithAi }: { onIntelligence?: () => void; onManage?: (campaignId: string) => void; onEditWithAi?: (id: string, name: string) => void } = {}) {
  const clientId = getActiveClientId();
  const clientName = getActiveClientName();
  const [campaigns, setCampaigns] = useState<CampaignRow[]>([]);
  const [status, setStatus] = useState<CampaignFilter>("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [performance, setPerformance] = useState<Awaited<ReturnType<typeof readMetaCampaignPerformance>>>();
  const [metricsLoading, setMetricsLoading] = useState(false);
  const period: MetaPerformancePeriod | undefined = performance?.period;
  const [metricsUnavailable, setMetricsUnavailable] = useState(false);
  const [insight, setInsight] = useState<{ selection: string; data?: MetaPerformanceAnalysis; error?: string }>();
  const [analyzing, setAnalyzing] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true); setError(null); setCampaigns([]); setInsight(undefined); setPerformance(undefined); setMetricsUnavailable(false);
    if (!clientId) {
      setLoading(false);
      setError("Selecione uma empresa para visualizar suas campanhas.");
      return () => { active = false; };
    }
    const current = () => active && getActiveClientId() === clientId;
    setMetricsLoading(true);
    void readMetaCampaignPerformance(clientId)
      .then(data => { if (current()) setPerformance(data); })
      .catch(() => { if (current()) setMetricsUnavailable(true); })
      .finally(() => { if (current()) setMetricsLoading(false); });
    readMetaCampaignOverview(clientId)
      .then((response) => {
        if (active && getActiveClientId() === clientId) {
          setCampaigns(response.campaigns);
        }
      })
      .catch(() => {
        if (active && getActiveClientId() === clientId)
          setError("Não foi possível consultar as campanhas Meta desta empresa. Confira a conexão.");
      })
      .finally(() => {
        if (active && getActiveClientId() === clientId) setLoading(false);
      });
    return () => { active = false; };
  }, [clientId, refreshKey]);

  const actionLock = useRef(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionMessage, setActionMessage] = useState("");
  async function pause(c: CampaignRow) {
    if (!onManage || !clientId || actionLock.current || getActiveClientId() !== clientId || campaignCategory(c) !== "active") return;
    if (!window.confirm(`Pausar a campanha inteira "${c.name}" na Meta?`)) return;
    actionLock.current = true; setActionBusy(true); setActionMessage("");
    try {
      const result = await approveMetaPause(clientId, c.id);
      if (getActiveClientId() !== clientId) return;
      setActionMessage(result.meta_confirmed ? "Pausa confirmada pela Meta." : "Pausa não confirmada. Confira o status antes de repetir.");
    } catch {
      if (getActiveClientId() === clientId) setActionMessage("Não foi possível confirmar a pausa. Confira o status antes de repetir.");
    } finally {
      actionLock.current = false; setActionBusy(false);
      if (getActiveClientId() === clientId) setRefreshKey(k => k + 1);
    }
  }

  const filtered = useMemo(() => campaigns.filter((campaign) => {
    if (status !== "all" && campaignCategory(campaign) !== status) return false;
    return !search.trim() || campaign.name.toLocaleLowerCase("pt-BR").includes(search.trim().toLocaleLowerCase("pt-BR"));
  }).map(campaign => ({ ...campaign, metrics: performance?.metrics[campaign.id] ?? null })), [campaigns, status, search, performance]);

  const counts = useMemo(() => FILTERS.reduce((acc, f) => {
    acc[f.value] = f.value === "all" ? campaigns.length : campaigns.filter((c) => campaignCategory(c) === f.value).length;
    return acc;
  }, {} as Record<CampaignFilter, number>), [campaigns]);

  const selection = JSON.stringify([refreshKey, status, search, filtered]);
  const currentInsight = insight?.selection === selection ? insight : undefined;
  async function analyze() {
    if (!period || analyzing) return;
    setAnalyzing(true);
    setInsight(undefined);
    try {
      const data = await analyzeMetaCampaignPerformance(clientId, period, filtered);
      if (getActiveClientId() === clientId) setInsight({ selection, data });
    } catch (cause) {
      if (getActiveClientId() === clientId) setInsight({ selection, error: cause instanceof Error ? cause.message : "Não foi possível analisar este recorte." });
    } finally {
      setAnalyzing(false);
    }
  }

  return <section className="mediaAllClients" aria-labelledby="media-all-clients-heading">
    <div className="mediaAllClientsHeading">
      <div>
        <h2 id="media-all-clients-heading">Status das campanhas Meta · {clientName}</h2>
        <p>Confira quais campanhas estão ativas, pausadas ou encerradas.</p>
      </div>
      <button className="ds-button" type="button" disabled={loading} onClick={() => setRefreshKey((k) => k + 1)}>Atualizar campanhas</button>
    </div>
    {!loading && !error ? <div className="mediaAllClientsFilters">
      <label>Status
        <select aria-label="Filtrar por status" value={status} onChange={(e) => setStatus(e.target.value as CampaignFilter)}>
          {FILTERS.map((f) => <option key={f.value} value={f.value}>{f.label} ({counts[f.value] || 0})</option>)}
        </select>
      </label>
      <label>Buscar campanha
        <input aria-label="Buscar campanha" placeholder="Nome da campanha" value={search} onChange={(e) => setSearch(e.target.value)} />
      </label>
    </div> : null}
    {actionMessage ? <p role="status">{actionMessage}</p> : null}
    {loading ? <p role="status">Consultando as campanhas Meta desta empresa…</p> : null}
    {error ? <p role="alert" className="studioError">{error}</p> : null}
    {!loading && !error ? <>
      <p className="mediaAllClientsTotal" role="status">{filtered.length.toLocaleString("pt-BR")} campanha(s) encontrada(s) nesta empresa.</p>
      {filtered.length ? <div className="mediaAllClientsTableWrap">
        <table className="mediaAllClientsTable">
          <thead><tr><th>Campanha</th><th>Status</th><th>Objetivo Meta</th><th>Verba diária</th>{onManage ? <th>Ajustes rápidos</th> : null}</tr></thead>
          <tbody>{filtered.map((c) => {
            const category = campaignCategory(c);
            return <tr key={c.id}>
              <td><strong>{c.name}</strong>{c.stop_time ? <small>Fim: {new Date(c.stop_time).toLocaleDateString("pt-BR")}</small> : null}</td>
              <td><span className={`mediaAllClientsState is-${category}`}>{campaignStatusLabel(c, category)}</span></td>
              <td>{c.objective || "—"}</td><td>{money(c.daily_budget)}</td>
              {onManage ? <td><div className="mediaCampaignActions"><button type="button" className="ds-button" disabled={actionBusy} onClick={() => onEditWithAi ? onEditWithAi(c.id, c.name) : onManage(c.id)}>{onEditWithAi ? "Editar com IA" : category === "paused" ? "Editar ou reativar" : "Editar campanha"}</button>{category === "active" ? <button type="button" className="ds-button" disabled={actionBusy} onClick={() => void pause(c)}>Pausar</button> : null}</div></td> : null}
            </tr>;
          })}</tbody>
        </table>
      </div> : <p className="ds-noticeText">Nenhuma campanha corresponde aos filtros desta empresa. Confira sua conexão Meta ou tente outro status.</p>}
      <div className="mediaAllClientsHeading">
        <div><h3>Desempenho das campanhas filtradas</h3>
          {period ? <p>{day(period.since)} a {day(period.until)} · métricas da Meta Ads</p> : null}
        </div>
        {onIntelligence ? <button type="button" className="ds-button" onClick={onIntelligence}>Abrir inteligência de mídia</button> : <button type="button" className="ds-button" disabled={analyzing || !period || !filtered.some((c) => c.metrics)} onClick={() => void analyze()}>{analyzing ? "Analisando…" : "Analisar recorte com a Mugô IA"}</button>}
      </div>
      {metricsLoading ? <p role="status">Consultando métricas do período…</p> : null}
      {metricsUnavailable ? <p role="status" className="mediaAllClientsWarning">A Meta está indisponível para consultar as métricas agora.</p> : null}
      <div className="mediaFilteredPerformance">
        {filtered.map((campaign) => <article key={campaign.id}>
          <h4>{campaign.name}</h4>
          <p>{campaignStatusLabel(campaign)} · {campaign.objective || "Sem objetivo informado"}</p>
          {campaign.metrics ? <dl>{METRICS.map(([key, label, format]) =>
            <div key={key}><dt>{label}</dt><dd>{displayMetric(campaign.metrics?.[key], format)}</dd></div>)}</dl>
            : !metricsLoading && !metricsUnavailable ? <p>Sem métricas disponíveis para esta campanha no período.</p> : null}
        </article>)}
      </div>
      {currentInsight?.error ? <p role="alert" className="studioError">{currentInsight.error}</p> : null}
      {currentInsight?.data ? <section aria-label="Análise da Mugô IA" aria-live="polite">
        <h3>Análise da Mugô IA</h3><p>{currentInsight.data.resumo}</p>
        <ul>{currentInsight.data.proximos_passos.slice(0, 4).map((step, index) => <li key={index}>{step}</li>)}</ul>
      </section> : null}
      <p className="ds-footnote">Dados consultados na Meta para a empresa selecionada. Ativa significa anúncio apto, não garantia de entrega ou gasto. Quando a verificação falha, a campanha não é apresentada como ativa.</p>
    </> : null}
  </section>;
}
