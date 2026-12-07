import { useEffect, useState } from "react";
import Shell from "../components/Shell";
import PageHeader from "../components/data/PageHeader";
import { http } from "../app/api";
import { TASK_STATUS, type TaskStatus } from "../app/crm";
import "../styles/my-tasks.css";

type Task = { id: string; client_id: string; title: string; status: TaskStatus; priority: string; due_date: string | null; assignee_name: string | null };
const MOVES: Record<string, string[]> = {pending:["in_progress","cancelled"],in_progress:["pending","completed","cancelled"],changes:["in_progress","cancelled"],completed:["in_progress"],cancelled:["pending"]};
type Result = { tasks: Task[]; has_more: boolean };
type Context = { overdue: number; due_today: number; partial: boolean; status_counts: Record<string, number> };
export default function AgencyTasks({ clients, onOpenTask }: { clients: {client_id: string; name: string}[]; onOpenTask: (clientId: string, taskId: string) => void }) {
  const [view, setView] = useState<"kanban" | "list">("kanban");
  const [client, setClient] = useState("");
  const [priority, setPriority] = useState("");
  const [assignee, setAssignee] = useState("");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [context, setContext] = useState<Context | null>(null);
  const [moving, setMoving] = useState(false);
  const [moveError, setMoveError] = useState("");
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let alive = true;
    setData(null); setError("");
    const p = new URLSearchParams({offset: String(offset), limit: "200"});
    if (client) p.set("client_id", client);
    if (status) p.set("status", status);
    if (priority) p.set("priority", priority);
    if (assignee.trim()) p.set("assignee", assignee.trim());
    http<Result>("/api/agency/tasks?" + p).then(r => {if (alive) setData(r);}).catch(() => {if (alive) setError("Não foi possível carregar as tarefas.");});
    return () => {alive = false;};
  }, [client, status, priority, assignee, offset, refresh]);
  useEffect(() => {
    let alive = true;
    setContext(null);
    http<Context>("/api/agency/tasks/operational-context").then(r => {if (alive) setContext(r);}).catch(() => {});
    return () => {alive = false;};
  }, [refresh]);
  async function move(task: Task, target: string) {
    if (moving || !MOVES[task.status]?.includes(target)) return;
    if (target === "cancelled" && !window.confirm("Cancelar esta tarefa?")) return;
    setMoving(true); setMoveError("");
    try {
      await http(`/api/clients/${encodeURIComponent(task.client_id)}/crm/tasks/${encodeURIComponent(task.id)}/transition`, {method:"POST",body:JSON.stringify({status:target})});
      setRefresh(v => v+1);
    } catch (err) { setMoveError(err instanceof Error ? err.message : "Movimentação não permitida."); }
    finally {setMoving(false);}
  }
  return <Shell title="Minhas tarefas" variant="editorial"><div className="ds-page myTasksPage">
    <PageHeader title="Minhas tarefas" controls={<button className="ds-button" onClick={() => setRefresh(v => v+1)}>Atualizar</button>} />
    <p>Visão da agência, independente da empresa selecionada. Abra uma tarefa para editar no quadro original.</p>
    {context && <p>Agência: {context.overdue} atrasadas · {context.due_today} para hoje {context.partial ? "(amostra parcial)" : ""}</p>}
    <div className="myTasksFilters">
      <button className="ds-button" aria-pressed={view === "kanban"} onClick={() => setView("kanban")}>Kanban</button>
      <button className="ds-button" aria-pressed={view === "list"} onClick={() => setView("list")}>Lista</button>
      <select aria-label="Empresa" value={client} onChange={e => {setClient(e.target.value);setOffset(0);}}><option value="">Todas as empresas</option>{clients.map(c => <option key={c.client_id} value={c.client_id}>{c.name}</option>)}</select>
      <input aria-label="Responsável" placeholder="Nome exato do responsável" value={assignee} onChange={e => {setAssignee(e.target.value);setOffset(0);}} />
      <select aria-label="Prioridade" value={priority} onChange={e => {setPriority(e.target.value);setOffset(0);}}><option value="">Todas as prioridades</option><option value="low">Baixa</option><option value="medium">Média</option><option value="high">Alta</option><option value="urgent">Urgente</option></select>
      <select aria-label="Status" value={status} onChange={e => {setStatus(e.target.value);setOffset(0);}}><option value="">Todos os status</option>{Object.entries(TASK_STATUS).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select>
    </div>
    {moveError && <p role="alert">{moveError}</p>}
    {error ? <p role="alert">{error}</p> : !data ? <p role="status">Carregando…</p> : view === "kanban" ? <div style={{display:"flex",gap:12,overflowX:"auto",paddingBottom:16}} aria-label="Kanban de tarefas">{Object.entries(TASK_STATUS).filter(([key]) => !status || key === status).map(([key,label]) => {
      const cards = data.tasks.filter(t => t.status === key);
      return <section key={key} onDragOver={e => {if (!moving) e.preventDefault();}} onDrop={e => {e.preventDefault(); const task = data.tasks.find(t => t.id === e.dataTransfer.getData("text/plain")); if (task) void move(task,key);}} className="myTasksGroup" style={{minWidth:260,flex:"1 0 260px"}}><h2>{label} <span>{cards.length}</span></h2><ul>{cards.map(t => <li key={t.id} draggable={!moving && Boolean(MOVES[t.status]?.length)} onDragStart={e => e.dataTransfer.setData("text/plain",t.id)}><button className="myTaskRow" onClick={() => onOpenTask(t.client_id,t.id)}><span className="myTaskClient">{clients.find(c => c.client_id === t.client_id)?.name || t.client_id}</span><strong className="myTaskTitle">{t.title}</strong><span className="myTaskMeta">{t.assignee_name || "Sem responsável"} · {t.priority} · {t.due_date || "Sem prazo"}</span></button>{Boolean(MOVES[t.status]?.length) && <select aria-label={`Mover ${t.title}`} disabled={moving} value="" onChange={e => void move(t,e.target.value)}><option value="">Mover para…</option>{MOVES[t.status].map(target => <option key={target} value={target}>{TASK_STATUS[target as TaskStatus]}</option>)}</select>}</li>)}</ul></section>;
    })}</div> : <section className="myTasksGroup"><h2>Tarefas</h2><ul>{data.tasks.map(t => <li key={t.id}><button className="myTaskRow" onClick={() => onOpenTask(t.client_id,t.id)}><span className="myTaskClient">{clients.find(c => c.client_id === t.client_id)?.name || t.client_id}</span><strong className="myTaskTitle">{t.title}</strong><span className="myTaskMeta">{TASK_STATUS[t.status]} · {t.assignee_name || "Sem responsável"} · {t.due_date || "Sem prazo"}</span></button></li>)}</ul>{!data.tasks.length && <p>Nenhuma tarefa.</p>}</section>}
    <p>Os cartões e contagens do quadro correspondem à página atual. Clique para editar a tarefa original.</p>
    <button className="ds-button" disabled={!offset} onClick={() => setOffset(v => Math.max(0,v-200))}>Anterior</button> <button className="ds-button" disabled={!data?.has_more} onClick={() => setOffset(v => v+200)}>Próxima</button>
  </div></Shell>;
}
