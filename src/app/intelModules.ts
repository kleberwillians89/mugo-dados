import { clientClientPath, http } from "./api";

/** Inteligência externa nos módulos: recomendações com fontes numeradas; rascunho até aprovação da equipe. */
export type IntelModule = "midia_on" | "social_media" | "prospeccao" | "ecommerce" | "eventos" | "radar_cultural" | "benchmarking";
export type IntelSource = { facts?: { kind: string; text: string }[]; n: number; title: string; url: string; source_name: string | null; author: string | null; published_at: string | null; collected_at: string | null; provider: string | null };
export type IntelRecommendation = {
  title: string; kind: string; description: string; why: string; action: string; sources: number[]; evidence: string;
  hook?: string; caption?: string; script?: string; format?: string;
  event_date?: string;
  company?: string; website?: string; location?: string; fit_score?: number;
  draft?: { kind: "briefing" | "calendario" | "prospeccao"; id: string | null; duplicate?: boolean };
};
export type IntelInsight = {
  id: string; client_id: string; module: IntelModule; summary: string | null; recommendations: IntelRecommendation[];
  sources: IntelSource[]; search_status: string | null; created_at: string; remaining?: number | null;
};

const base = (path: string) => clientClientPath(`/intel${path}`);

export function getInsights(module?: IntelModule, limit = 1) {
  const q = new URLSearchParams({ ...(module ? { module } : {}), limit: String(limit) }).toString();
  return http<{ items: IntelInsight[] }>(base(`/insights?${q}`));
}
export function generateInsights(module: IntelModule, input: { category?: string; location?: string } = {}) {
  return http<IntelInsight>(base(`/insights/${module}`), { method: "POST", body: JSON.stringify(input), timeoutMs: 180_000 });
}
export function recommendationToDraft(insightId: string, index: number) {
  return http<{ kind: string; id: string | null; already: boolean; duplicate?: boolean }>(
    base(`/insights/${encodeURIComponent(insightId)}/recommendations/${index}/draft`), { method: "POST", body: JSON.stringify({}), timeoutMs: 120_000 });
}

export const KIND_LABEL: Record<string, string> = {
  evento: "Evento",
  criativo: "Criativo", palavra_chave: "Palavra-chave", posicionamento: "Posicionamento", teste: "Teste", landing_page: "Landing page",
  tendencia: "Tendência", pauta: "Pauta", roteiro: "Roteiro", legenda: "Legenda", formato: "Formato",
  produto: "Produto", preco: "Preço", colecao: "Coleção", oportunidade: "Oportunidade", benchmarking: "Benchmarking", empresa: "Empresa",
};
export const DRAFT_LABEL: Record<IntelModule, string> = {
  midia_on: "Criar briefing (rascunho)", ecommerce: "Criar briefing (rascunho)", social_media: "Mandar ao Calendário (rascunho)",
  eventos: "Mandar ao Calendário (rascunho)", radar_cultural: "Mandar ao Calendário (rascunho)",
  benchmarking: "Criar briefing (rascunho)",
  prospeccao: "Salvar em oportunidades",
};

/** Inteligência já coletada para a tela (sem pesquisa nova). */
export type IntelConsumer = "dashboard" | "crm" | "whatsapp" | "email" | "calendario" | "landing_pages" | "biblioteca";
export type DigestItem = {
  origin: "insight" | "clipping"; insight_id?: string; clipping_id?: string; index?: number; module: string; kind: string;
  title: string; detail: string | null; why: string | null; collected_at: string | null;
  sources: { title: string; url: string; source_name: string | null; published_at: string | null }[];
  draft: { kind: string; id: string | null } | null;
};
export type DigestReference = { title: string; url: string; source_name: string | null; author: string | null; published_at: string | null; collected_at: string | null };
export type IntelDigestData = { consumer: IntelConsumer; items: DigestItem[]; references: DigestReference[]; searched: false };

export function getDigest(consumer: IntelConsumer) {
  return http<IntelDigestData>(base(`/digest/${consumer}`));
}
export function digestToDraft(consumer: IntelConsumer, item: DigestItem) {
  const body = item.origin === "clipping" ? { origin: "clipping", item_id: item.clipping_id } : { origin: "insight", item_id: item.insight_id, index: item.index };
  return http<{ kind: string; id: string | null; already?: boolean }>(base(`/digest/${consumer}/draft`), { method: "POST", body: JSON.stringify(body), timeoutMs: 120_000 });
}
