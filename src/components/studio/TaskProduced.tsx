import { useEffect, useState } from "react";
import { ArrowRight } from "lucide-react";
import { assignTaskDeliverable, listProduced, listTaskRequirements, setProducedCompletion, setTaskRequirementCompletion, type ProducedItem, type TaskRequirement } from "../../app/taskWork";
import { getPathForRoute, type AppRoute } from "../../app/routes";
import { getActiveClientId } from "../../app/activeClient";

/** "Ir para o job": no detalhe da tarefa, o que foi produzido a partir dela; cada item abre direto no lugar dele. */
export default function TaskProduced({ taskId, canComplete = false, onRequirementsChanged }: { taskId: string; canComplete?: boolean; onRequirementsChanged?: () => void }) {
  const clientId = getActiveClientId();
  const [items, setItems] = useState<ProducedItem[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [requirements, setRequirements] = useState<TaskRequirement[] | null>(null);
  const [error, setError] = useState("");
  const [form, setForm] = useState<{ linkId: string; newId: string; requirementId: string; title: string; role: "final" | "intermediate"; approval: boolean } | null>(null);
  useEffect(() => {
    let alive = true;
    listProduced(taskId).then((r) => { if (alive && getActiveClientId() === clientId) setItems(r.items); }).catch(() => { if (alive && getActiveClientId() === clientId) setItems([]); });
    if (canComplete) listTaskRequirements(taskId).then((r) => { if (alive && getActiveClientId() === clientId) setRequirements(r.requirements); })
      .catch(() => { if (alive) { setRequirements(null); setError("Não foi possível carregar os entregáveis obrigatórios."); } });
    return () => { alive = false; };
  }, [taskId, clientId, canComplete]);
  if (!items || !items.length) return null;
  function open(item: ProducedItem) {
    if (!item.route) return;
    window.history.pushState({}, document.title, `${getPathForRoute(item.route as AppRoute)}${item.query ? `?${item.query}` : ""}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }
  async function toggle(item: ProducedItem) {
    setBusy(item.link_id);
    try {
      await setProducedCompletion(taskId, item.link_id, !item.completed_at);
      const response = await listProduced(taskId);
      setItems(response.items);
    } finally { setBusy(null); }
  }
  async function assign() {
    if (!form || getActiveClientId() !== clientId) return;
    const existing = requirements?.find((r) => r.id === form.requirementId);
    setBusy(form.linkId); setError("");
    try {
      await assignTaskDeliverable(taskId, { requirement_id: existing?.id || form.newId, link_id: form.linkId,
        title: existing?.title || form.title.trim(), approval_required: existing?.approval_required ?? form.approval, content_role: form.role });
      const result = await listTaskRequirements(taskId);
      if (getActiveClientId() !== clientId) return;
      setRequirements(result.requirements); setForm(null); onRequirementsChanged?.();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Não foi possível associar o conteúdo."); }
    finally { setBusy(null); }
  }
  async function complete(requirement: TaskRequirement) {
    if (getActiveClientId() !== clientId) return;
    setBusy(requirement.id); setError("");
    try {
      await setTaskRequirementCompletion(taskId, requirement.id, !requirement.completed_at);
      const result = await listTaskRequirements(taskId);
      if (getActiveClientId() !== clientId) return;
      setRequirements(result.requirements); onRequirementsChanged?.();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Não foi possível atualizar o entregável."); }
    finally { setBusy(null); }
  }
  return <section className="taskProduced" aria-label="Produzido a partir desta tarefa">
    <h3>Produzido a partir desta tarefa</h3>
    {error ? <p role="alert">{error}</p> : null}
    {requirements?.length ? <div><h4>Entregáveis obrigatórios</h4><ul>{requirements.map((r) => <li key={r.id}>
      <span>{r.title}{r.approval_required ? " · exige aprovação" : ""}</span>
      {canComplete ? <button type="button" className="ds-link is-quiet" disabled={Boolean(busy)} onClick={() => void complete(r)}>
        {r.completed_at ? "Reabrir requisito" : "Concluir requisito"}</button> : null}
    </li>)}</ul></div> : null}
    <ul>{items.map((item) => <li key={`${item.module}:${item.record_id}`}>
      <button type="button" disabled={!item.route} onClick={() => open(item)}>
        <span><small>{item.module_label}{item.deliverable ? ` · ${item.deliverable}` : ""}</small>
          <b>{item.name}</b>{item.status ? <em>{item.status}</em> : null}</span>
        {item.route ? <ArrowRight size={16} aria-hidden="true" /> : null}
      </button>
      {canComplete ? <button type="button" className="ds-link is-quiet" disabled={busy === item.link_id}
        onClick={() => void toggle(item)}>{item.completed_at ? (requirements?.length ? "Reabrir conteúdo" : "Reabrir entregável") : (requirements?.length ? "Marcar conteúdo concluído" : "Marcar entregável concluído")}</button> : null}
      {canComplete && requirements && !item.removed ? <button type="button" className="ds-link is-quiet" disabled={Boolean(busy)}
        onClick={() => { setError(""); setForm({ linkId: item.link_id, newId: crypto.randomUUID(), requirementId: "", title: item.deliverable || item.name, role: "final", approval: false }); }}>
        Associar a entregável obrigatório</button> : null}
    </li>)}</ul>
    {form ? <div aria-label="Classificar conteúdo">
      <label>Entregável<select value={form.requirementId} onChange={(e) => setForm({ ...form, requirementId: e.target.value })}>
        <option value="">Novo entregável</option>{requirements?.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
      </select></label>
      {!form.requirementId ? <><label>Nome<input maxLength={200} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
        <label><input type="checkbox" checked={form.approval} onChange={(e) => setForm({ ...form, approval: e.target.checked })} /> Exige aprovação</label></> : null}
      <label>Este conteúdo é<select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as "final" | "intermediate" })}>
        <option value="final">Resultado final</option><option value="intermediate">Material intermediário</option></select></label>
      <button type="button" disabled={Boolean(busy) || (!form.requirementId && (!form.title.trim() || form.role === "intermediate"))} onClick={() => void assign()}>Confirmar associação</button>
      <button type="button" disabled={Boolean(busy)} onClick={() => setForm(null)}>Cancelar</button>
    </div> : null}
  </section>;
}
