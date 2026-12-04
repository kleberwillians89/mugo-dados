import { useEffect, useState } from "react";
import { http } from "../../app/api";
import { getActiveClientId } from "../../app/activeClient";
import type { AppRoute } from "../../app/routes";

const ROUTES = new Set<AppRoute>(["calendar", "final_approval", "media", "email_marketing"]);
type Item = { id: string; title: string; explanation: string; kind: string; critical: boolean; route: AppRoute; observed_at: string };
type Result = { enabled: boolean; client_id?: string; status?: string; items?: Item[]; total?: number | null; context_available?: boolean; can_prioritize?: boolean; ai_status?: string };

export default function MciPilotPreview({ clientId, userId, onOpen }: {
  clientId: string; userId: string; onOpen: (clientId: string, route: AppRoute) => void;
}) {
  const [data, setData] = useState<Result | null>(null);
  const [request, setRequest] = useState({ count: 0, prioritize: false, scope: "" });
  const [loading, setLoading] = useState(false);
  const scope = userId + ":" + clientId;
  const prioritize = request.prioritize && request.scope === scope;
  useEffect(() => {
    let alive = true;
    const controller = new AbortController();
    setLoading(true);
    setData(null);
    if (clientId && userId) {
      // POST is a read-only request here: avoid the shared GET dedupe cache
      // keyed only by tenant/path across session transitions.
      http<Result>("/api/me/mci-preview?client_id=" + encodeURIComponent(clientId) + (prioritize ? "&prioritize=true" : ""), {
        method: "POST", signal: controller.signal, cache: "no-store",
      }).then(result => {
        if (alive && result.enabled === true && result.client_id === clientId && getActiveClientId() === clientId) setData(result);
      }).catch(() => { /* Fail closed; old notices remain available. */ }).finally(() => { if (alive) setLoading(false); });
    }
    return () => { alive = false; controller.abort(); };
  }, [clientId, userId, request, prioritize]);
  if (loading && prioritize) return <p className="mugoNoticeState" role="status">Priorizando sugestões com a IA…</p>;
  if (!data?.enabled || data.client_id !== clientId || getActiveClientId() !== clientId) return null;
  const items = (data.items || []).filter(item => ROUTES.has(item.route));
  return <div className="mciPilotPreview">
    <p className="mugoNoticeCompany">Prévia interna MCI · Empresa selecionada</p>
    <p className="mugoNoticeState">{data.context_available ? "Contexto editorial disponível." : "Contexto editorial ainda indisponível."} Observações e sugestões de revisão com dados registrados; sem execução automática.</p>
    {data.status === "unavailable" || data.status === "partial" ? <p className="mugoNoticeState" role="status">Leitura incompleta. Não é possível concluir que não há oportunidades.</p>
      : !items.length ? <p className="mugoNoticeState">Nenhum sinal prioritário nesta leitura. Isso não representa uma avaliação completa da empresa.</p> : null}
    {data.ai_status === "prioritized" ? <p className="mugoNoticeState">Sugestões de mídia priorizadas pela IA conforme o contexto da empresa.</p> : data.ai_status === "cooldown" || data.ai_status === "unavailable" ? <p className="mugoNoticeState">Priorização por IA indisponível nesta leitura; evidências originais preservadas.</p> : null}
    {items.length ? <ul>{items.map(item => <li className="mugoNotice" key={item.id}>
      <span className="mugoNoticeIcon" aria-hidden="true">{item.critical ? "!" : "✦"}</span>
      <div className="mugoNoticeBody">
        <small className="mugoNoticeCompany">{item.kind === "recommendation" ? "Recomendação" : item.kind === "pending" ? "Pendência" : "Alerta"}</small>
        <strong>{item.title}</strong><p>{item.explanation}</p>
        <div className="mugoNoticeActions"><button type="button" className="ds-button" onClick={() => {
          if (getActiveClientId() === clientId) onOpen(clientId, item.route);
        }}>Conferir no módulo</button></div>
      </div>
    </li>)}</ul> : null}
    <button type="button" className="ds-link" onClick={() => setRequest(r => ({count: r.count + 1, prioritize: false, scope}))}>Atualizar prévia</button>
    {data.can_prioritize ? <button type="button" className="ds-button" onClick={() => setRequest(r => ({count: r.count + 1, prioritize: true, scope}))}>O que priorizar agora?</button> : null}
  </div>;
}
