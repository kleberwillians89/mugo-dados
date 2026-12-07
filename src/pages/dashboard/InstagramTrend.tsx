// Gráfico de evolução do Instagram do Dashboard (extraído de pages/Dashboard.tsx, sem mudança de comportamento).
import { useMemo } from "react";
import SegmentedControl from "../../components/data/SegmentedControl";
import TrendChart from "../../components/data/TrendChart";
import { formatCalendarDateWords, formatCompactInteger, formatInteger, uniquePeak } from "../../app/dataFormat";
import type { DashboardResponse } from "../../app/types";
import {
  safe,
  type MetaMetricKey,
  type ChartGranularity,
  formatSeriesLabel,
  parseIsoDate,
  aggregateRowsByGranularity,
  ORGANIC_TREND_OPTIONS,
  GRANULARITY_OPTIONS,
} from "./dashboardHelpers";

type InstagramTrendProps = {
  dash: DashboardResponse;
  metric: MetaMetricKey;
  granularity: ChartGranularity;
  onMetric: (metric: MetaMetricKey) => void;
  onGranularity: (granularity: ChartGranularity) => void;
  periodLabel: string;
};

/**
 * Evolução do Instagram (mesma agregação de antes: soma por dia/semana/mês;
 * seguidores = variação entre um ponto e o anterior). O título só aponta o
 * pico quando há um único maior valor.
 */
export default function InstagramTrend({ dash, metric, granularity, onMetric, onGranularity, periodLabel }: InstagramTrendProps) {
  const option = ORGANIC_TREND_OPTIONS.find((item) => item.id === metric) || ORGANIC_TREND_OPTIONS[0];
  const noun = GRANULARITY_OPTIONS.find((item) => item.id === granularity)?.noun || "dia";
  const chartRows = useMemo(() => {
    const baseRows = Array.isArray(dash?.daily) && dash.daily.length
      ? dash.daily
      : Array.isArray(dash?.series?.daily)
        ? dash.series.daily
        : [];
    const availableKey = metric;
    if (dash.metric_coverage && !dash.metric_coverage[availableKey]) return [];
    return aggregateRowsByGranularity(baseRows.filter(row => !row.available_metrics || row.available_metrics.includes(availableKey)), granularity);
  }, [dash, granularity, metric]);

  const points = useMemo(() => chartRows.map((row, index) => {
    const value = option.id === "followers"
      ? safe(row.followers) - (index === 0 ? safe(row.followers) : safe(chartRows[index - 1]?.followers))
      : safe(row[option.id]);
    const start = parseIsoDate(String(row.start || row.date || "")) || new Date();
    const end = parseIsoDate(String(row.end || row.date || "")) || start;
    return { label: formatSeriesLabel(granularity, start, end), start: String(row.start || row.date || ""), value };
  }), [chartRows, granularity, option.id]);

  const peak = uniquePeak(points, (point) => point.value);
  const title = peak
    ? granularity === "monthly"
      ? `${peak.label} teve ${option.peak}`
      : granularity === "weekly"
        ? `A semana de ${formatCalendarDateWords(peak.start)} teve ${option.peak}`
        : `${formatCalendarDateWords(peak.start)} teve ${option.peak}`
    : `${option.label} por ${noun}`;

  return (
    <section className="ds-section ds-chartSection" aria-labelledby="instagram-trend-title">
      <div className="ds-sectionHead">
        <div className="ds-sectionHeadText">
          <h3 id="instagram-trend-title" className="ds-sectionTitle">{title}</h3>
          {peak ? <p className="ds-caption">{formatInteger(peak.value)} {option.label.toLowerCase()} nesse {noun}</p> : null}
        </div>
        <div className="ds-chartControls">
          <SegmentedControl
            ariaLabel="Métrica do gráfico do Instagram"
            value={option.id}
            onSelect={(id) => onMetric(id as MetaMetricKey)}
            options={ORGANIC_TREND_OPTIONS.map(({ id, label }) => ({ id, label }))}
          />
          <SegmentedControl
            ariaLabel="Agrupar por"
            value={granularity}
            onSelect={(id) => onGranularity(id as ChartGranularity)}
            options={GRANULARITY_OPTIONS.map(({ id, label }) => ({ id, label }))}
          />
        </div>
      </div>
      {points.length > 1 ? (
        <TrendChart
          data={points}
          xKey="label"
          primaryKey="value"
          formatX={(value) => value}
          formatY={formatCompactInteger}
          ariaLabel={`${option.label} do Instagram por ${noun}, ${periodLabel}.`}
          testId="instagram-trend-chart"
          renderTooltip={(point) => (
            <>
              <strong>{point.label}</strong>
              <dl><dt>{option.label}</dt><dd>{formatInteger(point.value)}</dd></dl>
            </>
          )}
        />
      ) : points.length === 1 ? (
        <p className="ds-emptyLine">
          {option.label}: {formatInteger(points[0].value)} em {points[0].label}. Escolha um agrupamento menor para ver a evolução.
        </p>
      ) : (
        <p className="ds-emptyLine">Sem dados do Instagram para desenhar a evolução neste período.</p>
      )}
    </section>
  );
}
