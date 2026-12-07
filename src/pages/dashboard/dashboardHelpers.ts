// Funções puras e constantes do Dashboard (extraídas de pages/Dashboard.tsx, sem mudança de comportamento).
import { type KpiKey } from "../../components/KpiGrid";
import { type ContentMetric } from "../../app/instagramOrganic";
import { resolveOperationalMetaConnectionId } from "../../app/connectionManager";
import { getSelectedConnectionId } from "../../app/connectionState";
import type {
  ClientIntegrationConnection,
  DashboardDailyRow,
  IgMediaItem,
  MetaConnection,
  MonthAgg,
  NoteItem,
} from "../../app/types";

export const DASH_DEBUG =
  import.meta.env.DEV && import.meta.env.VITE_DASH_DEBUG === "true";
export function dashLog(step: string, data?: Record<string, unknown>) {
  if (!DASH_DEBUG) return;
  try {
    if (data) console.log(`[dash-debug] ${step}`, data);
    else console.log(`[dash-debug] ${step}`);
  } catch {
    // no-op
  }
}

export function safe(v: unknown) {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string") {
    const parsed = Number(v);
    return Number.isFinite(parsed) ? parsed : 0;
  }
  return 0;
}

export function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  if (typeof error === "string" && error.trim()) return error;
  return fallback;
}

export function arrayOrEmpty<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : [];
}

export type NotesCachePayload = {
  notes: NoteItem[];
  available: boolean;
  message: string | null;
};

export function formatUpdatedAtLabel(value: string | null | undefined): string | null {
  const raw = String(value || "").trim();
  if (!raw) return null;
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return null;
  return `Última atualização ${parsed.toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  })}`;
}

export type MetaMetricKey =
  | "impressions"
  | "reach"
  | "total_interactions"
  | "website_clicks"
  | "profile_views"
  | "accounts_engaged"
  | "followers";

export type ChartGranularity = "daily" | "weekly" | "monthly";

export const MONTH_SHORT_PT = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"];

export const META_METRIC_BY_KPI: Record<KpiKey, MetaMetricKey> = {
  reach: "reach",
  profile_views: "profile_views",
  website_clicks: "website_clicks",
  accounts_engaged: "accounts_engaged",
  total_interactions: "total_interactions",
  followers: "followers",
};

export function formatSeriesLabel(
  granularity: ChartGranularity,
  startDate: Date,
  endDate: Date
): string {
  if (granularity === "monthly") {
    const month = MONTH_SHORT_PT[endDate.getMonth()] || "Mês";
    const year = String(endDate.getFullYear()).slice(-2);
    return `${month} ${year}`;
  }
  if (granularity === "weekly") {
    const week = getIsoWeekNumber(startDate);
    return `Semana ${week}`;
  }
  return endDate.toLocaleDateString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
  });
}

export function getIsoWeekNumber(date: Date): number {
  const copy = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()));
  const dayNum = copy.getUTCDay() || 7;
  copy.setUTCDate(copy.getUTCDate() + 4 - dayNum);
  const yearStart = new Date(Date.UTC(copy.getUTCFullYear(), 0, 1));
  return Math.ceil((((copy.getTime() - yearStart.getTime()) / 86400000) + 1) / 7);
}

export function mediaInsightValue(media: IgMediaItem, key: string): number {
  const insights = media?.insights || {};
  return safe((insights as Record<string, unknown>)[key]);
}

export const FLOW_METRIC_KEYS = [
  "impressions",
  "reach",
  "total_interactions",
  "website_clicks",
  "profile_views",
  "accounts_engaged",
] as const;

export type FlowMetricKey = (typeof FLOW_METRIC_KEYS)[number];

export function parseIsoDate(value: string): Date | null {
  const text = String(value || "").trim();
  if (!text) return null;
  const parsed = new Date(`${text}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed;
}

export function toIsoDate(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(
    date.getDate()
  ).padStart(2, "0")}`;
}

export function startOfWeek(date: Date): Date {
  const copy = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const day = copy.getDay();
  const diff = day === 0 ? -6 : 1 - day;
  copy.setDate(copy.getDate() + diff);
  return copy;
}

export function startOfMonth(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), 1);
}

export function bucketKey(date: Date, granularity: ChartGranularity): string {
  if (granularity === "weekly") return toIsoDate(startOfWeek(date));
  if (granularity === "monthly") return toIsoDate(startOfMonth(date));
  return toIsoDate(date);
}

export function aggregateRowsByGranularity(
  rows: DashboardDailyRow[],
  granularity: ChartGranularity
): DashboardDailyRow[] {
  const normalized = rows
    .map((row) => {
      const date = parseIsoDate(String(row?.date || ""));
      if (!date) return null;
      return {
        date,
        row,
      };
    })
    .filter((item): item is { date: Date; row: DashboardDailyRow } => Boolean(item))
    .sort((a, b) => a.date.getTime() - b.date.getTime());

  if (!normalized.length) return [];

  type Bucket = {
    startDate: Date;
    endDate: Date;
    start: string;
    end: string;
    followers: number;
    sums: Record<FlowMetricKey, number>;
  };

  const buckets = new Map<string, Bucket>();

  for (const item of normalized) {
    const key = bucketKey(item.date, granularity);
    const followers = safe(item.row.followers);
    const sumsFromRow: Record<FlowMetricKey, number> = {
      impressions: safe(item.row.impressions),
      reach: safe(item.row.reach),
      total_interactions: safe(item.row.total_interactions),
      website_clicks: safe(item.row.website_clicks),
      profile_views: safe(item.row.profile_views),
      accounts_engaged: safe(item.row.accounts_engaged),
    };

    const existing = buckets.get(key);
    if (!existing) {
      buckets.set(key, {
        startDate: item.date,
        endDate: item.date,
        start: toIsoDate(item.date),
        end: toIsoDate(item.date),
        followers,
        sums: sumsFromRow,
      });
      continue;
    }

    if (item.date.getTime() < existing.startDate.getTime()) {
      existing.startDate = item.date;
      existing.start = toIsoDate(item.date);
    }
    if (item.date.getTime() >= existing.endDate.getTime()) {
      existing.endDate = item.date;
      existing.end = toIsoDate(item.date);
      existing.followers = followers;
    }
    for (const metricKey of FLOW_METRIC_KEYS) {
      existing.sums[metricKey] += sumsFromRow[metricKey];
    }
  }

  return Array.from(buckets.values())
    .sort((a, b) => a.startDate.getTime() - b.startDate.getTime())
    .map((bucket) => ({
      date: bucket.end,
      start: bucket.start,
      end: bucket.end,
      impressions: bucket.sums.impressions,
      reach: bucket.sums.reach,
      total_interactions: bucket.sums.total_interactions,
      website_clicks: bucket.sums.website_clicks,
      profile_views: bucket.sums.profile_views,
      accounts_engaged: bucket.sums.accounts_engaged,
      followers: bucket.followers,
    }));
}

export const ORGANIC_TREND_OPTIONS: Array<{ id: MetaMetricKey; label: string; peak: string }> = [
  { id: "reach", label: "Alcance", peak: "o maior alcance" },
  { id: "impressions", label: "Visualizações", peak: "o maior número de visualizações" },
  { id: "total_interactions", label: "Interações", peak: "o maior número de interações" },
  { id: "profile_views", label: "Visitas ao perfil", peak: "o maior número de visitas ao perfil" },
  { id: "website_clicks", label: "Cliques no link", peak: "o maior número de cliques no link" },
  { id: "followers", label: "Seguidores", peak: "o maior ganho de seguidores" },
];

export const GRANULARITY_OPTIONS: Array<{ id: ChartGranularity; label: string; noun: string }> = [
  { id: "daily", label: "Diário", noun: "dia" },
  { id: "weekly", label: "Semanal", noun: "semana" },
  { id: "monthly", label: "Mensal", noun: "mês" },
];

export const CONTENT_RANKING_OPTIONS: Array<{ id: ContentMetric; label: string }> = [
  { id: "reach", label: "Alcance" },
  { id: "views", label: "Views" },
  { id: "total_interactions", label: "Interações" },
  { id: "saved", label: "Salvamentos" },
  { id: "shares", label: "Compartilhamentos" },
  { id: "comments", label: "Comentários" },
];

export const MONTH_COMPARE_ROWS: Array<{ key: "posts" | "reels" | "reach" | "views" | "interactions" | "profile_visits"; label: string }> = [
  { key: "reach", label: "Alcance dos conteúdos" },
  { key: "views", label: "Views" },
  { key: "interactions", label: "Interações" },
  { key: "profile_visits", label: "Visitas ao perfil" },
  { key: "posts", label: "Posts (feed)" },
  { key: "reels", label: "Reels" },
];

/**
 * Conexão Meta em uso, do contrato canônico (/integrations) já usado por
 * Integrações: a autorização escolhida para a empresa ou, sem escolha, a única.
 */
export function pickMetaIntegration(connections: ClientIntegrationConnection[] | null, clientId: string) {
  const meta = (connections || []).filter((item) => item.provider === "meta");
  const selectedId = getSelectedConnectionId(clientId, "meta");
  return meta.find((item) => item.connection_id === selectedId) || (meta.length === 1 ? meta[0] : null);
}

export function isCurrentMonthRange(start: string, end: string): boolean {
  const startDate = new Date(`${String(start || "").trim()}T00:00:00`);
  const endDate = new Date(`${String(end || "").trim()}T00:00:00`);
  if (Number.isNaN(startDate.getTime()) || Number.isNaN(endDate.getTime())) return false;
  const now = new Date();
  const monthStart = new Date(now.getFullYear(), now.getMonth(), 1);
  return (
    startDate.getFullYear() === monthStart.getFullYear() &&
    startDate.getMonth() === monthStart.getMonth() &&
    startDate.getDate() === 1 &&
    endDate.getFullYear() === now.getFullYear() &&
    endDate.getMonth() === now.getMonth() &&
    endDate.getDate() === now.getDate()
  );
}

export function isWholeMonthRange(start: string, end: string): boolean {
  const startDate = new Date(`${String(start || "").trim()}T00:00:00`);
  const endDate = new Date(`${String(end || "").trim()}T00:00:00`);
  if (Number.isNaN(startDate.getTime()) || Number.isNaN(endDate.getTime())) return false;
  if (startDate.getFullYear() !== endDate.getFullYear()) return false;
  if (startDate.getMonth() !== endDate.getMonth()) return false;
  if (startDate.getDate() !== 1) return false;
  const lastDay = new Date(startDate.getFullYear(), startDate.getMonth() + 1, 0).getDate();
  return endDate.getDate() === lastDay;
}

export function periodPresetFromRange(start: string, end: string): "day" | "7d" | "30d" | "month" | "custom" {
  if (start === end) return "day";
  if (isCurrentMonthRange(start, end)) return "month";
  const startDate = new Date(`${String(start || "").trim()}T00:00:00`);
  const endDate = new Date(`${String(end || "").trim()}T00:00:00`);
  if (Number.isNaN(startDate.getTime()) || Number.isNaN(endDate.getTime())) return "custom";
  const diff = Math.floor((endDate.getTime() - startDate.getTime()) / 86_400_000) + 1;
  if (diff === 7) return "7d";
  if (diff === 30) return "30d";
  return "custom";
}

export function metricFromKpi(kpi: KpiKey): MetaMetricKey {
  return META_METRIC_BY_KPI[kpi] || "impressions";
}

export const MONTHS_PT = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"];
export function pad2(n: number) {
  return String(n).padStart(2, "0");
}
export function monthLabelPt(monthKey: string) {
  const [y, m] = monthKey.split("-");
  const idx = Math.max(0, Math.min(11, Number(m) - 1));
  return `${MONTHS_PT[idx]} ${y}`;
}

export function monthKeyFromIsoDate(value: string): string {
  const text = String(value || "").trim();
  if (/^\d{4}-\d{2}/.test(text)) return text.slice(0, 7);
  const parsed = new Date(text);
  if (Number.isNaN(parsed.getTime())) return "";
  return `${parsed.getUTCFullYear()}-${pad2(parsed.getUTCMonth() + 1)}`;
}

export type MonthAggRow = MonthAgg;

export function makeEmptyMonthAgg(month: string): MonthAggRow {
  return {
    month,
    posts: 0,
    reels: 0,
    reach: 0,
    views: 0,
    interactions: 0,
    profile_visits: 0,
    likes: 0,
    comments: 0,
    shares: 0,
    saved: 0,
    avg_watch_ms: 0,
    skip_rate_avg: 0,
  };
}

export const pickDefaultConnectionId = (connections: MetaConnection[], preferredConnectionId: string | null) =>
  resolveOperationalMetaConnectionId(connections, "organic", preferredConnectionId);

export const pickSelectedPaidConnectionId = (connections: MetaConnection[], selectedConnectionId: string | null) =>
  resolveOperationalMetaConnectionId(connections, "paid", selectedConnectionId);
