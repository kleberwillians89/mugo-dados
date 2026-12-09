import { actCalendarPlan,listCalendarPlans,PLAN_ACTION,type CalendarPlanReview } from "../app/calendarPlan";
import CalendarPlanPreview from "../components/studio/CalendarPlanPreview";
import { getMatrix, listMatrices, decideMatrixApproval, listFinalMatrices, getFinalMatrix, decideFinalMatrix, PLATFORM_LABEL, type MatrixApprovalSummary, type MatrixApprovalEvent } from "../app/contentOps";
import { decideEmailReview, listEmailReviews, SEGMENT_LABEL, type EmailReviewEntry } from "../app/emailMarketing";
import EmailPreview from "../components/email/EmailPreview";
import { decideRedacaoReview, listRedacaoReviews, type RedacaoReview } from "../app/taskWork";
import "../styles/emailMarketing.css";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CalendarDays, Monitor, Smartphone } from "lucide-react";
import { getActiveClientId, getActiveClientName } from "../app/activeClient";
import {
  CRM_UNAVAILABLE_TEXT,
  TASK_EVENT,
  cancelTask,
  dueInfo,
  listCrmTasks,
  taskApproval,
  taskHistory,
  type CrmTask,
} from "../app/crm";
import {
  STUDIO_FORMATS,
  deleteApprovalContent,
  decideCalendarItem,
  getItemHistory,
  getPipeline,
  localParts,
  sendForApproval,
  updateCalendarItem,
  type ItemEvent,
  type PipelineItem,
} from "../app/studio";
import { publishState } from "../components/studio/publishState";
import { approvalArtSlides } from "../app/artLinks";
import Shell from "../components/Shell";
import PageHeader from "../components/data/PageHeader";
import ApprovalArtPreview from "../components/studio/ApprovalArtPreview";
import PostComments from "../components/studio/PostComments";
import "../styles/studio.css";
import "../styles/approval-workspace.css";

export type ApprovalMode = "internal" | "final";
type PreviewMode = "desktop" | "mobile";
type QueueEntry =
  | { key: string; kind: "calendar"; item: PipelineItem }
  | { key: string; kind: "task"; task: CrmTask }
  | { key: string; kind: "email"; email: EmailReviewEntry }
  | { key: string; kind: "redacao"; review: RedacaoReview }
  | { key: string; kind: "matrix"; matrix: MatrixApprovalSummary }
  | { key:string; kind:"calendar_plan"; plan:CalendarPlanReview };
// Calendar pieces already decided remain in the month as consultation, not
// new approval tasks. Do not infer an internal decision from an old draft.
function retainedCalendarItem(item: PipelineItem, mode: ApprovalMode): boolean {
  if (item.stage === "aprovado" || item.stage === "publicado") return true;
  if (mode === "internal" && item.stage === "com_cliente") return true;
  // Retain client-returned pieces, not internal-only rejections in the final queue.
  return item.stage === "ajuste" && (item.client_feedback?.action === "ajuste_solicitado" ||
    Boolean(item.review_note?.startsWith("Cliente (")));
}

function queueStatus(entry: QueueEntry, mode: ApprovalMode): {label: string; tone: "ok" | "wait" | "bad" | "info"} {
  if (entry.kind === "calendar") {
    const item = entry.item;
    if (item.stage === "aprovado" || item.stage === "publicado") {
      const publication = publishState(item);
      if (publication) return {
        label: item.stage === "aprovado" && item.publish_status !== "publicado"
          ? `Aprovada · ${publication.label}` : publication.label,
        tone: publication.tone,
      };
      return {label: "Aprovada", tone: "ok"};
    }
    if (item.stage === "ajuste") return {label: "Ajuste solicitado", tone: "bad"};
    if (item.stage === "com_cliente") return {label: "Aguardando aprovação final", tone: "wait"};
  }
  if (entry.kind === "calendar_plan" && entry.plan.status === "internal_approved")
    return {label: "Aguardando encaminhamento", tone: "info"};
  return {label: mode === "internal" ? "Aguardando aprovação interna" : "Aguardando aprovação final", tone: "wait"};
}

type HistoryEntry = { id: string; action: string; detail: string | null; actor_name: string | null; actor_side: "mugo" | "cliente" | "sistema"; created_at: string };

const monthKey = (offset = 0) => {
  const now = new Date();
  const date = new Date(now.getFullYear(), now.getMonth() + offset, 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
};
const shiftMonth = (month: string, offset: number) => {
  const date = new Date(Number(month.slice(0, 4)), Number(month.slice(5)) - 1 + offset, 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
};
const monthLabel = (month: string) => new Date(`${month}-02T12:00:00`).toLocaleDateString("pt-BR", { month: "long", year: "numeric" });
const message = (cause: unknown, fallback: string) => cause instanceof Error && cause.message ? cause.message : fallback;

type Props = {
  mode: ApprovalMode;
  isAgency: boolean;
  canDeleteCalendarContent: boolean;
  canDeleteTaskContent: boolean;
  canReviewMatrix?: boolean;
  canDecideFinalMatrix?: boolean;
  canReviewCalendarPlan?: boolean;
  /** Sem acesso ao Calendário (perfil Cliente — Aprovação Final), o botão não aparece. */
  onOpenCalendar?: () => void;
};

export default function ApprovalWorkspace({ mode, isAgency, canDeleteCalendarContent, canDeleteTaskContent, canReviewMatrix = false, canDecideFinalMatrix = false, canReviewCalendarPlan = false, onOpenCalendar }: Props) {
  const clientId = getActiveClientId();
  const clientName = getActiveClientName() || "marca";
  const [month, setMonth] = useState(monthKey);
  const [plans,setPlans]=useState<CalendarPlanReview[]>([]);
  const [matrices,setMatrices]=useState<MatrixApprovalSummary[]>([]);
  const [matrixVersion,setMatrixVersion]=useState<{key:string; event:MatrixApprovalEvent}|null>(null);
  const [matrixError,setMatrixError]=useState<string|null>(null);
  const [items, setItems] = useState<PipelineItem[]>([]);
  const [emails, setEmails] = useState<EmailReviewEntry[]>([]);
  const [reviews, setReviews] = useState<RedacaoReview[]>([]);
  const [tasks, setTasks] = useState<CrmTask[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [preview, setPreview] = useState<PreviewMode>("desktop");
  const [note, setNote] = useState("");
  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadedScope, setLoadedScope] = useState("");
  const loadVersion = useRef(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [approvalLink, setApprovalLink] = useState<string | null>(null);

  const stage = mode === "internal" ? "revisao_interna" : "com_cliente";
  const title = mode === "internal" ? "Aprovação Interna" : "Aprovação Final";
  const pending = useMemo<QueueEntry[]>(() => [
    ...(canReviewCalendarPlan?plans.map(plan=>({key:"calendar-plan:"+plan.id+":"+plan.version,kind:"calendar_plan" as const,plan})):[]),
    ...(canReviewMatrix ? matrices.filter(m=>m.approval_status===(mode==="internal"?"em_revisao":"em_aprovacao_final")).map(m=>({key:"matrix:"+m.id+":"+m.approval_version,kind:"matrix" as const,matrix:m})) : []),
    ...items.filter((item) => item.stage === stage).map((item) => ({ key: `calendar:${item.id}`, kind: "calendar" as const, item })),
    ...tasks.filter((task) => task.status === (mode === "internal" ? "internal_review" : "client_review") && !task.calendar_item_id && !reviews.some((review) => review.task_id === task.id))
      .map((task) => ({ key: `task:${task.id}`, kind: "task" as const, task })),
    ...(mode === "internal" && isAgency ? emails.map((email) => ({ key: `email:${email.id}:${email.version}`, kind: "email" as const, email })) : []),
    ...(mode === "internal" ? reviews.map((review) => ({ key: `redacao:${review.id}`, kind: "redacao" as const, review })) : []),
  ], [emails, reviews, isAgency, items, mode, stage, tasks,matrices,canReviewMatrix,plans,canReviewCalendarPlan]);
  const retained = useMemo<QueueEntry[]>(() => items
    .filter(item => item.stage !== stage && retainedCalendarItem(item, mode))
    .sort((a,b) => a.scheduled_at.localeCompare(b.scheduled_at) || a.id.localeCompare(b.id))
    .map(item => ({key: `calendar:${item.id}`, kind:"calendar" as const, item})), [items, mode, stage]);
  const scope = `${clientId}:${month}:${mode}`;
  const queue = useMemo(() => loadedScope === scope ? [...pending, ...retained] : [], [loadedScope, scope, pending, retained]);
  const selected = queue.find(entry => entry.key === selectedId) || queue[0] || null;
  const canDecide = Boolean(!loading && selected && pending.some(entry => entry.key === selected.key));
  const selectedStatus = selected ? queueStatus(selected, mode) : null;
  const awaitingForward=mode==="internal"&&selected?.kind==="calendar_plan"&&selected.plan.status==="internal_approved";

  const load = useCallback(async () => {
    const version = ++loadVersion.current;
    setLoading(true); setError(null);
    const [calendarResult, taskResult, emailResult, reviewResult,matrixResult,planResult] = await Promise.allSettled([
      getPipeline(month),
      listCrmTasks(mode === "internal" ? "internal_review" : "client_review"),
      mode === "internal" && isAgency ? listEmailReviews() : Promise.resolve(null),
      mode === "internal" ? listRedacaoReviews() : Promise.resolve(null),
      canReviewMatrix ? (mode==="internal" ? listMatrices({month,includeArchived:false}) : listFinalMatrices(month)) : Promise.resolve(null),
      canReviewCalendarPlan?listCalendarPlans(month,mode==="final"):Promise.resolve(null),
    ]);
    if (getActiveClientId() !== clientId || version !== loadVersion.current) return;
    const errors: string[] = [];
    if (calendarResult.status === "fulfilled") setItems(calendarResult.value.items || []);
    else { setItems([]); errors.push(message(calendarResult.reason, "Não foi possível carregar as peças para aprovação.")); }
    if (taskResult.status === "fulfilled" && taskResult.value) {
      if (taskResult.value.available) setTasks(taskResult.value.tasks || []);
      else { setTasks([]); errors.push(CRM_UNAVAILABLE_TEXT[taskResult.value.reason]); }
    } else if (taskResult.status === "rejected") {
      setTasks([]); errors.push(message(taskResult.reason, "Não foi possível carregar os jobs para aprovação."));
    } else setTasks([]);
    if (emailResult.status === "fulfilled") setEmails(emailResult.value?.campaigns || []);
    else { setEmails([]); errors.push(message(emailResult.reason, "Não foi possível carregar os e-mails para aprovação.")); }
    if (reviewResult.status === "fulfilled") setReviews(reviewResult.value?.reviews || []);
    else { setReviews([]); errors.push(message(reviewResult.reason, "Não foi possível carregar os textos para aprovação.")); }
    if(matrixResult.status==="fulfilled")setMatrices(matrixResult.value?.matrices||[]);
    else{setMatrices([]);errors.push(message(matrixResult.reason,"Não foi possível carregar as matrizes em revisão."));}
    if(planResult.status==="fulfilled")setPlans(planResult.value?.reviews||[]);
    else{setPlans([]);errors.push(message(planResult.reason,"Não foi possível carregar os calendários em revisão."));}
    setError(errors.length ? errors.join(" ") : null);
    setLoadedScope(scope);
    setLoading(false);
  }, [clientId, isAgency, mode, month, scope,canReviewMatrix,canReviewCalendarPlan]);

  useEffect(() => { void load(); return () => { loadVersion.current++; }; }, [load]);
  useEffect(() => {
    if (!queue.some(entry => entry.key === selectedId)) setSelectedId(queue[0]?.key || null);
  }, [queue, selectedId]);
  useEffect(() => {
    setNote(""); setHistory([]);
    setMatrixVersion(null);setMatrixError(null);
    if (!selected || (selected.kind === "calendar" && !isAgency)) return;
    if(selected.kind==="calendar_plan"){
      setHistory(selected.plan.history.map(e=>({id:e.id,action:"v"+e.version+" "+(PLAN_ACTION[e.action]||e.action),detail:e.comment||null,actor_name:e.actor_name||null,actor_side:e.action.startsWith("final_")?"cliente":"mugo",created_at:e.created_at})));
      return;
    }
    if(selected.kind==="matrix"){
      let alive=true;
      const entry=selected;
      void (mode==="internal"?getMatrix(entry.matrix.id):getFinalMatrix(entry.matrix.id)).then(({matrix})=>{
        if(!alive||getActiveClientId()!==clientId)return;
        const submitted=[...(matrix.approval_events||[])].reverse().find(e=>e.action==="enviada"&&e.version===entry.matrix.approval_version);
        if(matrix.approval_status!==(mode==="internal"?"em_revisao":"em_aprovacao_final")||matrix.approval_version!==entry.matrix.approval_version||!submitted?.snapshot){setMatrixError("Versão indisponível ou alterada. Atualize a fila.");return;}
        setMatrixVersion({key:entry.key,event:submitted});
        setHistory((matrix.approval_events||[]).map(e=>({id:e.id,action:"v"+e.version+" "+e.action.replace("_"," "),detail:e.comment||null,actor_name:e.actor_name||null,actor_side:"mugo",created_at:e.created_at})));
      }).catch(()=>{if(alive)setMatrixError("Não foi possível carregar a versão submetida.");});
      return ()=>{alive=false;};
    }
    if (selected.kind === "redacao") {
      setHistory(selected.review.history.flatMap((entry): HistoryEntry[] => [
        { id: `${entry.id}:submit`, action: `versão ${entry.version} enviada`, detail: null, actor_name: entry.submitted_by, actor_side: "mugo", created_at: entry.submitted_at },
        ...(entry.decided_at ? [{ id: `${entry.id}:decision`, action: entry.status === "approved" ? "aprovada" : "ajuste solicitado", detail: entry.decision_comment, actor_name: entry.decided_by, actor_side: "mugo" as const, created_at: entry.decided_at }] : []),
      ]));
      return;
    }
    if (selected.kind === "email") {
      setHistory(selected.email.versions.flatMap((entry): HistoryEntry[] => {
        const version = `Versão ${entry.version}`;
        const events: HistoryEntry[] = [{ id: `${entry.version}-request`, action: `${version} solicitada`, detail: null,
          actor_name: entry.requested_by_name || entry.requested_by, actor_side: "mugo", created_at: entry.requested_at }];
        if (entry.decided_at) events.push({ id: `${entry.version}-decision`,
          action: `${version} ${entry.decision === "approved" ? "aprovada" : "devolvida para ajustes"}`, detail: entry.comment || null,
          actor_name: entry.decided_by_name || entry.decided_by || null, actor_side: "mugo", created_at: entry.decided_at });
        return events;
      }));
      return;
    }
    let alive = true;
    const request = selected.kind === "calendar"
      ? getItemHistory(selected.item.id).then((response) => (response.events || []).map((event: ItemEvent) => ({
        id: event.id, action: event.action, detail: event.detail, actor_name: event.actor_name,
        actor_side: event.actor_side, created_at: event.created_at,
      })))
      : taskHistory(selected.task.id).then((response) => (response.events || []).map((event) => ({
        id: event.id, action: TASK_EVENT[event.kind].toLowerCase(), detail: event.comment,
        actor_name: event.actor_name, actor_side: event.actor_side, created_at: event.created_at,
      })));
    request.then((events) => { if (alive) setHistory(events); }).catch(() => { if (alive) setHistory([]); });
    return () => { alive = false; };
  }, [isAgency, selected?.key, selected?.kind === "calendar" ? selected.item.stage : null,clientId,mode]);

  async function requestChanges() {
    if (!selected || !canDecide || busy || (selected.kind==="calendar_plan"&&mode==="final"&&!canDecideFinalMatrix) || (selected.kind==="matrix" && (matrixVersion?.key!==selected.key||(mode==="final"&&!canDecideFinalMatrix)))) return;
    if(awaitingForward)return;
    const text = note.trim();
    if (!text) { setError("Descreva o ajuste necessário antes de enviar."); return; }
    setBusy(true); setError(null); setNotice(null);
    try {
      if(selected.kind==="calendar_plan"){
        const p=selected.plan;await actCalendarPlan(p.period_start,p.period_end,p.version,mode==="internal"?"internal_changes":"final_changes",text);
      }else if (selected.kind === "matrix") {
        if(mode==="internal")await decideMatrixApproval(selected.matrix.id,"solicitar_ajuste",text,matrixVersion!.event.version);
        else await decideFinalMatrix(selected.matrix.id,"solicitar_ajuste",text,matrixVersion!.event.version);
      }
      else if (selected.kind === "redacao") await decideRedacaoReview(selected.review.task_id, selected.review.id, "changes_requested", text);
      else if (selected.kind === "email") await decideEmailReview(selected.email.id, selected.email.version, "changes_requested", text);
      else if (selected.kind === "task") await taskApproval(selected.task.id, mode === "internal" ? "internal_changes" : "client_changes", text);
      else if (mode === "internal") await updateCalendarItem(selected.item.id, { status: "rejeitado", review_note: text });
      else await decideCalendarItem(selected.item.id, "rejeitado", text, ...(selected.item.review_revision ? [selected.item.review_revision] as const : []));
      setNotice(selected.kind === "calendar" ? "Ajuste solicitado. A peça aguarda correção." : `Ajuste solicitado. ${selected.kind === "email" ? "A campanha" : selected.kind === "task" ? "O job" : selected.kind==="calendar_plan"?"O calendário":"A peça"} saiu desta fila.`); setNote("");
      await load();
    } catch (cause) { setError(message(cause, "Não foi possível solicitar o ajuste.")); }
    finally { setBusy(false); }
  }

  async function approve() {
    if (!selected || !canDecide || busy || (selected.kind==="calendar_plan"&&mode==="final"&&!canDecideFinalMatrix) || (selected.kind==="matrix" && (matrixVersion?.key!==selected.key||(mode==="final"&&!canDecideFinalMatrix)))) return;
    setBusy(true); setError(null); setNotice(null); setApprovalLink(null);
    try {
      if(selected.kind==="calendar_plan"){
        const p=selected.plan;
        if(mode==="final"){
          await actCalendarPlan(p.period_start,p.period_end,p.version,"final_approve",note.trim());
          setNotice("Calendário aprovado na etapa final. As peças mantêm seus próprios estados.");
        }else if(awaitingForward){
          if(!isAgency)return;
          await actCalendarPlan(p.period_start,p.period_end,p.version,"forward");
          setNotice("Calendário encaminhado à Aprovação Final. O cliente poderá decidir naquela área.");
        }else{
          await actCalendarPlan(p.period_start,p.period_end,p.version,"internal_approve",note.trim());
          if(isAgency){
            try{
              await actCalendarPlan(p.period_start,p.period_end,p.version,"forward");
              setNotice("Calendário aprovado internamente e encaminhado à Aprovação Final. As peças não foram alteradas.");
            }catch(cause){
              await load();
              setError(message(cause,"A aprovação interna foi salva, mas o encaminhamento falhou. Tente novamente nesta fila."));
              return;
            }
          }else setNotice("Calendário aprovado internamente. A equipe Mugô pode encaminhar a versão nesta fila.");
        }
      }else if(selected.kind==="matrix"){
        if(mode==="internal"){
          await decideMatrixApproval(selected.matrix.id,"aprovar",note.trim(),matrixVersion!.event.version);
          setNotice("Matriz aprovada internamente e encaminhada para Aprovação Final. As peças continuam no fluxo do Calendário.");
        }else{
          await decideFinalMatrix(selected.matrix.id,"aprovar",note.trim(),matrixVersion!.event.version);
          setNotice("Matriz aprovada na etapa final. As peças continuam no fluxo do Calendário.");
        }
      } else if (selected.kind === "redacao") {
        await decideRedacaoReview(selected.review.task_id, selected.review.id, "approved", note.trim());
        setNotice("Versão aprovada. O andamento da tarefa foi atualizado.");
      } else if (selected.kind === "email") {
        await decideEmailReview(selected.email.id, selected.email.version, "approved", note.trim());
        setNotice("Versão aprovada. A campanha está disponível para agendamento ou envio.");
      } else if (selected.kind === "task") {
        await taskApproval(selected.task.id, mode === "internal" ? "internal_approve" : "client_approve");
        setNotice(mode === "final" ? "Job aprovado. A decisão foi registrada no Kanban."
          : selected.task.visible_to_client && selected.task.needs_client_approval !== false
            ? "Job aprovado internamente e enviado para a aprovação do cliente."
            : "Job aprovado internamente e concluído.");
      } else if (mode === "internal") {
        const response = await sendForApproval({ month: (selected.item.month || month).slice(0, 7), item_ids: [selected.item.id] });
        setApprovalLink(response.link || null);
        setNotice("Peça aprovada internamente e enviada para a aprovação final.");
      } else {
        await decideCalendarItem(selected.item.id, "aprovado", note.trim() || undefined, ...(selected.item.review_revision ? [selected.item.review_revision] as const : []));
        setNotice("Peça aprovada. A decisão foi registrada no Calendário.");
      }
      setNote(""); await load();
    } catch (cause) { setError(message(cause, "Não foi possível registrar a aprovação.")); }
    finally { setBusy(false); }
  }

  async function remove() {
    if (!selected || !canDecide || selected.kind === "email" || selected.kind === "redacao" || selected.kind==="matrix" || selected.kind==="calendar_plan" || busy) return;
    const allowed = selected.kind === "calendar" ? canDeleteCalendarContent : canDeleteTaskContent;
    if (!allowed) return;
    const title = selected.kind === "calendar" ? selected.item.title : selected.task.title;
    if (!window.confirm(`Excluir o conteúdo “${title}” da fila de aprovação? O histórico será preservado.`)) return;
    setBusy(true); setError(null); setNotice(null); setApprovalLink(null);
    try {
      if (selected.kind === "calendar") {
        await deleteApprovalContent(selected.item.id);
        setItems((current) => current.filter((item) => item.id !== selected.item.id));
        setNotice("Conteúdo excluído. O histórico da peça foi preservado.");
      } else {
        await cancelTask(selected.task.id);
        setTasks((current) => current.filter((task) => task.id !== selected.task.id));
        setNotice("Conteúdo excluído da fila. O job foi cancelado e seu histórico foi preservado.");
      }
      setSelectedId(null); setNote(""); setHistory([]);
    } catch (cause) { setError(message(cause, "Não foi possível excluir o conteúdo.")); }
    finally { setBusy(false); }
  }

  const controls = <div className="approvalWorkspaceTopActions">
    {onOpenCalendar ? <button type="button" className="ds-button" onClick={onOpenCalendar}><CalendarDays size={16} aria-hidden="true" /> Calendário</button> : null}
  </div>;

  return <Shell title={title} variant="editorial"><div className="ds-page approvalWorkspacePage">
    <PageHeader company={clientName} title={title} controls={controls} />
    <div className="approvalWorkspaceMonth" aria-label="Período da fila">
      <button type="button" className="ds-button" aria-label="Mês anterior" disabled={busy} onClick={() => setMonth((value) => shiftMonth(value, -1))}>‹</button>
      <strong>{monthLabel(month)}</strong>
      <button type="button" className="ds-button" aria-label="Próximo mês" disabled={busy} onClick={() => setMonth((value) => shiftMonth(value, 1))}>›</button>
    </div>
    {error ? <p role="alert" className="studioError">{error}</p> : null}
    {notice ? <p role="status" className="studioOk">{notice}{approvalLink ? <> <a href={approvalLink} target="_blank" rel="noreferrer noopener">Abrir link da aprovação final ↗</a></> : null}</p> : null}
    <div className={"approvalWorkspace"+(selected?.kind==="calendar_plan"?" is-calendar-plan":"")}>
      <aside className="approvalQueue" aria-label="Peças na fila">
        <header><span>Peças na Fila</span><b aria-label={`${queue.length} conteúdos`}>{queue.length}</b></header>
        {queue.length ? <p className="approvalQueueSummary">{pending.length} aguardando ação · {retained.length} para acompanhamento</p> : null}
        {loading ? <p className="approvalQueueEmpty">Carregando…</p> : null}
        {!loading && !queue.length ? <p className="approvalQueueEmpty">Nenhum conteúdo nesta etapa no período.</p> : null}
        {!loading && queue.length > 0 && pending.length === 0 ? <p className="approvalQueueSummary">Nenhuma decisão pendente.</p> : null}
        <ol>{queue.map((entry) => {
          const status = queueStatus(entry, mode);
          const calendarWhen = entry.kind === "calendar" ? localParts(entry.item.scheduled_at) : null;
          const taskDue = entry.kind === "task" ? dueInfo(entry.task.due_date) : null;
          return <li key={entry.key}><button type="button" className={selected?.key === entry.key ? "is-active" : ""} onClick={() => { setSelectedId(entry.key); setNotice(null); setApprovalLink(null); }}>
            <small>{entry.kind === "calendar" ? `${entry.item.channel || "social"} · ${STUDIO_FORMATS[entry.item.format]}` : entry.kind === "email" ? `E-mail Marketing · Versão ${entry.email.version}` : entry.kind === "redacao" ? `Redação · Versão ${entry.review.version}` : entry.kind==="calendar_plan"?`Calendário · Versão ${entry.plan.version}`:entry.kind==="matrix"?`Matriz Tática · Versão ${entry.matrix.approval_version}` : `Job · ${entry.task.category || "Tarefa"}`}</small>
            <strong>{entry.kind === "calendar" ? entry.item.title : entry.kind === "email" ? entry.email.name : entry.kind === "redacao" ? entry.review.snapshot.title : entry.kind==="calendar_plan"?"Calendário de Postagens":entry.kind==="matrix"? "Matriz Tática de Conteúdo":entry.task.title}</strong>
            <span className={`approvalQueueStatus is-${status.tone}`}>{status.label}</span>
            <span>{calendarWhen ? `${calendarWhen.label} · ${calendarWhen.time}` : entry.kind==="calendar_plan"?(entry.plan.period_start+(entry.plan.status==="internal_approved"?" · Aguardando encaminhamento":"")):entry.kind==="matrix"?entry.matrix.week_start:taskDue?.label}</span>
          </button></li>;
        })}</ol>
      </aside>

      <main className="approvalPreview" aria-label="Visualização da peça">
        {selected?.kind!=="calendar_plan"?<div className="approvalPreviewToolbar" role="group" aria-label="Modo de visualização">
          <button type="button" className={preview === "desktop" ? "is-active" : ""} aria-pressed={preview === "desktop"} onClick={() => setPreview("desktop")}><Monitor size={15} aria-hidden="true" /> Desktop</button>
          <button type="button" className={preview === "mobile" ? "is-active" : ""} aria-pressed={preview === "mobile"} onClick={() => setPreview("mobile")}><Smartphone size={15} aria-hidden="true" /> Mobile</button>
        </div>:null}
        {selected ? (selected.kind === "calendar" ? <ContentPreview item={selected.item} mode={preview} /> : selected.kind === "email" ? (
          <section className="emCard" key={selected.key}>
            <h3>{selected.email.name}</h3>
            <p>{clientName} · Versão {selected.email.version}</p>
            <p>Pré-cabeçalho · {selected.email.preheader || "Sem pré-cabeçalho"}</p>
            <p>Remetente · {selected.email.sender || "Sem remetente configurado"}</p>
            <p>Segmentação · {SEGMENT_LABEL[selected.email.audience.segment]}</p>
            <EmailPreview load={async () => selected.email.preview} deps={[selected.key]} deviceMode={preview} />
          </section>
        ) : selected.kind === "redacao" ? <article className={`approvalDevice is-${preview}`}><header><small>Redação · Versão {selected.review.version}</small><strong>{selected.review.snapshot.title}</strong></header>
          <iframe title="Versão submetida da Redação" sandbox="" srcDoc={selected.review.snapshot.content_html} style={{ width: "100%", minHeight: 400, border: 0 }} /></article>
          : selected.kind==="matrix" ? <section className="matrixReviewPreview"><h3>Matriz Tática de Conteúdo · v{selected.matrix.approval_version}</h3>{mode==="final"?<p>Aprovação do planejamento editorial, não das peças finais.</p>:null}{matrixError?<p role="alert">{matrixError}</p>:matrixVersion?.key!==selected.key?<p>Carregando versão enviada…</p>:<><p>{matrixVersion.event.snapshot?.matrix.summary}</p><table><thead><tr><th>Canal</th><th>Pilar</th><th>Formato</th><th>Pauta</th></tr></thead><tbody>{matrixVersion.event.snapshot?.opportunities.filter(o=>o.status!=="descartada").map(o=><tr key={o.id}><td>{o.platform?PLATFORM_LABEL[o.platform]:"—"}</td><td>{o.pillar}</td><td>{o.format?STUDIO_FORMATS[o.format]:"—"}</td><td><strong>{o.title}</strong>{o.hook?<p>{o.hook}</p>:null}{o.caption_draft?<p>{o.caption_draft}</p>:null}{o.script?<p>{o.script}</p>:null}{o.visual_idea?<p>{o.visual_idea}</p>:null}</td></tr>)}</tbody></table></>}</section> : selected.kind==="calendar_plan"?<CalendarPlanPreview key={selected.key} review={selected.plan}/>:<TaskPreview task={selected.task} mode={preview} />)
          : <div className="approvalPreviewEmpty"><p>Selecione um conteúdo da fila para consultar ou revisar.</p></div>}
      </main>

      <aside className="approvalNotes" aria-label="Notas e comentários">
        <header><span>Notas e comentários</span></header>
        {selected ? <>
          {selected.kind === "calendar" && selected.item.review_note ? <div className="approvalLastNote"><small>Último pedido de ajuste</small><p>{selected.item.review_note}</p></div> : null}
          {!canDecide && selectedStatus ? <p className="approvalReadOnly"><span className={`approvalQueueStatus is-${selectedStatus.tone}`}>{selectedStatus.label}</span><span>Peça disponível para acompanhamento. Não há decisão pendente nesta etapa.</span></p> : awaitingForward?<p>Versão aprovada internamente, aguardando encaminhamento à Aprovação Final.</p>:<label><span>Observação da decisão</span><textarea rows={5} maxLength={1000} value={note} onChange={(event) => { setNote(event.target.value); setError(null); }} placeholder="Registre sua orientação para este conteúdo" /></label>}
          {selected.kind === "calendar" ? <PostComments key={selected.item.id} itemId={selected.item.id} clientMode={!isAgency} /> : null}
          {(isAgency || selected.kind === "task" || selected.kind === "redacao" || selected.kind==="matrix" || selected.kind==="calendar_plan") && history.length ? <details className="approvalHistory"><summary>Histórico ({history.length})</summary><ol>{[...history].reverse().map((event) => <li key={event.id}><b>{event.actor_name || (event.actor_side === "cliente" ? "Cliente" : "Equipe Mugô")}</b> {event.action}<small>{new Date(event.created_at).toLocaleString("pt-BR")}</small>{event.detail ? <p>{event.detail}</p> : null}</li>)}</ol></details> : null}
        </> : <p className="approvalQueueEmpty">As notas da peça selecionada aparecem aqui.</p>}
      </aside>
    </div>
    {selected && canDecide ? <footer className="approvalDecisionBar">
      {(selected.kind === "calendar" ? canDeleteCalendarContent : selected.kind === "task" && canDeleteTaskContent)
        ? <button type="button" className="ds-button" disabled={busy} onClick={() => void remove()}>Excluir conteúdo</button> : null}
      {!awaitingForward?<button type="button" className="ds-button" disabled={busy||(selected.kind==="calendar_plan"&&mode==="final"&&!canDecideFinalMatrix)||(selected.kind==="matrix"&&(matrixVersion?.key!==selected.key||(mode==="final"&&!canDecideFinalMatrix)))} onClick={() => void requestChanges()}>{selected.kind === "email" ? "Solicitar ajustes" : "Solicitar ajuste"}</button>:null}
      <button type="button" className="ds-button is-primary" disabled={busy||(awaitingForward&&!isAgency)||(selected.kind==="calendar_plan"&&mode==="final"&&!canDecideFinalMatrix)||(selected.kind==="matrix"&&(matrixVersion?.key!==selected.key||(mode==="final"&&!canDecideFinalMatrix)))} onClick={() => void approve()}>{busy ? "Salvando…" : selected.kind==="calendar_plan"?(awaitingForward?"Enviar para Aprovação Final":mode==="internal"&&isAgency?"Aprovar e encaminhar":"Aprovar Calendário"):"Aprovar agora"}</button>
    </footer> : null}
  </div></Shell>;
}

function ContentPreview({ item, mode }: { item: PipelineItem; mode: PreviewMode }) {
  const slides = approvalArtSlides(item.art_url, item.format);
  const when = localParts(item.scheduled_at);
  const account = getActiveClientName() || "marca";
  return <article className={`approvalDevice is-${mode}`}>
    <header><small>{item.channel || "Social Media"} · {STUDIO_FORMATS[item.format]}</small><strong>{item.title}</strong></header>
    <ApprovalArtPreview key={`${item.id}:${slides.join("|")}`} slides={slides} format={item.format} mode={mode} account={account} fallback={item.hook || item.title}
      caption={<>{item.hook ? <b>{item.hook}</b> : null}<p>{item.caption_draft || "Sem legenda cadastrada."}</p></>}
      meta={<>{when.weekday}, {when.label} · {when.time}</>} />
  </article>;
}

function TaskPreview({ task, mode }: { task: CrmTask; mode: PreviewMode }) {
  const due = dueInfo(task.due_date);
  return <article className={`approvalDevice is-task is-${mode}`}>
    <header><small>Job · {task.category || "Tarefa"}</small><strong>{task.title}</strong></header>
    <div className="approvalDeviceMedia"><div className="approvalMediaFallback">{task.deliverable_url
      ? <a href={task.deliverable_url} target="_blank" rel="noreferrer noopener">Abrir material para revisão ↗</a>
      : "Nenhum material foi anexado ao job."}</div></div>
    <div className="approvalDeviceCopy">
      <b>{task.assignee?.name || "Sem responsável definido"}</b>
      <p>{task.notes || "Sem orientações adicionais."}</p>
      <small>{due.label}</small>
    </div>
  </article>;
}
