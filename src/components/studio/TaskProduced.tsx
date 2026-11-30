import { useEffect, useState } from "react";
import { ArrowRight } from "lucide-react";
import { listProduced, setProducedCompletion, type ProducedItem } from "../../app/taskWork";
import { getPathForRoute, type AppRoute } from "../../app/routes";

/** "Ir para o job": no detalhe da tarefa, o que foi produzido a partir dela; cada item abre direto no lugar dele. */
export default function TaskProduced({ taskId, canComplete = false }: { taskId: string; canComplete?: boolean }) {
  const [items, setItems] = useState<ProducedItem[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    listProduced(taskId).then((r) => { if (alive) setItems(r.items); }).catch(() => { if (alive) setItems([]); });
    return () => { alive = false; };
  }, [taskId]);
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
  return <section className="taskProduced" aria-label="Produzido a partir desta tarefa">
    <h3>Produzido a partir desta tarefa</h3>
    <ul>{items.map((item) => <li key={`${item.module}:${item.record_id}`}>
      <button type="button" disabled={!item.route} onClick={() => open(item)}>
        <span><small>{item.module_label}{item.deliverable ? ` · ${item.deliverable}` : ""}</small>
          <b>{item.name}</b>{item.status ? <em>{item.status}</em> : null}</span>
        {item.route ? <ArrowRight size={16} aria-hidden="true" /> : null}
      </button>
      {canComplete ? <button type="button" className="ds-link is-quiet" disabled={busy === item.link_id}
        onClick={() => void toggle(item)}>{item.completed_at ? "Reabrir entregável" : "Marcar entregável concluído"}</button> : null}
    </li>)}</ul>
  </section>;
}
