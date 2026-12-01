import { useEffect, useState } from "react";
import { getActiveClientId } from "../../app/activeClient";
import { listMatrices, type MatrixSummary } from "../../app/contentOps";
import { routeSocialTask, type SocialTaskAction } from "../../app/taskWork";
import { getPathForRoute } from "../../app/routes";

/** Ações usam a tarefa autorizada como origem; nenhum passo dispara publicação. */
export default function SocialTaskActions({ taskId, canCalendar = false }: { taskId: string; canCalendar?: boolean }) {
  const clientId = getActiveClientId();
  const [action, setAction] = useState<SocialTaskAction | null>(null);
  const [matrices, setMatrices] = useState<MatrixSummary[]>([]);
  const [matrixId, setMatrixId] = useState("");
  const [date, setDate] = useState("");
  const [busy, setBusy] = useState(false);
  const [additional, setAdditional] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { setAction(null); setMatrixId(""); setDate(""); setAdditional(false); setError(""); }, [clientId, taskId]);
  async function choose(next: SocialTaskAction) {
    setAction(next); setError("");
    if (next === "existing_matrix") {
      try { const result = await listMatrices(); if (getActiveClientId() === clientId) setMatrices(result.matrices.filter((m) => m.status === "ativa")); }
      catch { setError("Não foi possível carregar as matrizes."); }
    }
  }
  async function submit() {
    if (!action || busy) return;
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
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Não foi possível encaminhar. Tente novamente."); }
    finally { setBusy(false); }
  }
  return <section aria-label="Encaminhar para Social Media"><p><b>Continuar trabalho</b></p>
    <button type="button" className="ds-button" disabled={busy} onClick={() => void choose("new_matrix")}>Criar nova Matriz</button>{" "}
    <button type="button" className="ds-button" disabled={busy} onClick={() => void choose("existing_matrix")}>Inserir em Matriz existente</button>{" "}
    {canCalendar ? <button type="button" className="ds-button" disabled={busy} onClick={() => void choose("calendar")}>Inserir no Calendário</button> : null}
    {action === "existing_matrix" ? <label>Matriz <select value={matrixId} onChange={(e) => setMatrixId(e.target.value)}><option value="">Selecione…</option>{matrices.map((m) => <option key={m.id} value={m.id}>Matriz de {m.week_start}</option>)}</select></label> : null}
    {action === "calendar" ? <label>Data <input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label> : null}
    {action ? <label><input type="checkbox" checked={additional} onChange={(e) => setAdditional(e.target.checked)} /> Criar entrega adicional</label> : null}
    {action ? <button type="button" className="ds-button is-primary" disabled={busy || (action === "calendar" && !date) || (action === "existing_matrix" && !matrixId)} onClick={() => void submit()}>{busy ? "Encaminhando…" : "Confirmar"}</button> : null}
    {error ? <p role="alert">{error}</p> : null}
  </section>;
}
