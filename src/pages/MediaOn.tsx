import MuseCampaignAnalysis from "../components/studio/MuseCampaignAnalysis";
import IntelInsightsPanel from "../components/intel/IntelInsightsPanel";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import BrandContextPanel from "../components/studio/BrandContextPanel";
import { CartesianGrid, Line, LineChart, ReferenceDot, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getActiveClientId, getActiveClientName } from "../app/activeClient";
import {
  ACTIONS, CHANNELS, CONFIDENCE, DISTRIBUTIONS, MIN_DAILY, OBJECTIVES, OBJECTIVE_PARAMETER_FIELDS, belowMinimum, campaignTotals, campaignsBelowMinimum, curvePoints, rescaleCampaigns, generateStrategy, getPlan, getStrategy, latestSource, listStrategies, metricValue, money, num, outcomeFor,
  percent, ratio, savePlan, shortDate,
  type Action, type CampaignAction, type Channel, type Distribution, type Objective, type ObjectiveParameters, type Outcome, type PlanVsActual, type SavedStrategy, type Scenario, type ScenarioKey, type Strategy, type StrategySummary,
} from "../app/media";
import { buildSimpleMediaView, type SimpleMediaCampaign } from "../app/mediaSimpleView";
import { getPathForRoute, navigateToAppRoute, type AppRoute } from "../app/routes";
import Shell from "../components/Shell";
import PageHeader from "../components/data/PageHeader";
import HeroFigure from "../components/data/HeroFigure";
import KpiFigure from "../components/data/KpiFigure";
import Delta from "../components/data/Delta";
import SegmentedControl from "../components/data/SegmentedControl";
import MetaAdsPanel, { type PrepareRequest } from "../components/studio/MetaAdsPanel";
import MediaLiveRead from "../components/studio/MediaLiveRead";
import type { LiveRead, LiveReadNote } from "../app/metaAds";
import MediaKpiStrip from "../components/studio/MediaKpiStrip";
import MediaGoals from "../components/goals/MediaGoals";
import { requestGoalsSection } from "../app/newProjectRequest";
import "../styles/goals.css";
import GoogleAdsPanel, { type GooglePrepareRequest } from "../components/studio/GoogleAdsPanel";
import MediaCampaignHub from "../components/studio/MediaCampaignHub";
import MediaLiveCampaigns from "../components/studio/MediaLiveCampaigns";
import MediaNow from "../components/studio/MediaNow";
import MediaClientCampaigns from "../components/studio/MediaClientCampaigns";
import { listBriefs, type Brief } from "../app/briefs";
import "../styles/studio.css";
import "../styles/mediaCampaignHub.css";
import "../styles/mediaOnWorkspace.css";

const MONTH_NAMES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
const PHASE = { base: "Base", aquecimento: "Aquecimento", pico: "Pico" } as const;
const CHANNEL_COLOR: Record<Channel, string> = { meta: "#1e3f5a", google_ads: "#c98a00" };
const message = (cause: unknown, fallback: string) => (cause instanceof Error && cause.message ? cause.message : fallback);
/** Abre sempre no mês de hoje (a equipe avança para o próximo pela seta quando for planejar). */
const thisMonth = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; };
const shiftMonth = (m: string, n: number) => { const d = new Date(Number(m.slice(0, 4)), Number(m.slice(5)) - 1 + n, 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; };
const changePct = (now: number | null | undefined, before: number | null | undefined) => (now == null || !before ? null : ((now - before) / Math.abs(before)) * 100);
const emptyObjectiveParameters = (): Record<Objective, ObjectiveParameters> => ({ vendas: {}, leads: {}, trafego: {}, alcance: {}, retencao: {}, remarketing: {} });

type View = { strategy: Strategy | SavedStrategy; scenarios: Scenario[]; saved: boolean; source: "plan" | "history" | "new"; generatedAt?: string | null };
type ExperienceMode = "simple" | "technical";
const stamp = (iso: string) => new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

/** Mídia On: estratégia de mídia paga calculada com os dados da conta, cruzada com o calendário editorial. */
export default function MediaOn({ canManage, canManageCampaigns = canManage, canView = () => false }: { canManage: boolean; canManageCampaigns?: boolean; canView?: (route: AppRoute) => boolean }) {
  const clientId = getActiveClientId();
  const clientName = getActiveClientName() || "marca";
  const [month, setMonth] = useState(thisMonth);
  const [objective, setObjective] = useState<Objective>("vendas");
  // A leitura da IA das campanhas no ar também responde "o que explica" e "o que melhorar" no Resumo Executivo.
  const [liveRead, setLiveRead] = useState<LiveRead | null>(null);
  const [prepare, setPrepare] = useState<PrepareRequest>(null);
  const [googlePrepare, setGooglePrepare] = useState<GooglePrepareRequest>(null);
  const [mediaBriefs, setMediaBriefs] = useState<Brief[]>([]);
  const [selectedBriefId, setSelectedBriefId] = useState("");
  const [briefsLoading, setBriefsLoading] = useState(false);
  const [briefsError, setBriefsError] = useState<string | null>(null);
  const [margin, setMargin] = useState("");
  const [customBudget, setCustomBudget] = useState("");
  const [view, setView] = useState<View | null>(null);
  const [selected, setSelected] = useState<ScenarioKey | null>(null);
  const [allocation, setAllocation] = useState<Partial<Record<Channel, number>>>({});
  const [tracking, setTracking] = useState<PlanVsActual | null>(null);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [history, setHistory] = useState<StrategySummary[]>([]);
  const [distribution, setDistribution] = useState<Distribution>("equilibrado");
  const [briefing, setBriefing] = useState("");
  const [campaigns, setCampaigns] = useState<CampaignAction[]>([]);
  const [objectiveParameters, setObjectiveParameters] = useState<Record<Objective, ObjectiveParameters>>(emptyObjectiveParameters);
  const [experienceMode, setExperienceMode] = useState<ExperienceMode>("simple");
  // Mídia On enxuta: "Agora" (campanhas no ar + criar) para todos; "Planejamento" (estratégia, cenários, curvas) só para a equipe.
  const [tab, setTab] = useState<"agora" | "inteligencia" | "planejamento">("agora");
  const [building, setBuilding] = useState(false);
  const [creationChannel, setCreationChannel] = useState<"meta" | "google" | null>(null);

  const monthLabel = MONTH_NAMES[Number(month.slice(5)) - 1];

  const loadCampaignBriefs = useCallback(async () => {
    if (!clientId || !canManageCampaigns) return;
    setBriefsLoading(true); setBriefsError(null);
    try {
      const response = await listBriefs();
      if (getActiveClientId() !== clientId) return;
      const available = (response.briefs || []).filter((b) => b.status !== "arquivado");
      setMediaBriefs(available);
      setSelectedBriefId((old) => available.some((b) => b.id === old) ? old :
        (available.find((b) => b.brief.destinations?.some((d) => d.key === "midia_on") || b.destinations?.midia_on?.status === "feito") || available[0])?.id || "");
    } catch (cause) {
      if (getActiveClientId() === clientId) setBriefsError(message(cause, "Não foi possível carregar os briefings desta empresa."));
    } finally {
      if (getActiveClientId() === clientId) setBriefsLoading(false);
    }
  }, [clientId, canManageCampaigns]);
  useEffect(() => {
    setMediaBriefs([]); setSelectedBriefId(""); setGooglePrepare(null); setPrepare(null);
    void loadCampaignBriefs();
  }, [loadCampaignBriefs]);

  function prepareBriefForMeta(brief: Brief) {
    const sourceObjective = String(brief.brief.media?.objective || brief.brief.objective || "").toLowerCase();
    const targetObjective: Objective = sourceObjective.includes("lead") || sourceObjective.includes("cadastro") ? "leads"
      : sourceObjective.includes("tráfego") || sourceObjective.includes("trafego") ? "trafego" : "vendas";
    setObjective(targetObjective);
    setPrepare({ nonce: Date.now(), campaign: {
      campaign: brief.brief.title, action: "testar",
      why: [brief.brief.summary, brief.brief.key_message, brief.brief.audience ? `Público: ${brief.brief.audience}` : "",
        brief.brief.goal ? `Meta: ${brief.brief.goal}` : ""].filter(Boolean).join(" | "),
      planned_budget: brief.brief.media?.budget || 0,
    } });
    document.getElementById("media-campaign-builder")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function prepareBriefForGoogle(brief: Brief) {
    setGooglePrepare({ nonce: Date.now(), brief });
    document.getElementById("media-campaign-builder")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function showGenerated(s: Strategy, source: "history" | "new") {
    setView({ strategy: s, scenarios: s.scenarios, saved: false, source, generatedAt: s.generated_at });
    setObjective(s.objective); setMargin(s.margin ? String(Math.round(s.margin * 100)) : ""); setCustomBudget(s.custom_budget ? String(s.custom_budget) : "");
    const chosen = s.scenarios.find((x) => x.key === s.selected) || s.scenarios[0];
    setSelected(chosen.key); setAllocation(chosen.allocation); setCampaigns(s.campaigns || []);
    if (s.distribution) setDistribution(s.distribution);
    setBriefing(s.briefing?.text || "");
    setObjectiveParameters((all) => ({ ...all, [s.objective]: s.objective_parameters || {} }));
  }

  const loadPlan = useCallback(async () => {
    setError(null); setSaved(null); setView(null); setTracking(null); setHistory([]); setBriefing(""); setObjectiveParameters(emptyObjectiveParameters());
    try {
      // Cliente vê só o plano salvo pela Mugô; rascunhos (histórico de estratégias) ficam com a equipe.
      const [data, list] = await Promise.all([getPlan(month), canManage ? listStrategies(month).catch(() => ({ strategies: [] as StrategySummary[] })) : Promise.resolve({ strategies: [] as StrategySummary[] })]);
      if (getActiveClientId() !== clientId) return;
      setTracking(data); setHistory(list.strategies || []);
      const plan = data.plan;
      const strategy = plan?.strategy && "scenario" in plan.strategy ? plan.strategy as SavedStrategy : null;
      const source = latestSource(strategy ? plan?.updated_at : null, list.strategies || []);
      if (source === "history") {
        showGenerated(await getStrategy(list.strategies[0].id), "history");
        if (plan) setNotes(plan.notes || "");
      } else if (plan && strategy) {
        setObjective(plan.objective); setMargin(plan.margin ? String(Math.round(plan.margin * 100)) : ""); setNotes(plan.notes || "");
        setView({ strategy, scenarios: strategy.scenarios?.length ? strategy.scenarios : [strategy.scenario], saved: true, source: "plan" });
        setSelected(strategy.scenario.key); setAllocation(plan.allocation); setCampaigns(strategy.campaigns || []);
        if (strategy.distribution) setDistribution(strategy.distribution);
        setBriefing(strategy.briefing?.text || "");
      }
    } catch (cause) { setError(message(cause, "Não foi possível carregar o plano.")); }
  }, [month, clientId, canManage]);

  // Estratégia pronta (a mais recente de cada objetivo no mês): gerada no dia 1 ou pela equipe.
  const readyByObjective = useMemo(() => {
    const map = new Map<Objective, StrategySummary>();
    for (const h of history) if (!map.has(h.objective)) map.set(h.objective, h);
    return map;
  }, [history]);
  function pickObjective(next: Objective) {
    setObjective(next);
    const ready = readyByObjective.get(next);
    if (ready && !(view?.source !== "plan" && view?.strategy && "objective" in view.strategy && view.strategy.objective === next)) void openHistory(ready.id);
  }

  async function openHistory(id: string) {
    setBusy("history"); setError(null); setSaved(null);
    try { showGenerated(await getStrategy(id), "history"); }
    catch (cause) { setError(message(cause, "Não foi possível abrir essa estratégia.")); }
    finally { setBusy(null); }
  }
  useEffect(() => { void loadPlan(); }, [loadPlan]);

  // Mês sem estratégia nem plano: a IA já deixa uma pronta (objetivo vendas) para a equipe só ajustar.
  // Uma tentativa por marca e mês nesta tela; quem quiser outro caminho recalcula com outro objetivo/briefing.
  const [autoMade, setAutoMade] = useState(false);
  const autoKey = useRef<string | null>(null);
  useEffect(() => {
    const key = `${clientId}:${month}`;
    // Só gera sozinha quando a equipe abre o Planejamento (na aba Agora não gasta IA à toa).
    if (!canManage || tab !== "planejamento" || busy || view || error || !tracking ||
      (tracking.plan && (clientId !== "pace-sneakers-demo" || (tracking.plan.strategy && "scenario" in tracking.plan.strategy))) ||
      history.length || autoKey.current === key) return;
    autoKey.current = key;
    setAutoMade(true);
    void generate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canManage, tab, busy, view, error, tracking, history.length, clientId, month]);

  async function generate() {
    const m = margin ? Number(margin) / 100 : undefined;
    const b = customBudget ? Number(customBudget) : undefined;
    setBusy("generate"); setError(null); setSaved(null);
    try {
      const s = await generateStrategy({ month, objective, margin: m, budget: b, distribution, briefing: briefing.trim() || undefined,
        objective_parameters: objectiveParameters[objective] });
      showGenerated(s, "new");
      if (s.strategy_id) setHistory((h) => [{ id: s.strategy_id!, month: s.month, objective: s.objective, margin: s.margin, custom_budget: b ?? null, selected: s.selected,
        budget: s.scenarios.find((x) => x.key === s.selected)?.budget ?? null, headline: s.narrative?.headline ?? null, created_at: s.generated_at || new Date().toISOString() }, ...h]);
    } catch (cause) { setError(message(cause, "Não foi possível gerar a estratégia.")); }
    finally { setBusy(null); }
  }

  const strategy = view?.strategy || null;
  const scenario = useMemo(() => view?.scenarios.find((s) => s.key === selected) || null, [view, selected]);
  const edited = useMemo(() => !!scenario && (Object.keys(CHANNELS) as Channel[]).some((c) => Math.abs((allocation[c] || 0) - (scenario.allocation[c] || 0)) > 1), [allocation, scenario]);
  const result: Outcome | null = useMemo(() => {
    if (!strategy || !scenario) return null;
    return edited ? outcomeFor(strategy.curves, allocation, strategy.days) : scenario.result;
  }, [strategy, scenario, allocation, edited]);
  const ritmo = view?.scenarios.find((s) => s.key === "ritmo_atual") || null;
  const budget = Object.values(allocation).reduce((s, v) => s + (Number(v) || 0), 0);
  const metric = strategy?.metric || "revenue";
  const tooLow = strategy ? belowMinimum(allocation, strategy.days) : [];
  useEffect(() => { setCampaigns((rows) => (rows.length ? rescaleCampaigns(rows, allocation) : rows)); }, [allocation]);
  const lowCampaigns = strategy ? campaignsBelowMinimum(campaigns, strategy.days) : [];
  const planned = campaignTotals(campaigns);
  const mismatch = (Object.keys(allocation) as Channel[]).filter((c) => Math.abs((planned[c] || 0) - (allocation[c] || 0)) > Math.max(1, (allocation[c] || 0) * 0.01));
  const blocked = tooLow.length > 0 || lowCampaigns.length > 0 || mismatch.length > 0;
  function editCampaign(index: number, patch: Partial<CampaignAction>) {
    // A campanha editada fica fixa; as demais do canal se ajustam para a soma continuar fechando com a verba do canal.
    setCampaigns((rows) => rescaleCampaigns(rows.map((r, i) => (i === index ? { ...r, ...patch, edited: true, ...(patch.action === "pausar" ? { planned_budget: 0 } : {}) } : r)), allocation));
  }
  function setChannelBudget(channel: Channel, value: number) {
    setAllocation((a) => ({ ...a, [channel]: Math.max(0, Math.round(value)) }));
  }

  function pickScenario(key: ScenarioKey) {
    const s = view?.scenarios.find((x) => x.key === key);
    if (s) { setSelected(key); setAllocation(s.allocation); setSaved(null); }
  }

  function setShare(channel: Channel, pct: number) {
    const others = (Object.keys(allocation) as Channel[]).filter((c) => c !== channel);
    const total = budget || scenario?.budget || 0;
    const value = Math.round(total * pct / 100);
    const rest = total - value;
    const othersTotal = others.reduce((s, c) => s + (allocation[c] || 0), 0) || 1;
    const next: Partial<Record<Channel, number>> = { [channel]: value };
    for (const c of others) next[c] = Math.round(rest * (allocation[c] || 0) / othersTotal);
    setAllocation(next);
  }

  async function save(status: "rascunho" | "aprovado") {
    if (!strategy || !scenario || !result) return;
    setBusy("save"); setError(null);
    const frozen: SavedStrategy = { ...(strategy as Strategy), scenarios: view!.scenarios,
      campaigns,
      scenario: { ...scenario, allocation, budget, result, why: edited ? `${scenario.why} Divisão ajustada pela equipe.` : scenario.why } };
    try {
      await savePlan({ month, objective: strategy.objective, scenario: scenario.key, budget: Math.round(budget * 100) / 100, allocation,
        margin: strategy.margin || undefined, strategy: frozen, notes: notes || undefined, status,
        objective_parameters: strategy.objective_parameters || {} });
      setSaved(status === "aprovado" ? "Plano aprovado. O calendário passa a mostrar os impulsionamentos." : "Rascunho salvo.");
      setTracking(await getPlan(month));
      setView((v) => v && { ...v, saved: true, source: "plan" });
    } catch (cause) { setError(message(cause, "Não foi possível salvar o plano.")); }
    finally { setBusy(null); }
  }

  const narrative = strategy?.narrative || null;
  const notesByCampaign = new Map((narrative?.campaign_notes || []).map((n) => [n.campaign, n.note]));
  const roles = new Map((narrative?.channel_roles || []).map((r) => [r.channel, r]));
  const activeDiagnosis = (strategy?.diagnosis || []).filter((d) => d.confidence === "boa" || d.confidence === "baixa");
  const plan = tracking?.plan;
  const simpleView = useMemo(() => strategy ? buildSimpleMediaView(strategy, campaigns) : null, [strategy, campaigns]);

  const planning = canManage && tab === "planejamento";
  const intelligence = canManage && tab === "inteligencia";
  return <Shell title="Mídia On" variant="editorial"><div className="ds-page mediaPage">
    <PageHeader company={clientName} title="Mídia On" controls={planning ? <div className="mediaMonth">
      <button type="button" className="ds-button" aria-label="Mês anterior" onClick={() => setMonth(shiftMonth(month, -1))}>‹</button>
      <strong>{monthLabel} {month.slice(0, 4)}</strong>
      <button type="button" className="ds-button" aria-label="Próximo mês" onClick={() => setMonth(shiftMonth(month, 1))}>›</button>
    </div> : undefined} dateline={planning ? (plan ? <span>Plano {plan.status === "aprovado" ? "aprovado" : "em rascunho"}{plan.updated_at ? ` · atualizado em ${new Date(plan.updated_at).toLocaleDateString("pt-BR")}` : ""}</span>
      : <span>Estratégia calculada com Meta Ads, Google Ads, loja, metas e calendário editorial.</span>) : <span>Campanhas no ar agora e o que fazer com elas.</span>} />
    {canManage ? <nav className="mediaWorkspaceNav" aria-label="Áreas de mídia paga">
      {([{id:"agora",number:"01",title:"Campanhas",description:"Operação e desempenho"}, {id:"inteligencia",number:"02",title:"Inteligência",description:"Diagnóstico e oportunidades"}, {id:"planejamento",number:"03",title:"Planejamento",description:"Metas, verba e estratégia"}] as const).map(item => <button key={item.id} type="button" aria-pressed={tab === item.id} className={tab === item.id ? "is-active" : ""} onClick={() => setTab(item.id)}>
        <span className="mediaWorkspaceNumber">{item.number}</span><span><strong>{item.title}</strong><small>{item.description}</small></span>
      </button>)}
    </nav> : null}
    {intelligence ? <section aria-label="Central de inteligência de mídia" className="mediaIntelligence">
      <div className="mediaAnalysisHead"><h2>Inteligência de mídia</h2><p>Diagnóstico das campanhas e oportunidades de mercado, em um único lugar.</p></div>
      {canManage && clientId ? <MuseCampaignAnalysis key={clientId} clientId={clientId} /> : null}
      <details className="mediaCreateBrief"><summary>Inteligência de mercado e concorrência</summary>
      <IntelInsightsPanel module="midia_on" title="Inteligência de mercado para as campanhas" canGenerate={canManage}
        description="Desempenho das campanhas cruzado com o que o mercado e os concorrentes estão fazendo: criativos, palavras-chave, posicionamento, testes e landing pages. Tudo vira rascunho; orçamento e campanhas nunca mudam sozinhos." />
      </details>
    </section> : null}
    {!canManage ? <IntelInsightsPanel module="midia_on" title="Inteligência de mercado para as campanhas" canGenerate={canManage}
        description="Desempenho das campanhas cruzado com o que o mercado e os concorrentes estão fazendo: criativos, palavras-chave, posicionamento, testes e landing pages. Tudo vira rascunho; orçamento e campanhas nunca mudam sozinhos." /> : null}
    {!planning && !intelligence ? <>
      {canManage ? <div className="mediaWorkspaceIntro"><div><h2>Operação de campanhas</h2><p>Acompanhe os anúncios e gerencie suas plataformas de mídia paga.</p></div><button type="button" className="ds-button" onClick={() => setTab("inteligencia")}>Ver inteligência</button></div> : null}
      {canManageCampaigns ? <section className="mediaCreate">
        <div className="mediaCreateBar">
          <div><strong>Nova campanha</strong><p>Escolha o canal e prepare um rascunho para revisar antes de publicar.</p></div>
          <button type="button" className="ds-button" aria-expanded={building}
            onClick={() => { setBuilding(!building); setCreationChannel(null); }}>
            {building ? "Fechar criação" : "Criar campanha"}
          </button>
        </div>
        {building ? <>
          <div className="mediaCreateChannels" role="group" aria-label="Escolha a plataforma">
            {canManage ? <button type="button" className="ds-button" aria-pressed={creationChannel === "meta"}
              onClick={() => setCreationChannel("meta")}>Meta Ads</button> : null}
            <button type="button" className="ds-button" aria-pressed={creationChannel === "google"}
              onClick={() => setCreationChannel("google")}>Google Ads</button>
          </div>
          <div className="mediaOtherChannels">
            <h3>TikTok, Pinterest e LinkedIn</h3>
            <p>Conecte as contas para consultar o desempenho pago. A criação de campanhas no Mugoverso está disponível para Meta Ads e Google Ads.</p>
            <div className="mediaCreateChannels">
              {([{ label: "TikTok", route: "tiktok" }, { label: "Pinterest", route: "pinterest" },
                { label: "LinkedIn", route: "linkedin" }] as const).map(({ label, route }) => (
                <div key={route} className="mediaChannelLinks">
                  <strong>{label}</strong>
                  {canView(route) ? <a className="ds-link" href={getPathForRoute(route)}>Ver desempenho</a> : null}
                  {canView("integrations") ? <a className="ds-link"
                    href={`${getPathForRoute("integrations")}?channel=${route}`}>Gerenciar conexão</a> : null}
                </div>
              ))}
            </div>
          </div>
          {creationChannel ? <>
            <details className="mediaCreateBrief"><summary>Usar briefing existente</summary>
              <MediaCampaignHub
                briefs={mediaBriefs} selectedId={selectedBriefId} loading={briefsLoading} error={briefsError}
                canManage={canManage} busy={Boolean(busy)} onSelect={setSelectedBriefId}
                onRefresh={() => void loadCampaignBriefs()} onEditBrief={() => navigateToAppRoute("briefing")}
                onMeta={prepareBriefForMeta} onGoogle={prepareBriefForGoogle} channel={creationChannel}
              />
            </details>
            <div className="mediaAdCreation" id="media-campaign-builder">
              {creationChannel === "meta" && canManage
                ? <MetaAdsPanel month={month} objective={objective} daysLeft={strategy?.days || 14} request={prepare} />
                : <GoogleAdsPanel request={googlePrepare} />}
            </div>
          </> : null}
        </> : null}
      </section> : null}
      {canManage ? <MediaClientCampaigns onManage={() => { setPrepare(null); setBuilding(true); setCreationChannel("meta"); }} onIntelligence={() => setTab("inteligencia")} /> : null}
      <MediaNow showRecommendations={false} googleOnly={canManage}
        reportLink={canView("google") ? <a className="ds-button" href={getPathForRoute("google")}>Relatório do Google</a> : null}
        history={canManage ? undefined : <MediaLiveCampaigns defaultFilter="encerrada" fixedFilter title="Campanhas encerradas na Meta" />} />
    </> : null}
    {planning && experienceMode === "technical" ? <MediaLiveRead onData={setLiveRead} /> : null}
    {planning ? <>
    <div className="mediaWorkspaceIntro"><div><h2>Estratégia e investimento</h2><p>Defina o orçamento, os objetivos e a distribuição de mídia do mês.</p></div><button type="button" className="ds-button" onClick={() => setTab("inteligencia")}>Consultar inteligência</button></div>
    <section className="mediaPlanSummary" aria-label="Resumo do planejamento">
      <div><span>Investimento do plano</span><strong>{strategy ? money(budget) : "—"}</strong><small>{monthLabel} · {strategy ? "Verba da estratégia atual" : "Sem estratégia carregada"}</small></div>
      <div><span>Objetivo selecionado</span><strong>{OBJECTIVES[objective]}</strong><small>Direcionamento da estratégia</small></div>
      <div><span>Situação do plano</span><strong>{plan ? plan.status === "aprovado" ? "Aprovado" : "Rascunho" : "Não salvo"}</strong><small>{plan ? "Último plano registrado" : "Defina os parâmetros para começar"}</small></div>
    </section>
    <details className="mediaPlanContext"><summary>Metas da empresa e indicadores atuais</summary>
      <MediaKpiStrip onOpen={(target) => { navigateToAppRoute(target); window.dispatchEvent(new PopStateEvent("popstate", { state: window.history.state })); }} />
      <MediaGoals onOpenPlanning={() => { requestGoalsSection(); navigateToAppRoute("planning"); window.dispatchEvent(new PopStateEvent("popstate", { state: window.history.state })); }} />
    </details>
    <div className="mediaExperienceSwitch" role="group" aria-label="Modo de visualização">
      <button type="button" className={`mediaExperienceButton is-simple ${experienceMode === "simple" ? "is-active" : ""}`}
        aria-pressed={experienceMode === "simple"} onClick={() => setExperienceMode("simple")}><strong>Visão executiva</strong><small>Resultados, prioridades e decisões</small></button>
      <button type="button" className={`mediaExperienceButton is-technical ${experienceMode === "technical" ? "is-active" : ""}`}
        aria-pressed={experienceMode === "technical"} onClick={() => setExperienceMode("technical")}><strong>Análise técnica</strong><small>Parâmetros, cenários e diagnóstico detalhado</small></button>
    </div>
    {canManage && experienceMode === "technical" ? <BrandContextPanel clientId={getActiveClientId()} /> : null}

    {canManage && experienceMode === "technical" ? <p className="ds-footnote mediaModeNote">{distribution === "equilibrado" ? "Equilibrado: Meta e Google sempre recebem ao menos 20% da verba; canal sem histórico entra como teste estimado." : "Hiperfoco: a verba vai para onde os dados mostram mais retorno; canal sem histórico fica de fora."}</p> : null}
    {canManage && experienceMode === "technical" ? <section className="mediaControls mediaPlanControls" aria-label="Parâmetros da estratégia">
      <div className="mediaPlanControlTitle"><h3>Parâmetros do mês</h3><p>Escolha o objetivo, informe a verba e defina as metas antes de gerar a estratégia.</p></div>
      <div><span className="mediaControlLabel">Objetivo</span>
        <SegmentedControl ariaLabel="Objetivo" value={objective} onSelect={(id) => pickObjective(id as Objective)}
          options={(Object.keys(OBJECTIVES) as Objective[]).map((o) => ({ id: o, label: readyByObjective.has(o) ? `${OBJECTIVES[o]} ✓` : OBJECTIVES[o] }))} />
        <small className="mediaReadyNote">{readyByObjective.size ? `${readyByObjective.size} de ${Object.keys(OBJECTIVES).length} estratégias prontas para ${monthLabel} (✓). Escolha o objetivo para revisar, ajuste o que não concordar e salve o plano.`
          : "As estratégias do mês são geradas sozinhas no dia 1. Para gerar agora, escolha o objetivo e clique em Gerar estratégia."}</small></div>
      <div><span className="mediaControlLabel">Distribuição</span>
        <SegmentedControl ariaLabel="Distribuição" value={distribution} onSelect={(id) => setDistribution(id as Distribution)} options={(Object.keys(DISTRIBUTIONS) as Distribution[]).map((d) => ({ id: d, label: DISTRIBUTIONS[d] }))} /></div>
      <label>Margem de contribuição <small>(opcional, %)</small><input type="number" min={2} max={95} step={1} value={margin} placeholder="ex.: 40" onChange={(e) => setMargin(e.target.value)} /></label>
      <label>Verba definida <small>(opcional, R$)</small><input type="number" min={0} step={100} value={customBudget} placeholder="deixe vazio para recomendar" onChange={(e) => setCustomBudget(e.target.value)} /></label>
      <div className="mediaObjectiveParameters" aria-label={`Metas de ${OBJECTIVES[objective]}`}>
        <span className="mediaControlLabel">Meta e indicadores de {OBJECTIVES[objective]}</span>
        <div>{OBJECTIVE_PARAMETER_FIELDS[objective].map((field) => <label key={field.key}>{field.label} <small>({field.hint})</small>
          <input data-objective-parameter={field.key} type="number" min={field.min} max={field.max} step={field.step || 1}
            value={objectiveParameters[objective][field.key] ?? ""} placeholder="opcional"
            onChange={(e) => setObjectiveParameters((all) => ({ ...all, [objective]: { ...all[objective],
              [field.key]: e.target.value === "" ? undefined : Number(e.target.value) } }))} />
        </label>)}</div>
      </div>
      <label className="mediaBriefing">O que precisamos neste mês <small>(briefing da conta: lançamentos, promoções, foco, campanhas, teto de verba)</small>
        <textarea rows={3} maxLength={2000} value={briefing} onChange={(e) => setBriefing(e.target.value)}
          placeholder="Ex.: lançamento da linha Âmbar dia 10; foco em Google para captar demanda; pausar a Prospecção até trocar o criativo; no máximo R$ 8 mil no mês." />
        <small className="mediaBriefingCount">{briefing.length}/2000</small></label>
      <button type="button" className="ds-button is-primary" disabled={Boolean(busy)} onClick={() => void generate()}>{busy === "generate" ? "Calculando estratégia… (até 1 min)" : strategy ? "Recalcular estratégia" : "Gerar estratégia"}</button>
    </section> : null}

    {error ? <p role="alert" className="studioError">{error}</p> : null}
    {view ? <div className="mediaSource">
      <span>{view.source === "plan" ? `Exibindo o plano ${plan?.status === "aprovado" ? "aprovado" : "salvo"}${plan?.updated_at ? ` em ${stamp(plan.updated_at)}` : ""}.`
        : `Exibindo a estratégia gerada em ${view.generatedAt ? stamp(view.generatedAt) : "agora"}${view.saved ? "" : " · ainda não salva como plano"}.`}</span>
      {history.length ? <label>Histórico<select value="" disabled={Boolean(busy)} onChange={(e) => { if (e.target.value) void openHistory(e.target.value); }}>
        <option value="">Abrir outra estratégia…</option>
        {history.map((h) => <option key={h.id} value={h.id}>{stamp(h.created_at)} · {OBJECTIVES[h.objective]} · {money(h.budget)}{h.headline ? ` · ${h.headline.slice(0, 60)}` : ""}</option>)}
      </select></label> : null}
    </div> : null}
    {autoMade && view?.source === "new" ? <p className="ds-footnote mediaAutoNote">A IA já montou esta estratégia com os dados dos últimos 90 dias. Ajuste a verba, os canais e as campanhas e salve o plano, ou mude o objetivo e o briefing e clique em Recalcular para fazer do seu jeito.</p> : null}
    {view && "history_warning" in view.strategy && view.strategy.history_warning ? <p role="alert" className="studioError">{view.strategy.history_warning} A estratégia está na tela, mas só fica gravada se você salvar o plano.</p> : null}
    {!strategy && busy === "generate" && autoMade ? <div className="ds-notice"><p className="ds-noticeTitle">A IA está montando a estratégia de {monthLabel}…</p>
      <p className="ds-noticeText">Usa Meta Ads, Google Ads, a meta do mês e o calendário editorial. Leva até 1 minuto.</p></div> : null}
    {!strategy && !busy ? <div className="ds-notice"><p className="ds-noticeTitle">{plan ? "Plano salvo sem estratégia detalhada." : `Nenhuma estratégia para ${monthLabel} ainda.`}</p>
      <p className="ds-noticeText">{canManage
        ? experienceMode === "simple"
          ? "Abra a Análise técnica para escolher o objetivo e os parâmetros. Nenhuma geração será iniciada até você solicitar."
          : "Escolha o objetivo e clique em Gerar estratégia. O cálculo usa os últimos 90 dias de Meta Ads e Google Ads, a meta do mês e o calendário editorial."
        : "A equipe ainda não publicou a estratégia deste mês."}</p>
      {canManage && experienceMode === "simple" ? <button type="button" className="ds-button is-primary" onClick={() => setExperienceMode("technical")}>Preparar minha primeira análise</button> : null}</div> : null}

    {strategy && simpleView && experienceMode === "simple" ? <>
      <section className="mediaPlanContext"><h3>Distribuição do investimento</h3>{(Object.keys(allocation) as Channel[]).map(channel => <div className="mediaPlanAllocation" key={channel}><div><strong>{CHANNELS[channel]}</strong><span>{money(allocation[channel] || 0)}</span></div><progress max={100} value={budget > 0 ? Math.max(0, Math.min(100, (allocation[channel] || 0) / budget * 100)) : 0}/></div>)}
      <div className="mediaWorkspaceIntro"><button type="button" className="ds-button" onClick={() => setExperienceMode("technical")}>Revisar verba e estratégia</button>{canManageCampaigns ? <button type="button" className="ds-button is-primary" onClick={() => { setTab("agora"); setBuilding(true); setCreationChannel(null); }}>Criar campanha</button> : null}</div></section>
      <SimpleMediaOverview view={simpleView} live={liveRead} />
    </> : null}

    {strategy && scenario && result && experienceMode === "technical" ? <>
      {strategy.objective_projection?.message ? <p className={`mediaEstimate ${strategy.objective_projection.status === "declared_only" ? "is-limited" : ""}`}>
        {strategy.objective_projection.message}</p> : null}
      {strategy.briefing?.text ? <section className="ds-section mediaBriefingApplied" aria-labelledby="media-briefing">
        <h2 id="media-briefing" className="ds-sectionTitle">Briefing do mês</h2>
        <blockquote>{strategy.briefing.text}</blockquote>
        {strategy.briefing.applied.length ? <><p className="ds-caption">Como o briefing virou número:</p>
          <ul className="mediaList">{strategy.briefing.applied.map((a) => <li key={a}>{a}</li>)}</ul></>
          : <p className="ds-caption">{strategy.briefing.error ? "Não consegui interpretar o briefing agora; ele orientou só a leitura estratégica." : "O briefing orientou a leitura estratégica; nenhuma instrução numérica (data, campanha, canal ou teto) foi identificada."}</p>}
      </section> : null}

      {narrative ? <section className="ds-section mediaThesis">
        <p className="ds-headline">{narrative.headline}</p>
        <p>{narrative.thesis}</p>
      </section> : strategy.narrative_error ? <p className="ds-footnote">Leitura da IA indisponível agora ({strategy.narrative_error}). Os números abaixo valem normalmente.</p> : null}

      <section className="ds-section">
        <div className="mediaHero">
          <HeroFigure value={money(budget)} rawValue={budget} label={`de verba para ${monthLabel}${edited ? " (divisão ajustada)" : ` · ${scenario.label.toLowerCase()}`}`}
            delta={ritmo && scenario.key !== "ritmo_atual" ? <Delta change={changePct(budget, ritmo.budget)} reference="ritmo atual" showReference sentiment="neutral" /> : undefined} />
          <div className="ds-kpis">
            <KpiFigure label={metric === "revenue" ? "Receita atribuída projetada" : `${strategy.metric_label} projetadas`} value={metricValue(metric, result.totals[metric])}
              delta={ritmo ? <Delta change={changePct(result.totals[metric], ritmo.result.totals[metric])} reference="ritmo atual" /> : null} />
            <KpiFigure label="ROAS projetado" value={ratio(result.totals.roas)} delta={ritmo ? <Delta change={changePct(result.totals.roas, ritmo.result.totals.roas)} reference="ritmo atual" /> : null} />
            <KpiFigure label="Custo por conversão" value={money(result.totals.cpa)} delta={ritmo ? <Delta change={changePct(result.totals.cpa, ritmo.result.totals.cpa)} reference="ritmo atual" sentiment="lower-is-better" /> : null} />
            <KpiFigure label="Conversões projetadas" value={num(result.totals.conversions)} delta={null} />
            {!edited && scenario.marginal_roas != null ? <KpiFigure label="Retorno do próximo R$ 1" value={money(scenario.marginal_roas, 2)} delta={null} /> : null}
          </div>
        </div>
        {strategy.goal_revenue ? <p className="ds-footnote">Meta de faturamento do mês: {money(strategy.goal_revenue)}. Faturamento da loja nos últimos 30 dias: {money(strategy.store.revenue)} com {money(strategy.store.investment)} em mídia.</p> : null}
      </section>

      <section className="ds-section" aria-labelledby="media-scenarios">
        <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-scenarios" className="ds-sectionTitle">Cenários de verba</h2>
          <p className="ds-caption">Cada cenário divide a verba pela curva de retorno medida em cada canal.</p></div></div>
        <div className="mediaScenarioGrid" role="radiogroup" aria-label="Cenário">
          {view!.scenarios.map((s) => <button key={s.key} type="button" role="radio" aria-checked={s.key === selected} className={`mediaScenarioCard ${s.key === selected ? "is-selected" : ""}`} onClick={() => pickScenario(s.key)} disabled={view!.saved && !canManage}>
            <span className="mediaScenarioName">{s.label}{s.key === strategy.recommended ? <em>recomendado</em> : null}</span>
            <strong>{money(s.budget)}</strong>
            <span>{metricValue(metric, s.result.totals[metric])} · ROAS {ratio(s.result.totals.roas)} · CPA {money(s.result.totals.cpa)}</span>
            <small>{s.why}</small>
          </button>)}
        </div>
      </section>

      <section className="ds-section" aria-labelledby="media-split">
        <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-split" className="ds-sectionTitle">Divisão por canal</h2>
          <p className="ds-caption">{edited ? "Divisão ajustada: a projeção foi recalculada pelas mesmas curvas." : "Divisão que maximiza o resultado do objetivo."}</p></div>
          {edited ? <button type="button" className="ds-link" onClick={() => setAllocation(scenario.allocation)}>Voltar à divisão recomendada</button> : null}</div>
        <ol className="mediaSplit">{(Object.keys(allocation) as Channel[]).map((c) => {
          const out = result.channels[c]; const pct = budget ? (allocation[c] || 0) / budget : 0; const role = roles.get(c);
          return <li key={c}>
            <div className="mediaSplitHead"><span className="mediaDot" style={{ background: CHANNEL_COLOR[c] }} /><strong>{CHANNELS[c]}</strong>
              <span className="mediaSplitValue">{money(allocation[c])} <small>{percent(pct, 0)}</small></span></div>
            <span className="ds-rankBar" aria-hidden="true"><span style={{ width: `${Math.max(pct * 100, 2)}%`, background: CHANNEL_COLOR[c], opacity: 0.8 }} /></span>
            <p className="ds-caption">{metricValue(metric, out?.[metric])} · ROAS {ratio(out?.roas)} · CPA {money(out?.cpa)} · CPM {money(out?.cpm)}
              {scenario.change_vs_current[c] != null && !edited ? ` · ${scenario.change_vs_current[c]! > 0 ? "+" : ""}${num(scenario.change_vs_current[c], 0)}% vs hoje` : ""}</p>
            {strategy.channel_kind?.[c] === "referencia" && strategy.reference_inputs?.[c] ? <p className="mediaEstimate"><b>Estimativa (sem histórico).</b> CPM {money(strategy.reference_inputs[c]!.cpm)} e CTR {percent(strategy.reference_inputs[c]!.ctr)} de referência de mercado;
              conversão {percent(strategy.reference_inputs[c]!.cvr)} ({strategy.reference_inputs[c]!.cvr_source}){strategy.reference_inputs[c]!.ticket ? `; ticket ${money(strategy.reference_inputs[c]!.ticket)} (${strategy.reference_inputs[c]!.ticket_source})` : ""}.</p> : null}
            {role ? <p className="mediaRole"><b>{role.role}.</b> {role.rationale}</p> : null}
            {canManage ? <div className="mediaAdjust">
              {Object.keys(allocation).length > 1 ? <label className="mediaSlider">Participação
                <input type="range" min={0} max={100} step={1} value={Math.round(pct * 100)} onChange={(e) => setShare(c, Number(e.target.value))} /></label> : null}
              <label className="mediaMoney">R$<input type="number" min={0} step={50} value={Math.round(allocation[c] || 0)} onChange={(e) => setChannelBudget(c, Number(e.target.value))} aria-label={`Verba do ${CHANNELS[c]}`} /></label>
            </div> : null}
          </li>;
        })}</ol>
        {tooLow.length ? <p role="alert" className="studioError">{tooLow.map((c) => CHANNELS[c]).join(" e ")} abaixo de {money(MIN_DAILY)} por dia. Aumente a participação ou zere o canal antes de salvar.</p> : null}
      </section>

      <section className="ds-section" aria-labelledby="media-curve">
        <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-curve" className="ds-sectionTitle">Curva de retorno</h2>
          <p className="ds-caption">Quanto cada canal devolve em {strategy.metric_label} conforme a verba do mês. O ponto é a verba planejada.</p></div></div>
        <CurveChart strategy={strategy} allocation={allocation} />
        <ul className="mediaCurveNotes">{(Object.keys(strategy.curves) as Channel[]).map((c) => { const cv = strategy.curves[c]![metric];
          return <li key={c}><span className="mediaDot" style={{ background: CHANNEL_COLOR[c] }} />{CHANNELS[c]}: elasticidade {ratio(cv.b)} ({cv.fit === "medida" ? `medida em ${cv.points} semanas` : cv.fit === "referencia" ? "referência, canal sem histórico" : "estimada, pouca variação de verba no histórico"}).</li>; })}</ul>
      </section>

      <section className="ds-section" aria-labelledby="media-diagnosis">
        <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-diagnosis" className="ds-sectionTitle">Diagnóstico</h2>
          <p className="ds-caption">Últimos 30 dias em relação aos 30 anteriores.</p></div></div>
        {activeDiagnosis.map((d) => <div key={d.channel} className="mediaDiag">
          <h3><span className="mediaDot" style={{ background: CHANNEL_COLOR[d.channel] }} />{d.label} <small>{CONFIDENCE[d.confidence]}</small></h3>
          <div className="ds-kpis">
            <KpiFigure label="Investimento" value={money(d.recent.spend)} delta={<Delta change={d.changes.spend} sentiment="neutral" />} />
            <KpiFigure label="ROAS" value={ratio(d.recent.roas)} delta={<Delta change={d.changes.roas} />} />
            <KpiFigure label="CPA" value={money(d.recent.cpa)} delta={<Delta change={d.changes.cpa} sentiment="lower-is-better" />} />
            <KpiFigure label="CPM" value={money(d.recent.cpm)} delta={<Delta change={d.changes.cpm} sentiment="lower-is-better" />} />
            <KpiFigure label="CTR" value={percent(d.recent.ctr, 2)} delta={<Delta change={d.changes.ctr} />} />
          </div>
        </div>)}
        {strategy.findings.length ? <ul className="mediaFindings">{strategy.findings.map((f) => <li key={f.text} className={`is-${f.level}`}>{f.text}</li>)}</ul> : null}
      </section>

      <section className="ds-section" aria-labelledby="media-campaigns">
        <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-campaigns" className="ds-sectionTitle">O que fazer em cada campanha</h2>
          <p className="ds-caption">Últimos 30 dias, comparando cada campanha com a média do próprio canal.{strategy.waste ? ` ${money(strategy.waste)} foram para campanhas sem conversão.` : ""}</p></div></div>
        {campaigns.length ? <div className="ds-tableWrap"><table className="ds-table mediaCampaigns">
          <thead><tr><th>Campanha</th><th>Ação</th><th>Verba planejada</th><th>Investido (30 dias)</th><th>ROAS</th><th>CPA</th><th>Por quê</th></tr></thead>
          <tbody>{campaigns.map((r, i) => <tr key={`${r.channel}:${r.campaign}`} className={r.action === "pausar" || (!r.planned_budget && !r.boost) ? "is-muted" : ""}>
            <td><span className="mediaDot" style={{ background: CHANNEL_COLOR[r.channel] }} />{r.campaign}{r.suggested ? <em className="mediaTag">nova</em> : null}{r.edited ? <em className="mediaTag is-edited">ajustada</em> : null}
              {notesByCampaign.get(r.campaign) ? <span className="ds-tableSub">{notesByCampaign.get(r.campaign)}</span> : null}
              {r.learning ? <span className="ds-tableSub mediaLearning">↺ {r.learning}</span> : null}</td>
            <td>{canManage && !r.boost ? <select className={`mediaAction is-${r.action}`} value={r.action} onChange={(e) => editCampaign(i, { action: e.target.value as Action })}>
              {(Object.keys(ACTIONS) as Action[]).filter((a) => a !== "impulsionar").map((a) => <option key={a} value={a}>{ACTIONS[a]}</option>)}</select>
              : <span className={`mediaAction is-${r.action}`}>{ACTIONS[r.action]}</span>}</td>
            <td>{canManage && !r.boost && r.action !== "pausar" ? <input className="mediaCampaignBudget" type="number" min={0} step={50} value={Math.round(r.planned_budget)} aria-label={`Verba de ${r.campaign}`}
              onChange={(e) => editCampaign(i, { planned_budget: Math.max(0, Number(e.target.value)) })} /> : money(r.planned_budget)}
              {r.planned_budget > 0 && strategy ? <span className="ds-tableSub">{money(r.planned_budget / strategy.days)}/dia</span> : null}</td>
            <td>{r.suggested || r.boost ? "—" : money(r.spend)}</td><td>{ratio(r.roas)}</td><td>{money(r.cpa)}</td><td className="mediaWhy">{r.why}
              {canManage && r.channel === "meta" && !r.boost && r.action !== "pausar" ? <button type="button" className="ds-link mediaPrepareMeta"
                onClick={() => { setPrepare({ nonce: Date.now(), campaign: { campaign: r.campaign, action: r.action, why: r.why, planned_budget: r.planned_budget } });
                  setBuilding(true); setCreationChannel("meta"); setTab("agora"); }}>Preparar rascunho no Meta Ads →</button> : null}</td></tr>)}</tbody></table></div>
          : <p className="ds-emptyLine">Sem campanhas com investimento relevante nos últimos 30 dias.</p>}
        {campaigns.length ? <p className="ds-footnote">{(Object.keys(allocation) as Channel[]).map((c) => `${CHANNELS[c]}: campanhas ${money(planned[c] || 0)} de ${money(allocation[c])}`).join(" · ")}.
          {" "}O que você ajustar aqui vira aprendizado: no próximo plano, cada campanha é comparada com a decisão e a verba definidas agora.</p> : null}
        {mismatch.length ? <p role="alert" className="studioError">A soma das campanhas não bate com a verba de {mismatch.map((c) => CHANNELS[c]).join(" e ")}. Ajuste as verbas ou a divisão por canal.</p> : null}
        {lowCampaigns.length ? <p role="alert" className="studioError">{lowCampaigns.map((c) => c.campaign).join(", ")} abaixo de {money(MIN_DAILY)} por dia. Aumente a verba ou pause.</p> : null}
      </section>

      <section className="ds-section" aria-labelledby="media-weeks">
        <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-weeks" className="ds-sectionTitle">Calendário de investimento</h2>
          <p className="ds-caption">A verba sobe nas semanas que antecedem as datas comerciais do mês.</p></div></div>
        <ol className="mediaWeeks">{strategy.weeks.map((w) => { const max = Math.max(...strategy.weeks.map((x) => x.daily), 1);
          return <li key={w.start} className={`is-${w.phase}`}>
            <span className="mediaWeekRange">{shortDate(w.start)} – {shortDate(w.end)}</span>
            <span className="mediaWeekBar"><span style={{ width: `${(w.daily / max) * 100}%` }} /></span>
            <span className="mediaWeekValue">{money(w.budget)} <small>{money(w.daily)}/dia</small></span>
            <span className="mediaWeekPhase">{PHASE[w.phase]}{w.dates.length ? ` · ${w.dates.join(", ")}` : ""}{w.prepares.length ? ` · prepara ${w.prepares.join(", ")}` : ""}</span>
          </li>; })}</ol>
      </section>

      <section className="ds-section" aria-labelledby="media-boosts">
        <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-boosts" className="ds-sectionTitle">Impulsionamento dos posts do calendário</h2>
          <p className="ds-caption">{strategy.boosts.posts.length ? `${money(strategy.boosts.pool)} da verba de Meta (${percent(strategy.boosts.share, 0)}) reservados para impulsionar as pautas com mais chance de resultado, sempre com no mínimo ${money(MIN_DAILY)} por dia.` : strategy.boosts.note}</p></div>
          <button type="button" className="ds-link" onClick={() => navigateToAppRoute("calendar")}>Abrir calendário</button></div>
        {strategy.boosts.posts.length ? <div className="ds-tableWrap"><table className="ds-table">
          <thead><tr><th>Post</th><th>Publica</th><th>Impulsionar</th><th>Verba</th><th>Por dia</th><th>Impressões estimadas</th></tr></thead>
          <tbody>{strategy.boosts.posts.map((b) => <tr key={b.item_id}>
            <td>{b.title}<span className="ds-tableSub">{b.format} · {b.why}</span></td>
            <td>{shortDate(b.posted)}</td><td><b>{shortDate(b.start)}</b> a {shortDate(b.end)}</td><td>{money(b.budget)}</td><td>{money(b.daily)}</td><td>{num(b.impressions)}</td></tr>)}</tbody></table></div> : null}
      </section>

      <section className="ds-section" aria-labelledby="media-guardrails">
        <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-guardrails" className="ds-sectionTitle">Limites para a operação</h2>
          <p className="ds-caption">{strategy.margin ? `Com margem de ${percent(strategy.margin, 0)}, o ROAS de equilíbrio é ${ratio(1 / strategy.margin)}.` : "Informe a margem de contribuição para calcular o ROAS de equilíbrio."}</p></div></div>
        <div className="ds-tableWrap"><table className="ds-table">
          <thead><tr><th>Canal</th><th>Verba diária</th><th>CPA alvo</th><th>CPA máximo</th><th>ROAS alvo</th><th>ROAS mínimo</th></tr></thead>
          <tbody>{strategy.guardrails.map((g) => <tr key={g.channel}><td>{g.label}</td><td>{money(g.daily_budget)}</td><td>{money(g.target_cpa)}</td><td>{money(g.max_cpa)}</td><td>{ratio(g.target_roas)}</td><td>{ratio(g.min_roas)}</td></tr>)}</tbody></table></div>
        {strategy.guardrails[0] ? <p className="ds-footnote">{strategy.guardrails[0].rule}</p> : null}
      </section>

      {narrative && (narrative.next_7_days.length || narrative.creative_guidance.length || narrative.risks.length) ? <section className="ds-section mediaColumns">
        {narrative.next_7_days.length ? <div><h2 className="ds-sectionTitle">Próximos 7 dias</h2><ol className="mediaList">{narrative.next_7_days.map((x) => <li key={x}>{x}</li>)}</ol></div> : null}
        {narrative.creative_guidance.length ? <div><h2 className="ds-sectionTitle">Criativos</h2><ul className="mediaList">{narrative.creative_guidance.map((x) => <li key={x}>{x}</li>)}</ul></div> : null}
        {narrative.risks.length ? <div><h2 className="ds-sectionTitle">Riscos</h2><ul className="mediaList">{narrative.risks.map((x) => <li key={x}>{x}</li>)}</ul></div> : null}
      </section> : null}

      {canManage ? <section className="ds-section mediaSave">
        <label>Observações do plano<textarea rows={2} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Ofertas, lançamentos, restrições do cliente…" /></label>
        <div className="mediaSaveActions">
          {saved ? <span className="studioOk">{saved}</span> : null}
          <button type="button" className="ds-button" disabled={Boolean(busy) || blocked} onClick={() => void save("rascunho")}>Salvar rascunho</button>
          <button type="button" className="ds-button is-primary" disabled={Boolean(busy) || blocked} onClick={() => void save("aprovado")}>{busy === "save" ? "Salvando…" : "Aprovar plano"}</button>
        </div>
      </section> : null}

      <details className="ds-footnote mediaMethod"><summary>Como a estratégia é calculada</summary><p>{strategy.method}</p>
        <p>Janela analisada: {shortDate(strategy.window.start)} a {shortDate(strategy.window.end)}.</p></details>
    </> : null}

    {experienceMode === "technical" && tracking && tracking.channels.length ? <section className="ds-section" aria-labelledby="media-tracking">
      <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-tracking" className="ds-sectionTitle">Planejado x realizado</h2>
        <p className="ds-caption">Até {tracking.through ? shortDate(tracking.through) : "—"} · {tracking.elapsed_days} de {tracking.days_in_month} dias.</p></div></div>
      <div className="ds-tableWrap"><table className="ds-table">
        <thead><tr><th>Canal</th><th>Planejado</th><th>Esperado até hoje</th><th>Investido</th><th>Projeção do mês</th><th>Ritmo</th><th>CPA (alvo)</th><th>ROAS (alvo)</th></tr></thead>
        <tbody>{tracking.channels.map((r) => <tr key={r.channel}><td>{r.label}</td><td>{money(r.planned_spend)}</td><td>{money(r.expected_to_date)}</td><td>{money(r.spent)}</td><td>{money(r.projected_spend)}</td>
          <td className={r.pace == null ? "" : r.pace > 1.1 ? "is-over" : r.pace < 0.9 ? "is-under" : "is-ok"}>{r.pace == null ? "—" : `${num(r.pace * 100)}%`}</td>
          <td className={r.cpa != null && r.target_cpa != null && r.cpa > r.target_cpa * 1.3 ? "is-over" : ""}>{money(r.cpa)} <small>({money(r.target_cpa)})</small></td>
          <td>{ratio(r.roas)} <small>({ratio(r.target_roas)})</small></td></tr>)}</tbody></table></div>
    </section> : null}
    </> : null}
  </div></Shell>;
}

function SimpleCampaignCard({ item, showDecisionReason = false }: { item: SimpleMediaCampaign; showDecisionReason?: boolean }) {
  return <article className="mediaSimpleCampaign">
    <div><span className="mediaSimpleChannel">{item.channel}</span><h3>{item.campaign}</h3></div>
    <ul>{item.facts.map((fact) => <li key={fact}>{fact}</li>)}</ul>
    {showDecisionReason ? <p><b>Motivo da revisão:</b> {item.decisionReason}</p> : null}
  </article>;
}

function LiveNotes({ notes }: { notes: LiveReadNote[] }) {
  return <ul className="mediaSimpleReasons">{notes.map((n) => <li key={`${n.id}:${n.texto}`}><b>{n.campanha}</b> <small>({n.canal})</small>: {n.texto}</li>)}</ul>;
}

function SimpleMediaOverview({ view, live }: { view: ReturnType<typeof buildSimpleMediaView>; live?: LiveRead | null }) {
  const supportedExplanations = view.wins.filter((item) => item.explanation);
  const liveWhy = live?.explicacoes || [];
  const liveImprove = live?.melhorias || [];
  return <div className="mediaSimpleView" aria-label="Resumo executivo do desempenho">
    <section className="ds-section mediaSimpleHero" aria-labelledby="media-simple-summary">
      <span className="mediaSimpleEyebrow">Seu marketing em 1 minuto</span>
      <h2 id="media-simple-summary">Resultados do período</h2><p>{view.summary}</p>
      <p className="ds-caption">Dados observados em mídia paga · período {view.period}</p>
      <div className="mediaSimpleMetrics">{view.metrics.map((metric) => <div key={metric.label} className="mediaSimpleMetric">
        <span>{metric.label}</span><strong>{metric.value}</strong>{metric.explanation ? <small>{metric.explanation}</small> : null}
      </div>)}</div>
      {view.dataLimitation ? <p className="mediaSimpleLimitation">{view.dataLimitation}</p> : null}
    </section>

    <section className="ds-section" aria-labelledby="media-simple-wins">
      <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-simple-wins" className="ds-sectionTitle">O que deu certo?</h2>
        <p className="ds-caption">Até três campanhas comparáveis pelo objetivo selecionado.</p></div></div>
      {view.wins.length ? <div className="mediaSimpleGrid">{view.wins.map((item) => <SimpleCampaignCard key={`${item.channel}:${item.campaign}`} item={item} />)}</div>
        : <p className="mediaSimpleLimitation">{view.winsLimitation || "Não há evidência suficiente para destacar uma campanha neste período."}</p>}
    </section>

    <section className="ds-section" aria-labelledby="media-simple-why">
      <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-simple-why" className="ds-sectionTitle">O que pode explicar os resultados?</h2>
        <p className="ds-caption">{liveWhy.length ? "Leitura da IA das campanhas no ar (Meta e Google). Sinais, não prova de causa." : "Os dados mostram sinais; não provam causalidade."}</p></div></div>
      {liveWhy.length ? <LiveNotes notes={liveWhy.slice(0, 3)} /> : supportedExplanations.length ? <ul className="mediaSimpleReasons">{supportedExplanations.map((item) => <li key={`${item.channel}:${item.campaign}`}><b>{item.campaign}:</b> {item.explanation}</li>)}</ul>
        : <p className="mediaSimpleLimitation">Os dados disponíveis mostram desempenho, mas não trazem evidência suficiente para explicar por que ele ocorreu.</p>}
    </section>

    <section className="ds-section" aria-labelledby="media-simple-improve">
      <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-simple-improve" className="ds-sectionTitle">O que pode melhorar?</h2>
        <p className="ds-caption">{liveImprove.length ? "Da leitura da IA das campanhas no ar, em ordem de impacto." : "Campanhas marcadas pela análise atual para revisão ou otimização."}</p></div></div>
      {liveImprove.length ? <LiveNotes notes={liveImprove.slice(0, 3)} /> : view.improvements.length ? <div className="mediaSimpleGrid">{view.improvements.map((item) => <SimpleCampaignCard key={`${item.channel}:${item.campaign}`} item={item} showDecisionReason />)}</div>
        : <p className="mediaSimpleLimitation">Nenhuma campanha foi marcada para revisão com os dados disponíveis.</p>}
    </section>

    <section className="ds-section mediaSimpleNext" aria-labelledby="media-simple-next">
      <div className="ds-sectionHead"><div className="ds-sectionHeadText"><h2 id="media-simple-next" className="ds-sectionTitle">O que fazer agora?</h2>
        <p className="ds-caption">Recomendações já produzidas pela análise técnica existente, sem nova chamada de IA.</p></div></div>
      {view.recommendations.length ? <ol>{view.recommendations.slice(0, 3).map((item) => <li key={item}>{item}</li>)}</ol>
        : <p className="mediaSimpleLimitation">Ainda não há recomendações sustentadas pelos dados deste período.</p>}
    </section>
  </div>;
}

function CurveChart({ strategy, allocation }: { strategy: Strategy | SavedStrategy; allocation: Partial<Record<Channel, number>> }) {
  const channels = Object.keys(strategy.curves) as Channel[];
  const metric = strategy.metric;
  const reference = Math.max(...channels.map((c) => allocation[c] || strategy.diagnosis.find((d) => d.channel === c)?.monthly_spend || 0), 1);
  const series = channels.map((c) => ({ c, points: curvePoints(strategy.curves[c]?.[metric], reference, strategy.days) }));
  const rows = series[0]?.points.map((p, i) => ({ spend: p.spend, ...Object.fromEntries(series.map((s) => [s.c, s.points[i].value])) })) || [];
  const fmt = (v: number) => (metric === "revenue" ? money(v) : num(v));
  return <div className="ds-chart mediaCurve" role="img" aria-label={`Curva de retorno por canal em ${strategy.metric_label}`}>
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={rows} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="rgba(21, 24, 27, .06)" />
        <XAxis dataKey="spend" type="number" domain={[0, "dataMax"]} tickFormatter={(v) => money(Number(v))} tick={{ fontSize: 11, fill: "#687178" }} axisLine={false} tickLine={false} tickCount={6} />
        <YAxis tickFormatter={(v) => fmt(Number(v))} tick={{ fontSize: 11, fill: "#687178" }} axisLine={false} tickLine={false} width={84} tickCount={4} />
        <Tooltip content={({ active, payload }) => active && payload?.length ? <div className="ds-tooltip">
          <b>Verba {money(Number(payload[0].payload.spend))}</b>{payload.map((p) => <div key={String(p.dataKey)}>{CHANNELS[p.dataKey as Channel]}: {fmt(Number(p.value))}</div>)}</div> : null} />
        {channels.map((c) => <Line key={c} dataKey={c} type="monotone" stroke={CHANNEL_COLOR[c]} strokeWidth={2.5} dot={false} isAnimationActive={false} />)}
        {channels.map((c) => allocation[c] ? <ReferenceDot key={`dot-${c}`} x={allocation[c]} y={outcomeFor(strategy.curves, { [c]: allocation[c] }, strategy.days).totals[metric]} r={5} fill={CHANNEL_COLOR[c]} stroke="#fff" strokeWidth={2} /> : null)}
      </LineChart>
    </ResponsiveContainer>
  </div>;
}
