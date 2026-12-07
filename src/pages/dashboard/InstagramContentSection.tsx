// Publicações do Instagram no período: contagens, ranking e tabela (extraído de pages/Dashboard.tsx).
import { useMemo, useState } from "react";
import MediaTable from "../../components/MediaTable";
import DataNotice from "../../components/data/DataNotice";
import SegmentedControl from "../../components/data/SegmentedControl";
import { formatInteger } from "../../app/dataFormat";
import { topInstagramContent, type aggregateInstagramOrganic, type ContentMetric } from "../../app/instagramOrganic";
import type { IgMediaItem } from "../../app/types";
import { CONTENT_RANKING_OPTIONS, mediaInsightValue, safe } from "./dashboardHelpers";

type Props = {
  content: ReturnType<typeof aggregateInstagramOrganic>;
  /** Mesma lista de content.content, adiada pelo Dashboard (useDeferredValue). */
  media: IgMediaItem[];
  loading: boolean;
  mediaError: unknown;
  updatedLabel: string | null;
};

export default function InstagramContentSection({ content: organicContent, media, loading, mediaError, updatedLabel }: Props) {
  const [topContentMetric, setTopContentMetric] = useState<ContentMetric>("reach");
const contentMetricCards = useMemo(() => [
  { label: "Publicações", value: organicContent.eligibleContentCount, coverage: null },
  { label: "Reels", value: organicContent.reelsCount, coverage: null },
  { label: "Feed", value: organicContent.feedCount, coverage: null },
  { label: "Alcance dos conteúdos", value: organicContent.metrics.reach.value, coverage: organicContent.metrics.reach },
  { label: "Views", value: organicContent.metrics.views.value, coverage: organicContent.metrics.views },
  { label: "Interações", value: organicContent.metrics.total_interactions.value, coverage: organicContent.metrics.total_interactions },
  { label: "Salvamentos", value: organicContent.metrics.saved.value, coverage: organicContent.metrics.saved },
  { label: "Compartilhamentos", value: organicContent.metrics.shares.value, coverage: organicContent.metrics.shares },
], [organicContent]);
const topPostRanking = useMemo(() => {
  if (!media.length) return [];
  const ranked = topInstagramContent(media, topContentMetric)
    .map((media) => {
      const score = Number(media.insights?.[topContentMetric] || 0);
      const reach = mediaInsightValue(media, "reach");
      const interactions = mediaInsightValue(media, "total_interactions");
      const rawLabel = String(media.caption || "").replace(/\s+/g, " ").trim();
      const fallbackLabel = String(media.media_product_type || media.media_type || "Post").trim() || "Post";
      const label = rawLabel ? (rawLabel.length > 52 ? `${rawLabel.slice(0, 52)}…` : rawLabel) : fallbackLabel;
      return {
        id: String(media.id || ""),
        media,
        score,
        reach,
        interactions,
        label,
      };
    })
    .sort((a, b) => b.score - a.score)
    .slice(0, 6);
  const maxScore = Math.max(...ranked.map((item) => safe(item.score)), 1);
  return ranked.map((item) => ({
    ...item,
    widthPct: Math.max(10, Math.round((safe(item.score) / maxScore) * 100)),
  }));
}, [media, topContentMetric]);

  return (
    <section className="ds-section" aria-labelledby="instagram-content-title">
      <div className="ds-sectionHead">
        <div className="ds-sectionHeadText">
          <h3 id="instagram-content-title" className="ds-sectionTitle">
            {organicContent.eligibleContentCount
              ? `${formatInteger(organicContent.eligibleContentCount)} ${organicContent.eligibleContentCount === 1 ? "publicação" : "publicações"} no período`
              : "Nenhuma publicação no período"}
          </h3>
          <p className="ds-caption">
            {formatInteger(organicContent.reelsCount)} Reels · {formatInteger(organicContent.feedCount)} no feed · {formatInteger(organicContent.stories.length)} stories
            {updatedLabel ? ` · ${updatedLabel}` : ""}
          </p>
        </div>
        {topPostRanking.length ? (
          <SegmentedControl
            ariaLabel="Métrica do ranking de conteúdos"
            value={topContentMetric}
            onSelect={(id) => setTopContentMetric(id as ContentMetric)}
            options={CONTENT_RANKING_OPTIONS}
          />
        ) : null}
      </div>
      {mediaError && media.length ? (
        <DataNotice tone="warning" title="Publicações anteriores mantidas">Exibindo a última leitura disponível.</DataNotice>
      ) : null}
      {organicContent.eligibleContentCount ? (
        <dl className="ds-inlineStats">
          {contentMetricCards.slice(3).map((card) => (
            <div key={card.label}>
              <dt>{card.label}</dt>
              <dd>
                {card.value == null ? "—" : formatInteger(card.value)}
                {card.coverage && card.coverage.availableCount < card.coverage.eligibleCount
                  ? <span className="ds-kpiHint"> · {card.coverage.availableCount} de {card.coverage.eligibleCount} com dados</span>
                  : null}
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
      {topPostRanking.length ? (
        <ol className="ds-rankList" aria-label="Conteúdos com melhor resultado">
          {topPostRanking.map((item, index) => (
            <li key={item.id || `top-post-${index}`} className="ds-rankRow">
              <span className="ds-rankName">{item.label}</span>
              <span className="ds-rankValue">{formatInteger(item.score)}</span>
              <span className="ds-rankMeta">Alcance {formatInteger(item.reach)} · Interações {formatInteger(item.interactions)}</span>
              <span className="ds-rankBar" aria-hidden="true"><span style={{ width: `${item.widthPct}%` }} /></span>
            </li>
          ))}
        </ol>
      ) : null}
      {media.length ? <MediaTable media={media} /> : null}
      {!media.length && loading ? <p className="ds-status" role="status">Carregando publicações...</p> : null}
      {!media.length && !loading && mediaError ? (
        <DataNotice tone="negative" title="Publicações indisponíveis">Não foi possível carregar posts e reels agora.</DataNotice>
      ) : null}
      {!media.length && !loading && !mediaError ? (
        <p className="ds-emptyLine">Nenhum post ou reel publicado neste período.</p>
      ) : null}
      {organicContent.stories.length > 0 && organicContent.storyWithInsightsCount === 0 ? (
        <p className="ds-footnote">Insights históricos de Stories indisponíveis para este período.</p>
      ) : null}
    </section>
  );
}
