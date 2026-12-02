import { http } from "./api";

/** Painel do super admin da inteligência externa (o backend exige platform_admin). Nunca traz chave. */
export type IntelProvider = {
  provider: string; enabled: boolean; unit: string | null; key_configured: boolean; key_env: string | null; expected_env: string | null;
  limit: number | null; limit_source: string; safety_reserve_pct: number; usable: number | null; used: number; available: number | null;
  fair_share_per_company: number | null; reported_remaining: number | null; reported_at: string | null; cycle_start: string;
  renews_at: string | null; cycle_anchor_day: number; min_interval_ms: number; allowed_client_ids: string[] | null;
  allow_persist: boolean; allow_cross_tenant: boolean; last_error_code: string | null; last_error_at: string | null;
  blocked_reason: string | null;
};
export type IntelCompany = {
  client_id: string; name: string; enabled: boolean; plan: string; limits: Record<string, number>; monthly_unit_cap: number | null;
  units: Record<string, number>; total: number; calls: number;
};
export type IntelRun = {
  created_at: string; client_id: string | null; client_name: string | null; feature: string; need: string; status: string;
  provider: string | null; items_count: number; elapsed_ms: number | null; providers_tried: { provider: string; outcome: string }[];
};
export type IntelOverview = {
  engine_enabled: boolean; active_tenants: number; providers: IntelProvider[]; companies: IntelCompany[];
  shared: { total: number; calls: number } | null; plans: { plan: string; limits: Record<string, number> }[];
  limit_keys: string[]; runs: IntelRun[]; errors: IntelRun[];
};

export const PROVIDER_LABEL: Record<string, string> = { brave: "Brave", tavily: "Tavily", serpapi: "SerpAPI", firecrawl: "Firecrawl", apify: "Apify" };
export const UNIT_LABEL: Record<string, string> = { request: "buscas", credit: "créditos", search: "buscas", usd_cent: "centavos de US$" };
export const LIMIT_LABEL: Record<string, string> = {
  clipping_runs_per_week: "Clipping ampliado por semana", references_per_week: "Referências por semana",
  manual_searches_per_month: "Pesquisas externas manuais por mês", competitor_analyses_per_month: "Análises de concorrentes por mês",
  recommendations_per_week: "Recomendações estratégicas por semana",
};

export function getIntelOverview() {
  return http<IntelOverview>("/api/platform/intel/overview");
}
export function updateIntelProvider(provider: string, patch: Partial<Pick<IntelProvider, "enabled" | "safety_reserve_pct" | "cycle_anchor_day" | "min_interval_ms" | "allow_persist" | "allow_cross_tenant">> & { monthly_limit_units?: number; clear_monthly_limit?: boolean; allowed_client_ids?: string[]; clear_allowed_client_ids?: boolean }) {
  return http(`/api/platform/intel/providers/${encodeURIComponent(provider)}`, { method: "PATCH", body: JSON.stringify(patch) });
}
export function updateIntelTenant(clientId: string, patch: { enabled?: boolean; plan?: string; limits?: Record<string, number | null>; monthly_unit_cap?: number; clear_monthly_unit_cap?: boolean }) {
  return http(`/api/platform/intel/tenants/${encodeURIComponent(clientId)}`, { method: "PUT", body: JSON.stringify(patch) });
}
export function updateIntelPlan(plan: string, limits: Record<string, number>) {
  return http(`/api/platform/intel/plans/${encodeURIComponent(plan)}`, { method: "PUT", body: JSON.stringify({ limits }) });
}
export function syncIntelQuotas() {
  return http<Record<string, { status: string; remaining: number | null; limit: number | null }>>("/api/platform/intel/sync", { method: "POST", timeoutMs: 60_000 });
}
