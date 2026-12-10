import { useEffect, useState } from "react";
import { CalendarDays, Columns3, List, Plus, RefreshCw, UserRound } from "lucide-react";
import { todayInSaoPaulo } from "../app/today";
import Modal from "../components/Modal";
import Shell from "../components/Shell";
import PageHeader from "../components/data/PageHeader";
import { http } from "../app/api";
import { TASK_STATUS, TASK_PRIORITY, dueInfo, taskChanged, type TaskStatus } from "../app/crm";
import "../styles/my-tasks.css";
import "../styles/studio.css";
import "../styles/companies.css";
import "../styles/agency-calendar.css";

type Task = { id: string; client_id: string; title: string; status: TaskStatus; priority: string; due_date: string | null; assignee_name: string | null };
const MOVES: Record<string, string[]> = {pending:["in_progress","cancelled"],in_progress:["pending","completed","cancelled"],changes:["in_progress","cancelled"],completed:["in_progress"],cancelled:["pending"]};
type Result = { tasks: Task[]; has_more: boolean };
type Context = { overdue: number; due_today: number; partial: boolean; status_counts: Record<string, number> };
export default function AgencyTasks({ clients, onOpenTask }: { clients: {client_id: string; name: string}[]; onOpenTask: (clientId: string, taskId: string) => void }) {
  const [view, setView] = useState<"kanban" | "list" | "calendar">("kanban");
  const [month, setMonth] = useState(() => todayInSaoPaulo().slice(0, 7));
  const [client, setClient] = useState("");
  const [priority, setPriority] = useState("");
  const [assignee, setAssignee] = useState("");
  const [assignees, setAssignees] = useState<string[]>([]);
  const [assigneesError, setAssigneesError] = useState(false);
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [context, setContext] = useState<Context | null>(null);
  const [creating, setCreating] = useState(false);
  const [draftClient, setDraftClient] = useState("");
  const [draftTitle, setDraftTitle] = useState("");
  const [draftNotes, setDraftNotes] = useState("");
  const [draftDue, setDraftDue] = useState("");
  const [draftPriority, setDraftPriority] = useState("medium");
  const [createError, setCreateError] = useState("");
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
    if (assignee) p.set("assignee", assignee);
    http<Result>("/api/agency/tasks?" + p).then(r => {if (alive) setData(r);}).catch(() => {if (alive) setError("Não foi possível carregar as tarefas.");});
    return () => {alive = false;};
  }, [client, status, priority, assignee, offset, refresh]);
  useEffect(() => {
    let alive = true;
    setContext(null);
    http<Context>("/api/agency/tasks/operational-context").then(r => {if (alive) setContext(r);}).catch(() => {});
    return () => {alive = false;};
  }, [refresh]);
  useEffect(() => {
    let alive = true;
    setAssigneesError(false);
    http<{ assignees: string[] }>("/api/agency/tasks/assignees")
      .then(result => { if (alive) setAssignees(result.assignees); })
      .catch(() => { if (alive) setAssigneesError(true); });
    return () => { alive = false; };
  }, [refresh]);
  function openCreate(day = "") {
    setDraftClient(client);
    setDraftDue(day);
    setCreateError("");
    setCreating(true);
  }
  function closeCreate() {
    if (!saving) setCreating(false);
  }
  async function create() {
    if (saving || !draftTitle.trim() || !clients.some(c => c.client_id === draftClient)) return;
    setSaving(true); setCreateError("");
    try {
      taskChanged(await http(`/api/clients/${encodeURIComponent(draftClient)}/crm/tasks`, {method:"POST",body:JSON.stringify({title:draftTitle.trim(),notes:draftNotes.trim() || null,due_date:draftDue || null,priority:draftPriority,visible_to_client:false})}));
      setCreating(false); setDraftTitle(""); setDraftNotes(""); setDraftDue(""); setDraftPriority("medium"); setOffset(0); setRefresh(v => v+1);
    } catch (err) {setCreateError(err instanceof Error ? err.message : "Não foi possível criar a tarefa.");}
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
  return <Shell title="Minhas tarefas" variant="editorial"><div className="ds-page studioPage mugoBrand agencyTasksPage">
    <PageHeader title="Minhas tarefas" back={false} dateline="Tarefas de todos os clientes da agência" controls={
      <div className="agencyTasksActions">
        <button type="button" className="ds-button" onClick={() => setRefresh(v => v + 1)}><RefreshCw size={15} aria-hidden="true" /> Atualizar</button>
        <button type="button" className="ds-button is-primary" aria-haspopup="dialog" onClick={() => openCreate()}><Plus size={17} aria-hidden="true" /> Nova tarefa</button>
      </div>
    } />
    {context && <div className="agencyTasksSummary" aria-label="Prazos da agência">
      <span className="agencyTasksOverdue"><strong>{context.overdue}</strong> atrasadas</span>
      <span><strong>{context.due_today}</strong> para hoje</span>
      {context.partial && <small>Contagem parcial</small>}
    </div>}
    <Modal open={creating} title="Nova tarefa interna" onClose={closeCreate}>
    <form className="agencyTasksForm" onSubmit={e => {e.preventDefault();void create();}}>
      <label className="agencyTasksFullField">Cliente<select required value={draftClient} onChange={e => setDraftClient(e.target.value)}><option value="">Selecione o cliente</option>{clients.map(c => <option key={c.client_id} value={c.client_id}>{c.name}</option>)}</select></label>
      <label className="agencyTasksFullField">Título<input placeholder="Ex.: Revisar o calendário de dezembro" required maxLength={200} value={draftTitle} onChange={e => setDraftTitle(e.target.value)} /></label>
      <label className="agencyTasksFullField">O que precisa ser feito?<textarea rows={4} maxLength={4000} value={draftNotes} onChange={e => setDraftNotes(e.target.value)} /></label>
      <label>Prazo<input type="date" value={draftDue} onChange={e => setDraftDue(e.target.value)} /></label>
      <label>Prioridade<select value={draftPriority} onChange={e => setDraftPriority(e.target.value)}>{Object.entries(TASK_PRIORITY).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      {createError && <p className="agencyTasksFullField agencyTasksFormError" role="alert">{createError}</p>}
      <div className="agencyTasksActions agencyTasksFullField">
        <button className="ds-button" type="button" disabled={saving} onClick={closeCreate}>Cancelar</button>
        <button className="ds-button is-primary" type="submit" disabled={saving}>{saving ? "Salvando…" : "Salvar tarefa interna"}</button>
      </div>
    </form>
    </Modal>
    <div className="agencyTasksToolbar">
      <div className="agencyTasksViews" role="group" aria-label="Visualização">
        <button type="button" aria-pressed={view === "kanban"} onClick={() => setView("kanban")}><Columns3 size={15} aria-hidden="true" /> Kanban</button>
        <button type="button" aria-pressed={view === "list"} onClick={() => setView("list")}><List size={15} aria-hidden="true" /> Lista</button>
        <button type="button" aria-pressed={view === "calendar"} onClick={() => setView("calendar")}><CalendarDays size={15} aria-hidden="true" /> Agenda</button>
      </div>
      <div className="agencyTasksFilters">
        <label className="agencyTasksAssignee">
          <span><UserRound size={14} aria-hidden="true" /> Responsável</span>
          <select value={assignee} onChange={e => { setAssignee(e.target.value); setOffset(0); }}>
            <option value="">Todos os responsáveis</option>
            {assignee && !assignees.includes(assignee) && <option value={assignee}>{assignee}</option>}
            {assignees.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <select aria-label="Empresa" value={client} onChange={e => {setClient(e.target.value);setOffset(0);}}><option value="">Todas as empresas</option>{clients.map(c => <option key={c.client_id} value={c.client_id}>{c.name}</option>)}</select>
        <select aria-label="Prioridade" value={priority} onChange={e => {setPriority(e.target.value);setOffset(0);}}><option value="">Todas as prioridades</option>{Object.entries(TASK_PRIORITY).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select aria-label="Status" value={status} onChange={e => {setStatus(e.target.value);setOffset(0);}}><option value="">Todos os status</option>{Object.entries(TASK_STATUS).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select>
      </div>
    </div>
    {assigneesError && <p role="status">Não foi possível carregar os responsáveis. Use Atualizar para tentar novamente.</p>}
    {moveError && <p role="alert">{moveError}</p>}
    {error ? <p role="alert">{error}</p> : !data ? <p role="status">Carregando…</p> : view === "calendar" ? <AgencyCalendar month={month} setMonth={setMonth} tasks={data.tasks} clients={clients} onOpenTask={onOpenTask} onCreate={openCreate} partial={data.has_more || offset>0}/>  : view === "kanban" ? <div className="taskBoardWrap"><div className="kanban is-compact taskBoard" aria-label="Quadro de tarefas">{Object.entries(TASK_STATUS).filter(([key]) => !status || key === status).map(([key,label]) => {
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
    {Boolean(offset || data?.has_more) && <nav className="agencyTasksActions agencyTasksPagination" aria-label="Paginação das tarefas">
      <button type="button" className="ds-button" disabled={!data || !offset} onClick={() => setOffset(v => Math.max(0, v - 200))}>Anterior</button>
      <span>Página {offset / 200 + 1}</span>
      <button type="button" className="ds-button" disabled={!data?.has_more} onClick={() => setOffset(v => v + 200)}>Próxima</button>
    </nav>}
  </div></Shell>;
}

function AgencyCalendar({tasks,clients,onOpenTask,onCreate,partial,month,setMonth}:{month:string;setMonth:(month:string)=>void;tasks:Task[];clients:{client_id:string;name:string}[];onOpenTask:(clientId:string,taskId:string)=>void;onCreate:(day:string)=>void;partial:boolean}){
 const today=todayInSaoPaulo();
 const [year,m]=month.split("-").map(Number);
 const first=new Date(year,m-1,1);
 const start=new Date(year,m-1,1-(first.getDay()+6)%7);
 const dateKey=(d:Date)=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-");
 const change=(delta:number)=>setMonth(dateKey(new Date(year,m-1+delta,1)).slice(0,7));
 const days=Array.from({length:42},(_,i)=>new Date(start.getFullYear(),start.getMonth(),start.getDate()+i));
 const taskButton=(t:Task)=><button type="button" key={t.client_id+":"+t.id} className={"agencyCalendarTask status-"+t.status} onClick={()=>onOpenTask(t.client_id,t.id)} title={t.title+" · "+TASK_STATUS[t.status]}><small>{clients.find(c=>c.client_id===t.client_id)?.name||t.client_id}</small><strong>{t.title}</strong><span>{TASK_STATUS[t.status]}</span></button>;
 return <section className="agencyCalendar">
 <header><h2>{first.toLocaleDateString("pt-BR",{month:"long",year:"numeric"})}</h2><div><button className="ds-button" onClick={()=>change(-1)} aria-label="Mês anterior">‹</button><button className="ds-button" onClick={()=>setMonth(today.slice(0,7))}>Hoje</button><button className="ds-button" onClick={()=>change(1)} aria-label="Próximo mês">›</button></div></header>
 {partial&&<p role="status">Agenda parcial: exibe apenas as tarefas da página carregada. Use os filtros ou a paginação para consultar as demais.</p>}
 <div className="agencyCalendarScroll"><div className="agencyCalendarGrid">{["Seg","Ter","Qua","Qui","Sex","Sáb","Dom"].map(d=><div className="agencyCalendarWeekday" key={d}>{d}</div>)}{days.map(d=>{const key=dateKey(d);return <div key={key} className={"agencyCalendarDay"+(key===today?" is-today":"")+(d.getMonth()!==m-1?" is-outside":"")}><div className="agencyCalendarDate"><span>{d.getDate()}</span><button type="button" aria-label={"Nova tarefa em "+key} onClick={()=>onCreate(key)}>+</button></div>{tasks.filter(t=>t.due_date?.slice(0,10)===key).map(taskButton)}</div>})}</div></div>
 {tasks.some(t=>!t.due_date)&&<details><summary>Tarefas sem prazo ({tasks.filter(t=>!t.due_date).length})</summary>{tasks.filter(t=>!t.due_date).map(taskButton)}</details>}
 </section>;
}
