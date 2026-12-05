import { http, clientClientPath } from "./api";

/** Leitura do CRM Mugô (fonte da verdade) — só agência. Nada é copiado para o Dados. */
export type CrmUnavailable = { available: false; reason: "not_configured" | "not_linked" | "auth_failed" | "function_missing" | "migration_pending" };

export const CRM_UNAVAILABLE_TEXT: Record<CrmUnavailable["reason"], string> = {
  not_configured: "A ligação com o CRM ainda não foi configurada no servidor do Dados.",
  not_linked: "Esta empresa ainda não está ligada a um cliente do CRM.",
  auth_failed: "O CRM recusou a chave de acesso. Confira a chave nos dois lados.",
  function_missing: "A ponte do CRM ainda não foi publicada (ou está desatualizada). Rode o deploy da dados-ops-api no CRM.",
  migration_pending: "As tarefas ainda não foram ativadas no banco (falta a migração 000089).",
};

export const TASK_STATUS = {
  pending: "Pendente", in_progress: "Em produção", internal_review: "Aprovação interna", client_review: "Aprovação do cliente",
  changes: "Ajustes", completed: "Aprovada / concluída", cancelled: "Cancelada",
} as const;
export type TaskStatus = keyof typeof TASK_STATUS;
export const TASK_PRIORITY: Record<string, string> = { low: "Baixa", medium: "Média", high: "Alta", urgent: "Urgente" };

export type CrmTask = {
  id: string; title: string; status: TaskStatus; priority: string | null; due_date: string | null; due_time: string | null;
  starts_at: string | null; category: string | null; task_type: string | null; tags: string[]; notes: string | null;
  updated_at: string | null; assignee: { name: string; color: string | null; user_id?: string | null } | null;
  assignees?: Array<{ name: string; color: string | null; user_id?: string | null }>;
  /** Tarefas do Mugoverso: aparece também para o cliente. */
  visible_to_client?: boolean;
  /** Último pedido de ajuste (só nas tarefas em Ajustes): o card mostra o que mudar sem abrir. */
  change_note?: string;
  /** Link da entrega (Drive, Canva, Figma…) que vai para aprovação. */
  deliverable_url?: string | null;
  needs_client_approval?: boolean;
  approval_round?: number;
  approved_at?: string | null;
  archived?: boolean;
  completed_at?: string | null;
  /** Tarefa criada por ajuste num post do Calendário: acompanha o post e é aprovada por lá. */
  calendar_item_id?: string | null;
  deliverable_progress?: { total: number; completed: number };
  /** Operational stage of linked social work, not approval of the entire task. */
  social_work_stage?: {status: "in_progress" | "internal_review" | "client_review" | "changes"; source: "matrix" | "calendar" | "calendar_plan" | "social_media"};
};
export type CrmConversation = {
  id: string; status: string | null; attendance_mode: string | null; unread_count: number | null; last_message_at: string | null;
  service_window_expires_at: string | null; contact: { name: string | null; phone_masked: string; matched_phone: string | null };
  last_message: { direction: "inbound" | "outbound"; at: string; text: string } | null;
};
export type CrmMessage = {
  id: string; direction: "inbound" | "outbound"; type: string; status: string | null; text: string | null;
  template_name: string | null; at: string; read_at: string | null; failed: boolean; error_code: string | null;
};

type Result<T> = ({ available: true } & T) | CrmUnavailable;
const base = (path: string) => clientClientPath(`/crm${path}`);

export const TASKS_CHANGED_EVENT = "mugo:tasks-changed";
export function taskChanged<T>(result: T): T {
  window.dispatchEvent(new CustomEvent(TASKS_CHANGED_EVENT));
  return result;
}

/** mine_only: a pessoa vê só as tarefas dela; can_approve: faz a aprovação interna. */
export type TaskScope = { mine_only: boolean; can_approve: boolean };
export const workStage = (task: Pick<CrmTask, "status" | "social_work_stage">): TaskStatus => task.social_work_stage?.status || task.status;
export function listCrmTasks(status?: TaskStatus) {
  return http<Result<{ tasks: CrmTask[]; scope?: TaskScope }>>(base(`/tasks${status ? `?status=${status}` : ""}`));
}
/** Integrantes ativos da empresa (responsável da tarefa e para quem mandar o briefing). */
export type Person = { user_id: string; name: string; departments?: string[] };
export function listAssignees() { return http<{ available: boolean; people: Person[] }>(base("/assignees")); }
/** Tarefas guardadas no Mugoverso (criar, editar, mover de etapa, excluir). */
export type TaskInput = Partial<{ title: string; notes: string | null; status: TaskStatus; priority: string | null; due_date: string | null;
  due_time: string | null; category: string | null; assignee_name: string | null; assignee_user_id: string | null;
  assignee_user_ids: string[]; visible_to_client: boolean ; needs_client_approval: boolean; send_whatsapp: boolean; deliverable_url: string | null}>;
export function createTask(input: TaskInput) {
  return http<{ task: CrmTask }>(base("/tasks"), { method: "POST", body: JSON.stringify(input) }).then(taskChanged);
}
export function updateTask(id: string, input: TaskInput) {
  return http<{ task: CrmTask }>(base(`/tasks/${encodeURIComponent(id)}`), { method: "PATCH", body: JSON.stringify(input) }).then(taskChanged);
}
export function transitionTask(id: string, status: Extract<TaskStatus, "pending" | "in_progress" | "completed" | "cancelled">) {
  return http<{ task: CrmTask }>(base(`/tasks/${encodeURIComponent(id)}/transition`), {
    method: "POST", body: JSON.stringify({ status }),
  }).then(taskChanged);
}
export function cancelTask(id: string) {
  return http<{ ok: true; task: CrmTask }>(base(`/tasks/${encodeURIComponent(id)}`), { method: "DELETE" }).then(taskChanged);
}
export type TaskAssignmentMessage = {
  id: string; task_id: string; title: string; body: string; task_url: string;
  read_at: string | null; whatsapp_status: "not_configured" | "not_opted_in" | "pending" | "sent" | "failed" | "skipped_demo";
  created_at: string;
};
export function listTaskNotifications() {
  return http<{ messages: TaskAssignmentMessage[]; unread: number }>(base("/task-notifications"));
}
export function markTaskNotificationRead(id: string) {
  return http<{ ok: boolean }>(base(`/task-notifications/${encodeURIComponent(id)}/read`), { method: "POST" });
}
export function getTaskWhatsAppPreference() {
  return http<{ whatsapp_opt_in: boolean; provider_configured: boolean }>(base("/task-notifications/preferences"));
}
export function setTaskWhatsAppPreference(whatsapp_opt_in: boolean) {
  return http<{ whatsapp_opt_in: boolean; provider_configured: boolean }>(base("/task-notifications/preferences"), {
    method: "PUT", body: JSON.stringify({ whatsapp_opt_in }),
  });
}

/** Tarefas que a Mugô marcou com a etiqueta "cliente" no CRM — visíveis a qualquer membro da empresa. */
export type ClientTask = { id: string; title: string; status: TaskStatus; due_date: string | null; updated_at: string | null };
export function listClientTasks() {
  return http<Result<{ tasks: ClientTask[] }>>(base("/client-tasks"));
}
export function listCrmConversations() {
  return http<Result<{ conversations: CrmConversation[] }>>(base("/conversations"));
}
export function listCrmMessages(conversationId: string) {
  return http<Result<{ messages: CrmMessage[] }>>(base(`/conversations/${encodeURIComponent(conversationId)}/messages`));
}

/** Data de vencimento → rótulo e se está atrasada (comparação por dia local). */
export function dueInfo(due: string | null, today = new Date()): { label: string; late: boolean } {
  if (!due) return { label: "Sem prazo", late: false };
  const [y, m, d] = due.slice(0, 10).split("-").map(Number);
  const date = new Date(y, m - 1, d);
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const diff = Math.round((date.getTime() - start.getTime()) / 86400000);
  const label = diff === 0 ? "Hoje" : diff === 1 ? "Amanhã" : diff === -1 ? "Ontem"
    : date.toLocaleDateString("pt-BR", { day: "2-digit", month: "short" });
  return { label, late: diff < 0 };
}

/** Mesma pessoa com ou sem o 9º dígito do celular BR. */
export function samePhone(a: string | null | undefined, b: string | null | undefined) {
  const norm = (v: string | null | undefined) => {
    const d = String(v || "").replace(/\D/g, "");
    return d.startsWith("55") && d.length === 13 && d[4] === "9" ? d.slice(0, 4) + d.slice(5) : d;
  };
  return !!a && !!b && norm(a) === norm(b);
}

export function windowOpen(expiresAt: string | null, now = new Date()) {
  return !!expiresAt && new Date(expiresAt).getTime() > now.getTime();
}


/** Aprovação de tarefa (fluxo do iAgência): interna (equipe Mugô) e do cliente. */
export type TaskAction = "submit" | "internal_approve" | "internal_changes" | "client_approve" | "client_changes" | "comment";
export type TaskEvent = { id: string; kind: "enviado_interno" | "aprovado_interno" | "ajuste_interno" | "enviado_cliente" | "aprovado_cliente" | "ajuste_cliente" | "comentario" | "movido_manual" | "reaberto" | "cancelado";
  internal: boolean; comment: string | null; actor_name: string | null; actor_side: "mugo" | "cliente"; created_at: string };
export const TASK_EVENT: Record<TaskEvent["kind"], string> = {
  enviado_interno: "Enviou para aprovação interna", aprovado_interno: "Aprovou internamente", ajuste_interno: "Pediu ajuste (interno)",
  enviado_cliente: "Enviada para o cliente aprovar", aprovado_cliente: "Cliente aprovou", ajuste_cliente: "Cliente pediu ajuste", comentario: "Comentou",
  movido_manual: "Moveu a tarefa", reaberto: "Reabriu a tarefa", cancelado: "Cancelou a tarefa",
};
export function taskApproval(id: string, action: TaskAction, comment?: string, internal = false) {
  return http<{ task: CrmTask; events: TaskEvent[] }>(base(`/tasks/${encodeURIComponent(id)}/approval`), { method: "POST", body: JSON.stringify({ action, comment: comment || null, internal }) }).then(taskChanged);
}
export function taskHistory(id: string) {
  return http<{ events: TaskEvent[] }>(base(`/tasks/${encodeURIComponent(id)}/history`));
}

export type TaskBoardFilters = { archive: boolean; offset: number; query: string; department: string;
  assignee: string; status: string; start: string; end: string; content: boolean; cancelled: boolean; overdue?: boolean };
export function listTaskBoard(filters: TaskBoardFilters) {
  const params = new URLSearchParams(Object.entries(filters).map(([key, value]) => [key, String(value)]));
  return http<Result<{ tasks: CrmTask[]; scope?: TaskScope; has_more: boolean; linked_calendar_item_ids: string[] }>>(base(`/task-board?${params}`));
}
export function getTaskArchiveSettings() { return http<{ days: number }>(base("/task-archive-settings")); }
export function saveTaskArchiveSettings(days: number) {
  return http<{ days: number }>(base("/task-archive-settings"), { method: "PUT", body: JSON.stringify({ days }) });
}
export function archiveTask(id: string) {
  return http<{ task: CrmTask }>(base(`/tasks/${encodeURIComponent(id)}/archive`), { method: "POST" }).then(taskChanged);
}
