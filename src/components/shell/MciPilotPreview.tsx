import { useEffect, useState } from "react";
import { http } from "../../app/api";
import { getActiveClientId } from "../../app/activeClient";
import type { AppRoute } from "../../app/routes";

const ROUTES = new Set<AppRoute>(["calendar", "final_approval", "media", "email_marketing"]);
type Item = { id: string; title: string; explanation: string; kind: string; critical: boolean; route: AppRoute; observed_at: string };
type Result = { enabled: boolean; client_id?: string; status?: string; items?: Item[]; total?: number | null; context_available?: boolean };

export default function MciPilotPreview({ clientId, userId, onOpen }: {
  clientId: string; userId: string; onOpen: (clientId: string, route: AppRoute) => void;
}) {
  const [data, setData] = useState<Result | null>(null);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let alive = true;
    const controller = new AbortController();
    setData(null);
    if (clientId && userId) {
      // POST is a read-only request here: avoid the shared GET dedupe cache
      // keyed only by tenant/path across session transitions.
      http<Result>("/api/me/mci-preview?client_id=" + encodeURIComponent(clientId), {
        method: "POST", signal: controller.signal, cache: "no-store",
      }).then(result => {
        if (alive && result.enabled === true && result.client_id === clientId && getActiveClientId() === clientId) setData(result);
      }).catch(() => { /* Fail closed; old notices remain available. */ });
    }
    return () => { alive = false; controller.abort(); };
  }, [clientId, userId, retry]);
  if (!data?.enabled || data.client_id !== clientId || getActiveClientId() !== clientId) return null;
  const items = (data.items || []).filter(item => ROUTES.has(item.route));
  return <div className="mciPilotPreview">
    <p className="mugoNoticeCompany">Prévia interna MCI · Empresa selecionada</p>
    <p className="mugoNoticeState">{data.context_available ? "Contexto editorial disponível." : "Contexto editorial ainda indisponível."} Sinais do monitor existente; sem análise generativa ou execução automática.</p>
    {data.status === "unavailable" || data.status === "partial" ? <p className="mugoNoticeState" role="status">Leitura incompleta. Não é possível concluir que não há oportunidades.</p>
      : !items.length ? <p className="mugoNoticeState">Nenhum sinal prioritário nesta leitura. Isso não representa uma avaliação completa da empresa.</p> : null}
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
    <button type="button" className="ds-link" onClick={() => setRetry(n => n + 1)}>Atualizar prévia</button>
  </div>;
}
