import { useState } from "react";
import "./campaignProposalReview.css";
import { getActiveClientId } from "../../app/activeClient";
import { clientClientPath, http } from "../../app/api";

type Platform = "meta" | "google_ads";
type Review = {
  version: string;
  can_approve: boolean;
  enrolled?: boolean;
  missing: string[];
  snapshot: {
    account: { act?: string; customer_id?: string; currency?: string } | null;
    campaign: Record<string, unknown>;
    budget: { amount: number | null; type: string; planned_total: number | null; days: number | null };
    context: Record<string, unknown>;
    references?: Record<string, unknown> | null;
  };
};

const labels: Record<string, string> = {
  name: "Nome", objective: "Objetivo", platform: "Plataforma", type: "Tipo", status: "Estado",
  start_date: "Início", end_date: "Fim", daily_budget: "Orçamento diário", budget: "Valor do orçamento",
  budget_type: "Tipo de orçamento", budget_level: "Nível do orçamento", has_end_date: "Data de término definida",
  audience: "Público", age_min: "Idade mínima", age_max: "Idade máxima", gender: "Gênero",
  regions: "Regiões", locations: "Localizações", interests: "Interesses", interest_refs: "Interesses selecionados",
  advantage: "Público Advantage", saved_audience: "Público salvo", custom_audiences: "Públicos personalizados",
  excluded_audiences: "Públicos excluídos", id: "Identificador", ad: "Anúncio", primary_text: "Texto principal",
  headline: "Título", headlines: "Títulos", description: "Descrição", descriptions: "Descrições",
  cta: "Chamada para ação", link: "Destino", final_url: "URL final", image_url: "Imagem",
  video_url: "Vídeo", media_type: "Tipo de mídia", instagram_post_id: "Publicação do Instagram",
  calendar_item_id: "Item do calendário", cards: "Cartões", extra_ads: "Anúncios adicionais", format: "Formato",
  whatsapp_number: "Número do WhatsApp", keywords: "Palavras-chave", negative_keywords: "Palavras-chave negativas",
  keyword_match_type: "Correspondência de palavras-chave", networks: "Redes", google_search: "Pesquisa Google",
  search_partners: "Parceiros de pesquisa", display_network: "Rede de Display", placements: "Posicionamentos",
  pixel_id: "Conjunto de dados (pixel)", tracking: "Rastreamento", notes: "Observações", meta: "Configuração Meta",
  conversion_location: "Local de conversão", performance_goal: "Meta de desempenho", bid_strategy: "Estratégia de lance",
  rationale: "Justificativa", sources: "Fontes", measurement: "Mensuração", success_metrics: "Indicadores de sucesso",
  assumptions: "Premissas e limitações", brand_context_version: "Versão do Contexto da Marca", source_campaign: "Campanha de origem",
  assets: "Arquivos verificados", sha256: "Identificador do conteúdo", bytes: "Tamanho em bytes",
  geo_resources: "Localizações verificadas", targeting: "Segmentação resolvida", audience_definitions: "Definições de públicos",
  contains_eu_political_advertising: "Publicidade política na União Europeia",
};
const values: Record<string, string> = { daily: "Diário", lifetime: "Total no período", campaign: "Campanha",
  adset: "Conjunto de anúncios", todos: "Todos", automatic: "Automático", manual: "Manual", single: "Único",
  carousel: "Carrossel", multi: "Vários anúncios", image: "Imagem", video: "Vídeo", SEARCH: "Pesquisa",
  trafego: "Tráfego", vendas: "Vendas", leads: "Leads", engajamento: "Engajamento", alcance: "Alcance",
  meta: "Meta Ads", google_ads: "Google Ads", rascunho: "Rascunho" };
function label(key: string) { return labels[key] || key.replaceAll("_", " "); }
function ReviewValue({ value }: { value: unknown }) {
  if (value === null || value === undefined || value === "") return <span>Não definido</span>;
  if (typeof value === "boolean") return <span>{value ? "Sim" : "Não"}</span>;
  if (Array.isArray(value)) return value.length ? <ul>{value.map((item, i) => <li key={i}><ReviewValue value={item} /></li>)}</ul> : <span>Nenhum</span>;
  if (typeof value === "object") return <ReviewFields fields={value as Record<string, unknown>} />;
  return <span>{values[String(value)] || String(value)}</span>;
}
function ReviewFields({ fields }: { fields: Record<string, unknown> }) {
  return <dl className="campaignProposalFields">{Object.entries(fields).map(([key, value]) =>
    <div key={key}><dt>{label(key)}</dt><dd><ReviewValue value={value} /></dd></div>)}</dl>;
}
function subset(fields: Record<string, unknown>, keys: string[]) {
  return Object.fromEntries(Object.entries(fields).filter(([key]) => keys.includes(key)));
}

export default function CampaignProposalReview<T>({
  platform, draftId, disabled, beforeReview, onEnrolled, onPublished, onPublicationError,
}: {
  platform: Platform;
  draftId: string;
  disabled?: boolean;
  beforeReview?: () => Promise<unknown>;
  onEnrolled?: () => void;
  onPublished: (draft: T) => void;
  onPublicationError?: () => void;
}) {
  const [review, setReview] = useState<Review | null>(null);
  const [approved, setApproved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const base = platform === "meta" ? "ads" : "google-ads";

  async function act(action: "preview" | "approve" | "publish") {
    const tenant = getActiveClientId();
    setBusy(true);
    setError("");
    if (action === "preview") {
      setReview(null);
      setApproved(false);
    }
    try {
      if (action === "preview" && beforeReview && !await beforeReview()) return;
      if (getActiveClientId() !== tenant) return;
      const segment = action === "publish" ? "publish" : `proposal/${action}`;
      const url = clientClientPath(`/studio/${base}/${encodeURIComponent(draftId)}/${segment}`);
      const init = { method: "POST", body: JSON.stringify(action === "preview" ? {} : { version: review?.version }) };
      if (action === "preview") {
        const response = await http<Review>(url, init);
        if (getActiveClientId() === tenant) {
          setReview(response);
          if (response.enrolled !== false) onEnrolled?.();
        }
      } else if (action === "approve") {
        await http(url, init);
        if (getActiveClientId() === tenant) setApproved(true);
      } else {
        const response = await http<{ draft: T }>(url, { ...init, timeoutMs: 180_000 });
        if (getActiveClientId() === tenant) onPublished(response.draft);
      }
    } catch (cause) {
      if (getActiveClientId() === tenant) {
        setError(cause instanceof Error ? cause.message : "Não foi possível concluir esta etapa.");
        if (action === "publish") onPublicationError?.();
      }
    } finally { setBusy(false); }
  }

  const campaign = review?.snapshot.campaign;
  const account = review?.snapshot.account;
  const budget = review?.snapshot.budget;
  const formatMoney = (amount: number) => account?.currency === "BRL"
    ? amount.toLocaleString("pt-BR", { style: "currency", currency: "BRL" })
    : amount.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " (valor em BRL; moeda da conta não confirmada como BRL)";
  return <div className="ds-notice">
    <button type="button" className="ds-button is-primary" disabled={busy || disabled}
      onClick={() => void act("preview")}>{review ? "Atualizar proposta" : "Revisar proposta"}</button>
    {review && campaign ? <>
      <p className="ds-caption">
        <strong>{String(campaign.name || "Campanha")}</strong> · versão {review.version.slice(0, 8)} ·
        {account ? ` conta ${account.act || account.customer_id}` : " conta indisponível"}
      </p>
      <p className="ds-caption">{String(campaign.objective || "")} · {String(campaign.start_date || "")}
        {review.snapshot.budget?.days && campaign.end_date ? ` a ${String(campaign.end_date)}` : ""} · criação pausada</p>
      {budget && budget.amount != null ? <p className="ds-caption">
        {formatMoney(budget.amount)}{budget.type === "daily" ? " por dia" : " no período"}
        {budget.type === "daily" && budget.planned_total != null
          ? ` · ${formatMoney(budget.planned_total)} planejados no período (estimativa, não limite de gasto)` : ""}
      </p> : null}
      <div className="campaignProposalSections">
        <p className="ds-caption">Aprovar a proposta não ativa a campanha nem inicia gastos. A criação será pausada.</p>
        <section><strong>Objetivo e justificativa</strong>
          <ReviewFields fields={subset(campaign, ["objective", "name", "start_date", "end_date"])} />
          <ReviewFields fields={subset(review.snapshot.context, ["rationale", "measurement", "success_metrics", "sources", "assumptions", "brand_context_version", "source_campaign"])} />
        </section>
        <details open><summary>Público e criativos</summary>
          <ReviewFields fields={subset(campaign, ["audience", "locations", "ad", "headlines", "descriptions", "keywords", "final_url"])} />
        </details>
        <details><summary>Configurações detalhadas da versão</summary>
          <ReviewFields fields={Object.fromEntries(Object.entries(campaign).filter(([key]) =>
            !["objective", "name", "start_date", "end_date", "audience", "locations", "ad", "headlines", "descriptions", "keywords", "final_url"].includes(key)))} />
          {review.snapshot.references ? <ReviewFields fields={review.snapshot.references} /> : null}
        </details>
      </div>
      {review.missing.length ? <p role="status">Confira: {review.missing.join(", ")}.</p> : null}
      {!review.can_approve ? <p role="status">Aprovação indisponível. Confira os campos, a conta e os acessos.</p> : null}
      {approved ? <button type="button" className="ds-button is-primary" disabled={busy || disabled}
        onClick={() => void act("publish")}>Criar campanha pausada</button>
        : <button type="button" className="ds-button" disabled={busy || disabled || !review.can_approve}
          onClick={() => void act("approve")}>Aprovar esta versão</button>}
    </> : null}
    {error ? <p className="studioError" role="alert">{error}</p> : null}
  </div>;
}
