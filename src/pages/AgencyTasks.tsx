import { useEffect, useState } from "react";
import Shell from "../components/Shell";
import PageHeader from "../components/data/PageHeader";
import { http } from "../app/api";
import { TASK_STATUS, TASK_PRIORITY, dueInfo, taskChanged, type TaskStatus } from "../app/crm";
import "../styles/my-tasks.css";
import "../styles/studio.css";
import "../styles/agency-calendar.css";

type Task = { id: string; client_id: string; title: string; status: TaskStatus; priority: string; due_date: string | null; assignee_name: string | null };
const MOVES: Record<string, string[]> = {pending:["in_progress","cancelled"],in_progress:["pending","completed","cancelled"],changes:["in_progress","cancelled"],completed:["in_progress"],cancelled:["pending"]};
type Result = { tasks: Task[]; has_more: boolean };
type Context = { overdue: number; due_today: number; partial: boolean; status_counts: Record<string, number> };
export default function AgencyTasks({ clients, onOpenTask }: { clients: {client_id: string; name: string}[]; onOpenTask: (clientId: string, taskId: string) => void }) {
  const [view, setView] = useState<"kanban" | "list" | "calendar">("kanban");
  const [client, setClient] = useState("");
  const [priority, setPriority] = useState("");
  const [assignee, setAssignee] = useState("");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [context, setContext] = useState<Context | null>(null);
  const [creating, setCreating] = useState(false);
  const [draftClient, setDraftClient] = useState("");
  const [draftTitle, setDraftTitle] = useState("");
  const [draftDue, setDraftDue] = useState("");
  const [draftPriority, setDraftPriority] = useState("medium");
  const [saving, setSaving] = useState(false);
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
    async function load() {
      if (view !== "calendar") return http<Result>("/api/agency/tasks?" + p);
      const tasks: Task[] = [];
      const seen = new Set<string>();
      for (let page = 0; page < 100 && alive; page++) {
        p.set("offset", String(page * 200));
        const result = await http<Result>("/api/agency/tasks?" + p);
        for (const task of result.tasks) {
          const key = task.client_id + ":" + task.id;
          if (!seen.has(key)) { seen.add(key); tasks.push(task); }
        }
        if (!result.has_more) return {tasks, has_more:false};
        if (!result.tasks.length) break;
      }
      return {tasks, has_more:true};
    }
    load().then(r => {if (alive) setData(r);}).catch(() => {if (alive) setError("Não foi possível carregar as tarefas.");});
    return () => {alive = false;};
  }, [client, status, priority, assignee, offset, refresh, view]);
  useEffect(() => {
    let alive = true;
    setContext(null);
    http<Context>("/api/agency/tasks/operational-context").then(r => {if (alive) setContext(r);}).catch(() => {});
    return () => {alive = false;};
  }, [refresh]);
  async function create() {
    if (saving || !draftTitle.trim() || !clients.some(c => c.client_id === draftClient)) return;
    setSaving(true); setMoveError("");
    try {
      taskChanged(await http(`/api/clients/${encodeURIComponent(draftClient)}/crm/tasks`, {method:"POST",body:JSON.stringify({title:draftTitle.trim(),due_date:draftDue || null,priority:draftPriority,visible_to_client:false})}));
      setCreating(false); setDraftTitle(""); setDraftDue(""); setOffset(0); setRefresh(v => v+1);
    } catch (err) {setMoveError(err instanceof Error ? err.message : "Não foi possível criar a tarefa.");}
    finally {setSaving(false);}
  }
  async function move(task: Task, target: string) {
    if (moving || !MOVES[task.status]?.includes(target)) return;
    if (target === "cancelled" && !window.confirm("Cancelar esta tarefa?")) return;
    setMoving(true); setMoveError("");
    try {
      taskChanged(await http(`/api/clients/${encodeURIComponent(task.client_id)}/crm/tasks/${encodeURIComponent(task.id)}/transition`, {method:"POST",body:JSON.stringify({status:target})}));
      setRefresh(v => v+1);
    } catch (err) { setMoveError(err instanceof Error ? err.message : "Movimentação não permitida."); }
    finally {setMoving(false);}
  }
  return <Shell title="Minhas tarefas" variant="editorial"><div className="ds-page studioPage mugoBrand">
    <PageHeader title="Minhas tarefas" controls={<button className="ds-button" onClick={() => setRefresh(v => v+1)}>Atualizar</button>} />
    <p>Visão da agência, independente da empresa selecionada. Abra uma tarefa para editar no quadro original.</p>
    {context && <p>Agência: {context.overdue} atrasadas · {context.due_today} para hoje {context.partial ? "(amostra parcial)" : ""}</p>}
    <button className="ds-button" onClick={() => {setDraftClient(client);setCreating(v => !v);}}>Nova tarefa</button>
    {creating && <form onSubmit={e => {e.preventDefault();void create();}}>
      <label>Cliente <select required value={draftClient} onChange={e => setDraftClient(e.target.value)}><option value="">Selecione o cliente</option>{clients.map(c => <option key={c.client_id} value={c.client_id}>{c.name}</option>)}</select></label>
      <label>Título <input required maxLength={200} value={draftTitle} onChange={e => setDraftTitle(e.target.value)} /></label>
      <label>Prazo <input type="date" value={draftDue} onChange={e => setDraftDue(e.target.value)} /></label>
      <label>Prioridade <select value={draftPriority} onChange={e => setDraftPriority(e.target.value)}>{Object.entries(TASK_PRIORITY).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      <button className="ds-button" type="submit" disabled={saving}>Salvar tarefa interna</button>
    </form>}
    <div className="taskToolbar">
      <button className="ds-button" aria-pressed={view === "kanban"} onClick={() => setView("kanban")}>Kanban</button>
      <button className="ds-button" aria-pressed={view === "list"} onClick={() => setView("list")}>Lista</button>
      <button className="ds-button" aria-pressed={view === "calendar"} onClick={() => setView("calendar")}>Agenda</button>
      <select aria-label="Empresa" value={client} onChange={e => {setClient(e.target.value);setOffset(0);}}><option value="">Todas as empresas</option>{clients.map(c => <option key={c.client_id} value={c.client_id}>{c.name}</option>)}</select>
      <input aria-label="Responsável" placeholder="Nome exato do responsável" value={assignee} onChange={e => {setAssignee(e.target.value);setOffset(0);}} />
      <select aria-label="Prioridade" value={priority} onChange={e => {setPriority(e.target.value);setOffset(0);}}><option value="">Todas as prioridades</option><option value="low">Baixa</option><option value="medium">Média</option><option value="high">Alta</option><option value="urgent">Urgente</option></select>
      <select aria-label="Status" value={status} onChange={e => {setStatus(e.target.value);setOffset(0);}}><option value="">Todos os status</option>{Object.entries(TASK_STATUS).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select>
    </div>
    {moveError && <p role="alert">{moveError}</p>}
    {error ? <p role="alert">{error}</p> : !data ? <p role="status">Carregando…</p> : view === "calendar" ? <AgencyCalendar tasks={data.tasks} clients={clients} onOpenTask={onOpenTask} onCreate={day=>{setDraftClient(client);setDraftDue(day);setCreating(true);}} partial={data.has_more}/>  : view === "kanban" ? <div className="taskBoardWrap"><div className="kanban is-compact taskBoard" aria-label="Quadro de tarefas">{Object.entries(TASK_STATUS).filter(([key]) => !status || key === status).map(([key,label]) => {
      const cards = data.tasks.filter(t => t.status === key);
      return <section key={key} className={`kanbanCol is-task-${key}`} aria-label={label} onDragOver={e => {if (!moving) e.preventDefault();}} onDrop={e => {e.preventDefault();const task = data.tasks.find(t => t.id === e.dataTransfer.getData("text/plain"));if (task) void move(task,key);}}>
        <header><b>{label}</b><span>{cards.length}</span></header>
        {cards.map(t => <div key={t.id} draggable={!moving && Boolean(MOVES[t.status]?.length)} onDragStart={e => {e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("text/plain",t.id);}}>
          <article className={`kanbanCard taskCard${dueInfo(t.due_date).late && !["completed","cancelled"].includes(t.status) ? " is-late" : ""}`} onClick={() => onOpenTask(t.client_id,t.id)}>
            <small className="taskFromCalendar is-quiet">{clients.find(c => c.client_id === t.client_id)?.name || t.client_id}</small>
            <button type="button" className="kanbanTitle" onClick={e => {e.stopPropagation();onOpenTask(t.client_id,t.id);}}>{t.title}</button>
            <div className="taskMeta"><span className={dueInfo(t.due_date).late && !["completed","cancelled"].includes(t.status) ? "taskDue is-late" : "taskDue"}>{dueInfo(t.due_date).label}</span>{t.priority && <span className={`taskPrio is-${t.priority}`}>{TASK_PRIORITY[t.priority] || t.priority}</span>}</div>
            <small className="taskWho"><span className="taskAssigneeBadge"><i style={{background:"#9aa3ad"}} aria-hidden="true"/>{t.assignee_name || "Sem responsável"}</span></small>
            {Boolean(MOVES[t.status]?.length) && <select aria-label={`Mover ${t.title}`} disabled={moving} value="" onClick={e => e.stopPropagation()} onChange={e => void move(t,e.target.value)}><option value="">Mover para…</option>{MOVES[t.status].map(target => <option key={target} value={target}>{TASK_STATUS[target as TaskStatus]}</option>)}</select>}
          </article>
        </div>)}
        {!cards.length && <p className="taskColEmpty">Nada aqui.</p>}
      </section>;
    })}</div></div> : <section className="myTasksGroup"><h2>Tarefas</h2><ul>{data.tasks.map(t => <li key={t.id}><button className="myTaskRow" onClick={() => onOpenTask(t.client_id,t.id)}><span className="myTaskClient">{clients.find(c => c.client_id === t.client_id)?.name || t.client_id}</span><strong className="myTaskTitle">{t.title}</strong><span className="myTaskMeta">{TASK_STATUS[t.status]} · {t.assignee_name || "Sem responsável"} · {t.due_date || "Sem prazo"}</span></button></li>)}</ul>{!data.tasks.length && <p>Nenhuma tarefa.</p>}</section>}
    {view !== "calendar" && <p>Os cartões e contagens do quadro correspondem à página atual. Clique para editar a tarefa original.</p>}
    {view !== "calendar" && <><button className="ds-button" disabled={!offset} onClick={() => setOffset(v => Math.max(0,v-200))}>Anterior</button> <button className="ds-button" disabled={!data?.has_more} onClick={() => setOffset(v => v+200)}>Próxima</button></>}
  </div></Shell>;
}

function AgencyCalendar({tasks,clients,onOpenTask,onCreate,partial}:{tasks:Task[];clients:{client_id:string;name:string}[];onOpenTask:(clientId:string,taskId:string)=>void;onCreate:(day:string)=>void;partial:boolean}){
 const today=new Intl.DateTimeFormat("sv-SE",{timeZone:"America/Sao_Paulo",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
 const [month,setMonth]=useState(today.slice(0,7));
 const [year,m]=month.split("-").map(Number);
 const first=new Date(year,m-1,1);
 const start=new Date(year,m-1,1-(first.getDay()+6)%7);
 const dateKey=(d:Date)=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-");
 const change=(delta:number)=>setMonth(dateKey(new Date(year,m-1+delta,1)).slice(0,7));
 const days=Array.from({length:42},(_,i)=>new Date(start.getFullYear(),start.getMonth(),start.getDate()+i));
 const taskButton=(t:Task)=><button type="button" key={t.client_id+":"+t.id} className={"agencyCalendarTask status-"+t.status} onClick={()=>onOpenTask(t.client_id,t.id)} title={t.title+" · "+TASK_STATUS[t.status]}><small>{clients.find(c=>c.client_id===t.client_id)?.name||t.client_id}</small><strong>{t.title}</strong><span>{TASK_STATUS[t.status]}</span></button>;
 return <section className="agencyCalendar">
 <header><h2>{first.toLocaleDateString("pt-BR",{month:"long",year:"numeric"})}</h2><div><button className="ds-button" onClick={()=>change(-1)} aria-label="Mês anterior">‹</button><button className="ds-button" onClick={()=>setMonth(today.slice(0,7))}>Hoje</button><button className="ds-button" onClick={()=>change(1)} aria-label="Próximo mês">›</button></div></header>
 {partial&&<p role="status">Agenda parcial: limite de consulta atingido. Use os filtros para reduzir o volume de tarefas.</p>}
 <div className="agencyCalendarScroll"><div className="agencyCalendarGrid">{["Seg","Ter","Qua","Qui","Sex","Sáb","Dom"].map(d=><div className="agencyCalendarWeekday" key={d}>{d}</div>)}{days.map(d=>{const key=dateKey(d);return <div key={key} className={"agencyCalendarDay"+(key===today?" is-today":"")+(d.getMonth()!==m-1?" is-outside":"")}><div className="agencyCalendarDate"><span>{d.getDate()}</span><button type="button" aria-label={"Nova tarefa em "+key} onClick={()=>onCreate(key)}>+</button></div>{tasks.filter(t=>t.due_date?.slice(0,10)===key).map(taskButton)}</div>})}</div></div>
 {tasks.some(t=>!t.due_date)&&<details><summary>Tarefas sem prazo ({tasks.filter(t=>!t.due_date).length})</summary>{tasks.filter(t=>!t.due_date).map(taskButton)}</details>}
 </section>;
}
