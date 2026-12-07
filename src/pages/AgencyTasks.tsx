import { useEffect, useState } from "react";
import Shell from "../components/Shell";
import PageHeader from "../components/data/PageHeader";
import { http } from "../app/api";
import { TASK_STATUS, type TaskStatus } from "../app/crm";
import "../styles/my-tasks.css";

type Task = { id: string; client_id: string; title: string; status: TaskStatus; priority: string; due_date: string | null; assignee_name: string | null };
type Result = { tasks: Task[]; has_more: boolean };
type Context = { overdue: number; due_today: number; partial: boolean; status_counts: Record<string, number> };
export default function AgencyTasks({ clients, onOpenTask }: { clients: {client_id: string; name: string}[]; onOpenTask: (clientId: string, taskId: string) => void }) {
  const [client, setClient] = useState("");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [context, setContext] = useState<Context | null>(null);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let alive = true;
    setData(null); setError("");
    const p = new URLSearchParams({offset: String(offset), limit: "200"});
    if (client) p.set("client_id", client);
    if (status) p.set("status", status);
    http<Result>("/api/agency/tasks?" + p).then(r => {if (alive) setData(r);}).catch(() => {if (alive) setError("Não foi possível carregar as tarefas.");});
    return () => {alive = false;};
  }, [client, status, offset, refresh]);
  useEffect(() => {
    let alive = true;
    setContext(null);
    http<Context>("/api/agency/tasks/operational-context").then(r => {if (alive) setContext(r);}).catch(() => {});
    return () => {alive = false;};
  }, [refresh]);
  return <Shell title="Tarefas gerais" variant="editorial"><div className="ds-page myTasksPage">
    <PageHeader title="Tarefas gerais" controls={<button className="ds-button" onClick={() => setRefresh(v => v+1)}>Atualizar</button>} />
    <p>Visão da agência, independente da empresa selecionada. Abra uma tarefa para editar no quadro original.</p>
    {context && <p>Agência: {context.overdue} atrasadas · {context.due_today} para hoje {context.partial ? "(amostra parcial)" : ""}</p>}
    <div className="myTasksFilters">
      <select aria-label="Empresa" value={client} onChange={e => {setClient(e.target.value);setOffset(0);}}><option value="">Todas as empresas</option>{clients.map(c => <option key={c.client_id} value={c.client_id}>{c.name}</option>)}</select>
      <select aria-label="Status" value={status} onChange={e => {setStatus(e.target.value);setOffset(0);}}><option value="">Todos os status</option>{Object.entries(TASK_STATUS).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select>
    </div>
    {error ? <p role="alert">{error}</p> : !data ? <p role="status">Carregando…</p> : <section className="myTasksGroup"><h2>Tarefas</h2><ul>{data.tasks.map(t => <li key={t.id}><button className="myTaskRow" onClick={() => onOpenTask(t.client_id,t.id)}><span className="myTaskClient">{clients.find(c => c.client_id === t.client_id)?.name || t.client_id}</span><strong className="myTaskTitle">{t.title}</strong><span className="myTaskMeta">{TASK_STATUS[t.status]} · {t.assignee_name || "Sem responsável"} · {t.due_date || "Sem prazo"}</span></button></li>)}</ul>{!data.tasks.length && <p>Nenhuma tarefa.</p>}</section>}
    <button className="ds-button" disabled={!offset} onClick={() => setOffset(v => Math.max(0,v-200))}>Anterior</button> <button className="ds-button" disabled={!data?.has_more} onClick={() => setOffset(v => v+200)}>Próxima</button>
  </div></Shell>;
}
