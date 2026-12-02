import { uiMessage } from "../../app/uiMessage";
import { useEffect, useRef, useState } from "react";
import { getActiveClientId } from "../../app/activeClient";
import { listMatrices, type MatrixSummary } from "../../app/contentOps";
import { routeSocialTask, type SocialTaskAction } from "../../app/taskWork";
import { getPathForRoute } from "../../app/routes";
import { useWork } from "../../app/WorkContext";

/** Ações usam a tarefa autorizada como origem; nenhum passo dispara publicação. */
export default function SocialTaskActions({ taskId }: { taskId: string }) {
  const clientId = getActiveClientId();
  const work = useWork();
  const canSocial = Boolean(work && work.clientId === clientId && work.canRouteSocial);
  const canCalendar = Boolean(work && work.clientId === clientId && work.canRouteCalendar);
  const [action, setAction] = useState<SocialTaskAction | null>(null);
  const [matrices, setMatrices] = useState<MatrixSummary[]>([]);
  const [matrixId, setMatrixId] = useState("");
  const [date, setDate] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadingMatrices, setLoadingMatrices] = useState(false);
  const [matricesError, setMatricesError] = useState(false);
  const [additional, setAdditional] = useState(false);
  const [error, setError] = useState("");
  const matrixRequest = useRef(0);
  useEffect(() => { matrixRequest.current += 1; setLoadingMatrices(false); setMatricesError(false); setMatrices([]); setAction(null); setMatrixId(""); setDate(""); setAdditional(false); setError(""); }, [clientId, taskId]);
  async function choose(next: SocialTaskAction) {
    setAction(next); setError(""); setMatricesError(false);
    if (next === "existing_matrix") {
      const request = ++matrixRequest.current;
      setLoadingMatrices(true); setMatrices([]); setMatrixId("");
      try {
        const result = await listMatrices();
        if (getActiveClientId() !== clientId || matrixRequest.current !== request) return;
        const active = result.matrices.filter((m) => m.status === "ativa");
        setMatrices(active); setMatrixId(active.length === 1 ? active[0].id : "");
      } catch { if (getActiveClientId() === clientId && matrixRequest.current === request) { setMatricesError(true); setError("Não foi possível carregar as matrizes."); } }
      finally { if (matrixRequest.current === request) setLoadingMatrices(false); }
    }
  }
  async function submit() {
    if (!action || busy || (action === "calendar" ? !canCalendar : !canSocial)) return;
    const storageKey = `social-route:${clientId}:${taskId}:${action}:${matrixId}:${date}`;
    let operationId = sessionStorage.getItem(storageKey);
    if (!operationId) { operationId = crypto.randomUUID(); sessionStorage.setItem(storageKey, operationId); }
    setBusy(true); setError("");
    try {
      const result = await routeSocialTask(taskId, { action, operation_id: operationId, new_content: additional,
        ...(action === "existing_matrix" ? { matrix_id: matrixId } : {}), ...(action === "calendar" ? { scheduled_date: date } : {}) });
      if (getActiveClientId() !== clientId) return;
      sessionStorage.removeItem(storageKey);
      const url = action === "calendar" ? `${getPathForRoute("calendar")}?item=${encodeURIComponent(result.id)}&data=${date}`
        : `${getPathForRoute("campaigns")}?matriz=${encodeURIComponent(result.id)}&pauta=${encodeURIComponent(result.opportunity_id || "")}`;
      window.history.pushState({}, "", url); window.dispatchEvent(new PopStateEvent("popstate"));
    } catch (cause) { setError(uiMessage(cause, "Não foi possível encaminhar. Tente novamente.")); }
    finally { setBusy(false); }
  }
  if (!canSocial && !canCalendar) return null;
  return <section aria-label="Encaminhar para Social Media"><p><b>Continuar trabalho</b></p>
    {canSocial ? <><button type="button" className="ds-button" disabled={busy || loadingMatrices} aria-pressed={action === "new_matrix"} onClick={() => void choose("new_matrix")}>Criar nova Matriz</button>{" "}
    <button type="button" className="ds-button" disabled={busy || loadingMatrices} aria-pressed={action === "existing_matrix"} onClick={() => void choose("existing_matrix")}>Inserir em Matriz existente</button>{" "}</> : null}
    {canCalendar ? <button type="button" className="ds-button" disabled={busy || loadingMatrices} aria-pressed={action === "calendar"} onClick={() => void choose("calendar")}>Inserir no Calendário</button> : null}
    {action === "existing_matrix" && canSocial ? <label>Matriz <select disabled={loadingMatrices || busy || matricesError} value={matrixId} onChange={(e) => setMatrixId(e.target.value)}><option value="">Selecione…</option>{matrices.map((m) => <option key={m.id} value={m.id}>Matriz de {m.week_start}</option>)}</select></label> : null}
    {action === "existing_matrix" && canSocial ? loadingMatrices ? <p role="status">Carregando matrizes…</p>
      : matricesError ? <button type="button" className="ds-button" onClick={() => void choose("existing_matrix")}>Tentar novamente</button>
      : !matrices.length ? <p role="status">Nenhuma matriz ativa. Use Criar nova Matriz para começar.</p> : null : null}
    {action === "calendar" && canCalendar ? <label>Data <input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label> : null}
    {action && (action === "calendar" ? canCalendar : canSocial) ? <><label><input type="checkbox" checked={additional} onChange={(e) => setAdditional(e.target.checked)} /> Criar entrega adicional</label>
    <button type="button" className="ds-button is-primary" disabled={busy || loadingMatrices || (action === "calendar" && !date) || (action === "existing_matrix" && !matrixId)} onClick={() => void submit()}>{busy ? "Encaminhando…" : "Confirmar"}</button></> : null}
    {error ? <p role="alert">{error}</p> : null}
  </section>;
}
