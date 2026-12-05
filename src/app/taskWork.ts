import { http, clientClientPath } from "./api";
import { taskChanged, type TaskStatus } from "./crm";

/** Kanban → produção: seletor de tarefas e leitor do briefing, compartilhados pelos módulos de criação. */
export type WorkModule = "email_marketing" | "social_media" | "midia_on" | "redacao" | "calendar" | "whatsapp";
export type PickableTask = { id: string; title: string; status: TaskStatus; due_date: string | null; category: string | null; assignees: string[] };
export type TaskWorkLink = { id: string; module: WorkModule; deliverable: string; record_id: string; created_at: string };
export type TaskBriefContext = {
  title?: string; summary?: string; objective?: string; key_message?: string; offer?: string; audience?: string;
  deadline?: string; goal?: string; deliverables: string[]; avoid: string[]; your_part: string | null; notes: string;
};
export type TaskContext = {
  client_id: string; client_name: string;
  task: { id: string; title: string; status: TaskStatus; due_date: string | null; category: string | null; deliverable_url: string | null };
  brief_id: string | null; source: "briefing" | "notas"; context: TaskBriefContext;
  module: WorkModule | null; deliverables_for_module: string[]; suggested_deliverable: string | null; links: TaskWorkLink[];
  existing?: LinkedCampaign[];
};
export type LinkedCampaign = { id: string; name: string; subject: string; status: string; deliverable: string };

const base = (path: string) => clientClientPath(`/crm/work${path}`);
const json = (method: string, body: unknown) => ({ method, body: JSON.stringify(body) });

export type SocialTaskAction = "new_matrix" | "existing_matrix" | "calendar";
export const routeSocialTask = (taskId: string, input: { action: SocialTaskAction; operation_id: string; matrix_id?: string; scheduled_date?: string; new_content?: boolean }) =>
  http<{ id: string; action: SocialTaskAction; existing: boolean; opportunity_id?: string }>(base(`/tasks/${encodeURIComponent(taskId)}/social-route`), json("POST", input)).then(taskChanged);

export const listWorkTasks = (q = "") =>
  http<{ available: boolean; client_name: string; tasks: PickableTask[] }>(base(`/tasks${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ""}`));
export const getTaskContext = (taskId: string, module: WorkModule) =>
  http<TaskContext>(base(`/tasks/${encodeURIComponent(taskId)}?module=${module}`));
export const createEmailFromTask = (taskId: string, input: { deliverable: string; mode: "ia" | "branco"; new_version?: boolean; instruction?: string }) =>
  http<{ created: { id: string; name: string; status: string } | null; existing: LinkedCampaign[] }>(
    base(`/tasks/${encodeURIComponent(taskId)}/email`), { ...json("POST", input), timeoutMs: 120_000 });

/** "Ir para o job": o que foi produzido a partir da tarefa (e-mail, texto, matriz, post, anúncio) e onde abrir. */
export type ProducedItem = {
  link_id: string; module: WorkModule; module_label: string; record_id: string; deliverable: string; created_at: string | null;
  name: string; removed: boolean; status: string; route: string | null; query: string | null;
  completed_at: string | null; completion_note: string | null;
};
export const listProduced = (taskId: string) =>
  http<{ task_id: string; items: ProducedItem[]; completion: { total: number; completed: number } }>(base(`/tasks/${encodeURIComponent(taskId)}/produced`));
export const setProducedCompletion = (taskId: string, linkId: string, completed: boolean) =>
  http<{ link: TaskWorkLink }>(base(`/tasks/${encodeURIComponent(taskId)}/links/${encodeURIComponent(linkId)}/completion`),
    json("POST", { completed }));

/** Kanban → Redação: documento a partir do briefing (IA da marca) ou em branco, ligado à tarefa. */
export const createDocumentFromTask = (taskId: string, input: { mode: "ia" | "branco"; deliverable: string; new_version?: boolean }) =>
  http<{ created: { id: string; title: string; kind: string } | null; existing: { id: string; title: string; deliverable?: string }[] }>(
    clientClientPath(`/studio/documents/from-task/${encodeURIComponent(taskId)}`), { ...json("POST", input), timeoutMs: 150_000 });
/** Grava na tarefa o que foi criado a partir dela em outro módulo (matriz do Social Media, post…). */
export const linkTaskWork = (taskId: string, input: { module: WorkModule; record_id: string; deliverable?: string }) =>
  http<{ ok: true }>(base(`/tasks/${encodeURIComponent(taskId)}/links`), json("POST", input)).then(taskChanged);

export type TaskRequirement = { id: string; title: string; approval_required: boolean; completed_at: string | null };
export const listTaskRequirements = (taskId: string) =>
  http<{ requirements: TaskRequirement[] }>(base(`/tasks/${encodeURIComponent(taskId)}/deliverables`));
export const assignTaskDeliverable = (taskId: string, input: { requirement_id: string; link_id: string; title: string; approval_required: boolean; content_role: "final" | "intermediate" }) =>
  http<{ requirement: TaskRequirement }>(base(`/tasks/${encodeURIComponent(taskId)}/deliverables`), json("POST", input));
export const setTaskRequirementCompletion = (taskId: string, requirementId: string, completed: boolean) =>
  http<{ requirement: TaskRequirement }>(base(`/tasks/${encodeURIComponent(taskId)}/deliverables/${encodeURIComponent(requirementId)}/completion`), json("POST", { completed })).then(taskChanged);
export type RedacaoReviewTarget = { task_id: string; task_title: string; link_id: string; requirement_id: string; requirement_title: string; content_role: "final" | "intermediate" };
export const listRedacaoReviewTargets = (documentId: string) =>
  http<{ targets: RedacaoReviewTarget[] }>(base(`/redacao/${encodeURIComponent(documentId)}/review-targets`));
export const submitRedacaoReview = (taskId: string, input: { requirement_id: string; link_id: string; document_id: string; version_id: string; document_updated_at: string }) =>
  http<{ version: { id: string; version: number } }>(base(`/tasks/${encodeURIComponent(taskId)}/redacao-review`), json("POST", input)).then(taskChanged);
export type RedacaoReview = { id: string; task_id: string; task_title: string; version: number;
  snapshot: { title: string; content_html: string; content_text: string; document_id: string };
  history: Array<{ id: string; version: number; status: string; submitted_by: string; submitted_at: string; decided_by: string | null; decided_at: string | null; decision_comment: string | null }> };
export const listRedacaoReviews = () => http<{ reviews: RedacaoReview[] }>(base("/redacao/reviews"));
export const decideRedacaoReview = (taskId: string, versionId: string, decision: "approved" | "changes_requested", comment: string) =>
  http<{ version: RedacaoReview }>(base(`/tasks/${encodeURIComponent(taskId)}/redacao-review/${encodeURIComponent(versionId)}/decision`), json("POST", { decision, comment })).then(taskChanged);

/** Texto da tarefa para orientar a IA (quando a tarefa não veio de um briefing cadastrado). */
export function taskDirection(ctx: TaskContext, deliverable: string): string {
  const c = ctx.context;
  return [ctx.task.title, deliverable && `Entregável: ${deliverable}`, c.summary, c.objective && `Objetivo: ${c.objective}`,
    c.key_message && `Mensagem: ${c.key_message}`, c.offer && `Oferta: ${c.offer}`, c.audience && `Público: ${c.audience}`,
    c.deadline && `Prazo: ${c.deadline}`, c.avoid.length ? `Evitar: ${c.avoid.join("; ")}` : ""]
    .filter(Boolean).join(". ").slice(0, 1000);
}
