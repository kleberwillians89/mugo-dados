"""Tarefas da empresa, guardadas no próprio Mugoverso (antes só lidas do CRM Mugô).

Devolve o mesmo formato que a ponte do CRM devolvia ({available, tasks}), então quadro, Central,
painel do cliente e lista do cliente continuam iguais.

- Equipe Mugô: vê e gerencia todas as tarefas da empresa.
- Cliente: vê só as marcadas como visíveis ao cliente; com "Gerenciar tarefas" cria e altera essas
  (o que o cliente cria nasce visível para ele).

Aprovação (como no iAgência): Em produção → Aprovação interna (equipe Mugô aprova ou pede ajuste) →
Aprovação do cliente (qualquer pessoa da empresa aprova ou pede ajuste) → Aprovada. Ajuste volta para
"Ajustes" com o comentário; reenviar recomeça a rodada. Tarefa só interna (não visível ao cliente ou sem
aprovação do cliente) termina na aprovação interna. O cliente não vê a etapa interna (aparece "Em produção")
nem os comentários internos. Histórico em ``studio_task_events``.
"""
from __future__ import annotations

import re

import hashlib
from datetime import date, datetime, time, timezone
from typing import Any, Dict, List, Optional

from .ig_supabase import sb_insert, sb_rpc, sb_select, sb_update
from .studio_calendar import StudioError

TABLE = "studio_tasks"
STATUSES = ("pending", "in_progress", "internal_review", "client_review", "changes", "completed", "cancelled")
OPEN_STATUSES = ("pending", "in_progress", "internal_review", "client_review", "changes")
EVENTS = "studio_task_events"
PRIORITIES = ("low", "medium", "high", "urgent")
COLUMNS = ("id,client_id,title,notes,status,priority,due_date,due_time,category,assignee_name,"
           "visible_to_client,completed_at,created_at,updated_at,deliverable_url,needs_client_approval,approval_round,approved_at")
# Com a ligação ao Calendário (migração 000097); sem ela, cai para COLUMNS e depois LEGACY_COLUMNS.
LINKED_COLUMNS = COLUMNS + ",calendar_item_id"
# Com o responsável como usuário (migração 000100): quem não é admin vê só as tarefas dele.
SCOPED_COLUMNS = LINKED_COLUMNS + ",assignee_user_id,created_by"
MULTI_COLUMNS = SCOPED_COLUMNS + ",assignee_user_ids,assignee_names"
LEGACY_COLUMNS = ("id,client_id,title,notes,status,priority,due_date,due_time,category,assignee_name,"
                  "visible_to_client,completed_at,created_at,updated_at")
_COLORS = ("#2f6f8f", "#8a5a9e", "#b0693a", "#3f7f5a", "#a3485a", "#5b6bbf", "#7a7a2a", "#3a8a8a")


def _color(name: str) -> str:
    return _COLORS[int(hashlib.sha1(name.encode()).hexdigest(), 16) % len(_COLORS)]


def task_view(row: Dict[str, Any], *, client_view: bool = False) -> Dict[str, Any]:
    """Mesmo formato do CRM (CrmTask no frontend) + visible_to_client e aprovação."""
    who = str(row.get("assignee_name") or "").strip()
    status = row.get("status") or "pending"
    if client_view and status == "internal_review":
        status = "in_progress"  # a etapa interna não aparece para o cliente
    ids = [str(uid) for uid in (row.get("assignee_user_ids") or []) if uid]
    names = [str(name) for name in (row.get("assignee_names") or [])]
    if not ids and row.get("assignee_user_id"):
        ids = [str(row["assignee_user_id"])]
    if not names and who:
        names = [who]
    assignees = [{"user_id": uid, "name": names[index] if index < len(names) else who or "Responsável",
                  "color": _color(names[index] if index < len(names) else who or uid)}
                 for index, uid in enumerate(ids)]
    if not assignees and who:
        assignees = [{"user_id": None, "name": who, "color": _color(who)}]
    return {
        "id": str(row.get("id")), "title": row.get("title") or "", "status": status,
        "deliverable_url": row.get("deliverable_url"), "needs_client_approval": row.get("needs_client_approval", True) is not False,
        "approval_round": int(row.get("approval_round") or 0), "approved_at": row.get("approved_at"),
        "priority": row.get("priority"), "due_date": row.get("due_date"),
        "due_time": str(row["due_time"])[:5] if row.get("due_time") else None,
        "starts_at": None, "category": row.get("category"), "task_type": None, "tags": [],
        "notes": row.get("notes"), "updated_at": row.get("updated_at"),
        "assignee": assignees[0] if assignees else None,
        "assignees": assignees,
        "visible_to_client": bool(row.get("visible_to_client")),
        "calendar_item_id": str(row["calendar_item_id"]) if row.get("calendar_item_id") else None,
    }


def _mine(row: Dict[str, Any], user_id: str) -> bool:
    return (user_id in (str(row.get("assignee_user_id") or ""), str(row.get("created_by") or ""))
            or user_id in {str(uid) for uid in (row.get("assignee_user_ids") or [])})


async def _rows(client_id: str, *, status: Optional[str], limit: int, client_view: bool,
                only_user: Optional[str] = None, offset: int = 0) -> List[Dict[str, Any]]:
    filters = {"client_id": f"eq.{client_id}"}
    if status:
        filters["status"] = f"eq.{status}"
    else:
        filters["status"] = f"in.({','.join(OPEN_STATUSES)})"
    if client_view:
        filters["visible_to_client"] = "is.true"
    kwargs = dict(filters=filters, order="due_date.asc.nullslast,created_at.asc,id.asc", limit=max(1, min(int(limit), 500)))
    if offset:
        kwargs["offset"] = offset
    # Rollout aditivo: marcador de reabertura explícita; fallback mantém bancos anteriores.
    try:
        archive_filters = {**filters}
        if only_user:
            archive_filters["or"] = f"(assignee_user_ids.cs.{{{only_user}}},assignee_user_id.eq.{only_user},created_by.eq.{only_user})"
        return await sb_select(TABLE, select=MULTI_COLUMNS + ",archive_reopened_at", **{**kwargs, "filters": archive_filters})
    except Exception:
        pass
    if only_user:
        # Membro sem "ver tarefas de todos": só as dele (responsável ou quem criou).
        try:
            return await sb_select(TABLE, select=MULTI_COLUMNS, **{**kwargs, "filters": {
                **filters, "or": f"(assignee_user_ids.cs.{{{only_user}}},assignee_user_id.eq.{only_user},created_by.eq.{only_user})"}})
        except Exception:  # noqa: BLE001 — sem a migração 000100: só as que ele criou (nunca as dos outros)
            kwargs["filters"] = {**filters, "created_by": f"eq.{only_user}"}
    try:
        return await sb_select(TABLE, select=MULTI_COLUMNS if not only_user else LINKED_COLUMNS, **kwargs)
    except Exception:  # noqa: BLE001 — migration 000116 pending
        pass
    try:
        if only_user:
            # Older DB fallback stays scoped; never list other people's tasks.
            legacy_filters = {**filters, "or": f"(assignee_user_id.eq.{only_user},created_by.eq.{only_user})"}
            return await sb_select(TABLE, select=SCOPED_COLUMNS, **{**kwargs, "filters": legacy_filters})
        return await sb_select(TABLE, select=SCOPED_COLUMNS, **kwargs)
    except Exception:  # noqa: BLE001 — sem a migração 000100
        pass
    try:
        return await sb_select(TABLE, select=LINKED_COLUMNS, **kwargs)
    except Exception:  # noqa: BLE001 — sem a migração 000097
        pass
    try:
        return await sb_select(TABLE, select=COLUMNS, **kwargs)
    except Exception:  # noqa: BLE001 — sem a migração 000096: colunas e etapas antigas
        if status in (None, "pending", "in_progress", "completed", "cancelled"):
            if not status:
                kwargs["filters"] = {**filters, "status": "in.(pending,in_progress)"}
            return await sb_select(TABLE, select=LEGACY_COLUMNS, **kwargs)
        raise


async def list_tasks(client_id: str, *, status: Optional[str] = None, limit: int = 200,
                     client_view: bool = False, only_user: Optional[str] = None) -> Dict[str, Any]:
    if status and status not in STATUSES:
        raise StudioError("STATUS_INVALID")
    try:
        rows = await _rows(client_id, status=status, limit=limit, client_view=client_view, only_user=only_user)
        # Indicadores e próximas entregas usam a população completa, não a primeira página.
        size = max(1, min(int(limit), 500))
        while len(rows) and len(rows) % size == 0:
            batch = await _rows(client_id, status=status, limit=size, client_view=client_view,
                                only_user=only_user, offset=len(rows))
            rows.extend(batch)
            if len(batch) < size:
                break
    except Exception as exc:  # noqa: BLE001 — tabela ainda não criada (migração 000089)
        print(f"[studio_tasks] list client_id={client_id} unavailable error_type={type(exc).__name__}")
        return {"available": False, "reason": "migration_pending"}
    if not status:  # só a lista de abertas: tarefa de post já aprovado sai de Ajustes na hora
        rows = await reconcile_calendar_tasks(client_id, rows)
    tasks = [task_view(r, client_view=client_view) for r in rows]
    await add_requirement_progress(client_id, tasks)
    if not status and not client_view:
        from .social_work_stage import stages, attach
        tasks = attach(tasks, await stages(client_id, rows))
    return {"available": True, "tasks": tasks}


async def add_requirement_progress(client_id: str, tasks: list) -> None:
    for start in range(0, len(tasks), 200):
        batch = tasks[start:start + 200]
        try:
            progress = await sb_rpc("studio_task_requirement_progress", {
                "p_client_id": client_id, "p_task_ids": [t["id"] for t in batch],
            })
            by_task = {str(p["task_id"]): {"total": int(p["total"]), "completed": int(p["completed"])} for p in progress or []}
            for task in batch:
                if task["id"] in by_task:
                    task["deliverable_progress"] = by_task[task["id"]]
        except Exception as exc:  # rollout anterior à migration: nunca inventar contagem
            print(f"[studio_tasks] deliverable_progress_unavailable error_type={type(exc).__name__}")


async def change_notes(client_id: str, task_ids: List[str], *, client_view: bool) -> Dict[str, str]:
    """O último pedido de ajuste de cada tarefa em Ajustes, para o card mostrar o que mudar sem abrir.
    O cliente só vê pedido não interno. Nunca levanta."""
    if not task_ids:
        return {}
    filters = {"client_id": f"eq.{client_id}", "task_id": f"in.({','.join(task_ids[:200])})",
               "kind": "in.(ajuste_interno,ajuste_cliente)", "comment": "not.is.null"}
    if client_view:
        filters["internal"] = "is.false"
    try:
        rows = await sb_select(EVENTS, select="task_id,comment,created_at", filters=filters, order="created_at.desc", limit=500)
    except Exception as exc:  # noqa: BLE001
        print(f"[studio_tasks] change_notes_unavailable client_id={client_id} {type(exc).__name__}")
        return {}
    out: Dict[str, str] = {}
    for r in rows:
        key = str(r.get("task_id"))
        if key not in out and str(r.get("comment") or "").strip():
            out[key] = str(r["comment"]).strip()[:280]
    return out


async def list_client_tasks(client_id: str) -> Dict[str, Any]:
    """Visão do cliente: só visíveis, sem observações nem responsável."""
    out: List[Dict[str, Any]] = []
    for status in (None, "completed"):
        result = await list_tasks(client_id, status=status, limit=50, client_view=True)
        if not result.get("available"):
            return result
        out += [{k: t[k] for k in ("id", "title", "status", "due_date", "updated_at")} for t in result["tasks"]]
    return {"available": True, "tasks": out}


def _clean(data: Dict[str, Any], *, partial: bool) -> Dict[str, Any]:
    row: Dict[str, Any] = {}
    if "title" in data or not partial:
        title = str(data.get("title") or "").strip()[:200]
        if not title:
            raise StudioError("TASK_TITLE_REQUIRED")
        row["title"] = title
    if "notes" in data:
        row["notes"] = (str(data.get("notes") or "").strip()[:4000]) or None
    if "status" in data:
        if data["status"] not in STATUSES:
            raise StudioError("STATUS_INVALID")
        row["status"] = data["status"]
        row["completed_at"] = datetime.now(timezone.utc).isoformat() if data["status"] == "completed" else None
    if "priority" in data:
        if data["priority"] not in (None, "", *PRIORITIES):
            raise StudioError("PRIORITY_INVALID")
        row["priority"] = data["priority"] or None
    if "due_date" in data:
        value = data.get("due_date")
        if value:
            try:
                value = date.fromisoformat(str(value)[:10]).isoformat()
            except ValueError:
                raise StudioError("DUE_DATE_INVALID") from None
        row["due_date"] = value or None
    if "due_time" in data:
        value = data.get("due_time")
        if value:
            try:
                value = time.fromisoformat(str(value)[:5]).strftime("%H:%M")
            except ValueError:
                raise StudioError("DUE_DATE_INVALID") from None
        row["due_time"] = value or None
    for key, size in (("category", 60), ("assignee_name", 80)):
        if key in data:
            row[key] = (str(data.get(key) or "").strip()[:size]) or None
    if "assignee_user_ids" in data:
        values = data["assignee_user_ids"]
        if not isinstance(values, list) or len(values) > 15:
            raise StudioError("ASSIGNEE_INVALID", "Selecione até 15 responsáveis.")
        ids = [str(item).strip() for item in values]
        if (any(not re.fullmatch(r"[0-9a-fA-F-]{36}", item) for item in ids)
                or len(ids) != len(set(ids))):
            raise StudioError("ASSIGNEE_INVALID", "Responsáveis inválidos ou repetidos.")
        row["assignee_user_ids"] = ids
    if "assignee_user_id" in data:
        value = str(data.get("assignee_user_id") or "").strip()
        if value and not re.fullmatch(r"[0-9a-fA-F-]{36}", value):
            raise StudioError("ASSIGNEE_INVALID", "Responsável inválido.")
        row["assignee_user_id"] = value or None
    if "visible_to_client" in data:
        row["visible_to_client"] = bool(data["visible_to_client"])
    if "needs_client_approval" in data:
        row["needs_client_approval"] = bool(data["needs_client_approval"])
    if "deliverable_url" in data:
        url = str(data.get("deliverable_url") or "").strip()[:1000]
        if url and not url.startswith("https://"):
            raise StudioError("DELIVERABLE_URL_INVALID", "O link da entrega precisa começar com https://")
        row["deliverable_url"] = url or None
    return row


async def _owned(client_id: str, task_id: str, *, client_view: bool, only_user: Optional[str] = None) -> Dict[str, Any]:
    filters = {"client_id": f"eq.{client_id}", "id": f"eq.{task_id}"}
    rows = None
    for columns in (MULTI_COLUMNS, SCOPED_COLUMNS, LINKED_COLUMNS, COLUMNS, LEGACY_COLUMNS):
        try:
            rows = await sb_select(TABLE, select=columns, filters=filters, limit=1)
            break
        except Exception:  # noqa: BLE001 — legacy migration compatibility
            continue
    if not rows or (client_view and not rows[0].get("visible_to_client")) or (only_user and not _mine(rows[0], only_user)):
        raise StudioError("TASK_NOT_FOUND")
    return rows[0]


async def _normalize_assignees(client_id: str, row: Dict[str, Any], *, only_user: Optional[str] = None) -> None:
    """Validate every selected user belongs to this tenant; keep legacy primary fields in sync."""
    if "assignee_user_ids" not in row:
        return
    ids = row["assignee_user_ids"]
    if only_user:
        if not ids:
            ids = [only_user]  # restricted member creates or updates only own assignment
            row["assignee_user_ids"] = ids
        if any(uid != only_user for uid in ids):
            raise StudioError("ASSIGNEE_INVALID", "Este perfil só pode atribuir tarefas a si mesmo.")
    if ids:
        from .team_admin import list_members
        members = (await list_members(client_id)).get("items") or []
        by_id = {str(m.get("user_id")): m for m in members if m.get("user_id") and m.get("status") == "active"}
        if any(uid not in by_id for uid in ids):
            raise StudioError("ASSIGNEE_INVALID", "Selecione somente integrantes ativos desta empresa.")
        names = [str(by_id[uid].get("name") or by_id[uid].get("login") or "Integrante")[:80] for uid in ids]
    else:
        names = []
    row.update(assignee_names=names, assignee_user_id=ids[0] if ids else None,
               assignee_name=names[0] if names else None)


async def create_task(client_id: str, data: Dict[str, Any], *, user_id: str, client_view: bool,
                      only_user: Optional[str] = None, origin_key: Optional[str] = None) -> Dict[str, Any]:
    # Delivery preference belongs to the creation request, not the tasks table.
    send_whatsapp = data.get("send_whatsapp") is not False
    row = _clean(data, partial=False)
    await _normalize_assignees(client_id, row, only_user=only_user)
    if only_user and not row.get("assignee_user_id"):
        row["assignee_user_id"] = only_user  # quem só vê as próprias tarefas cria para si
    row.setdefault("status", "pending")
    row.setdefault("needs_client_approval", False)  # new tasks require client review only by explicit choice
    if client_view:
        row["visible_to_client"] = True  # o que o cliente cria é dele também
    payload = {"client_id": client_id, "created_by": user_id, **row}
    if origin_key:
        payload["origin_key"] = str(origin_key)[:240]
    try:
        created = await sb_insert(TABLE, payload)
    except Exception:
        if not origin_key:
            raise
        existing = await sb_select(TABLE, select=MULTI_COLUMNS, filters={
            "client_id": f"eq.{client_id}", "origin_key": f"eq.{str(origin_key)[:240]}"}, limit=1)
        if not existing:
            raise
        return task_view(existing[0], client_view=client_view)
    if not created:
        raise StudioError("TASK_SAVE_FAILED")
    # Persist private notifications after the task is committed. Delivery errors
    # must never turn a successful task create into a failed UI response.
    try:
        from .task_assignment_notifications import notify_assignment
        await notify_assignment(client_id, created, send_whatsapp=send_whatsapp)
    except Exception as exc:  # noqa: BLE001
        print(f"[studio_tasks] notification_failed error_type={type(exc).__name__}")
    return task_view(created)


async def update_task(client_id: str, task_id: str, data: Dict[str, Any], *, client_view: bool,
                      only_user: Optional[str] = None) -> Dict[str, Any]:
    await _owned(client_id, task_id, client_view=client_view, only_user=only_user)
    if "status" in data:
        raise StudioError("STATUS_TRANSITION_REQUIRED", "Use uma ação de etapa para mover a tarefa.")
    patch = _clean(data, partial=True)
    await _normalize_assignees(client_id, patch, only_user=only_user)
    if client_view:
        patch.pop("visible_to_client", None)  # cliente não esconde tarefa da própria visão
    patch["updated_at"] = datetime.now(timezone.utc).isoformat()
    rows = await sb_update(TABLE, filters={"client_id": f"eq.{client_id}", "id": f"eq.{task_id}"}, patch=patch)
    if not rows:
        raise StudioError("TASK_NOT_FOUND")
    return task_view(rows[0], client_view=client_view)


MANUAL_TRANSITIONS = {
    "pending": ("in_progress", "cancelled"),
    "in_progress": ("pending", "completed", "cancelled"),
    "changes": ("in_progress", "cancelled"),
    "completed": ("in_progress",),
    "cancelled": ("pending",),
}


async def transition_task(client_id: str, task_id: str, target: str, *, user_id: str,
                          actor_name: str, is_agency: bool, client_view: bool,
                          only_user: Optional[str] = None) -> Dict[str, Any]:
    task = await _owned(client_id, task_id, client_view=client_view, only_user=only_user)
    source = str(task.get("status") or "")
    if target == "completed" and str(task.get("category") or "").casefold() == "social media":
        from .social_work_stage import stage_for_task
        stage = await stage_for_task(client_id, task)
        if stage and (stage["status"] in ("internal_review", "client_review", "changes") or stage.get("source")=="calendar_plan"):
            raise StudioError("REVIEW_PENDING", "Conclua as revisões e ajustes do Social Media antes de concluir a tarefa.")
    if target not in MANUAL_TRANSITIONS.get(source, ()):
        raise StudioError("STAGE_INVALID", "Esta movimentação não é permitida para a etapa atual.")
    try:
        row = await sb_rpc("transition_studio_task", {
            "p_client_id": client_id, "p_task_id": task_id, "p_expected_status": source,
            "p_target": target, "p_actor_id": user_id or None, "p_actor_name": actor_name[:120],
            "p_actor_side": "mugo" if is_agency or only_user else "cliente", "p_internal": not client_view,
        })
    except Exception as exc:
        if "REVIEW_PENDING" in str(exc):
            raise StudioError("REVIEW_PENDING", "Decida as versões pendentes antes de avançar a tarefa.") from None
        if "TASK_DELIVERABLES_INCOMPLETE" in str(exc):
            raise StudioError("TASK_DELIVERABLES_INCOMPLETE", "Conclua os entregáveis obrigatórios e suas aprovações antes de concluir a tarefa.") from None
        if "STAGE_INVALID" in str(exc):
            raise StudioError("STAGE_INVALID", "Alguém mexeu nesta tarefa agora (atualize a tela).") from None
        raise
    if not isinstance(row, dict) or not row.get("id"):
        raise StudioError("TASK_SAVE_FAILED")
    return task_view(row, client_view=client_view)


async def delete_task(client_id: str, task_id: str, *, user_id: str, actor_name: str,
                      is_agency: bool, client_view: bool, only_user: Optional[str] = None) -> Dict[str, Any]:
    """Compatibilidade da rota DELETE: cancela com histórico; nunca remove fisicamente."""
    task = await _owned(client_id, task_id, client_view=client_view, only_user=only_user)
    if task.get("status") == "cancelled":
        return task_view(task, client_view=client_view)
    return await transition_task(client_id, task_id, "cancelled", user_id=user_id,
                                 actor_name=actor_name, is_agency=is_agency,
                                 client_view=client_view, only_user=only_user)


# ------------------------------------------------------------------ aprovação

ACTIONS = {
    # ação: (quem pode, etapas de origem, etapa de destino, evento, interno, comentário obrigatório)
    "submit": ("mugo", ("pending", "in_progress", "changes"), "internal_review", "enviado_interno", True, False),
    "internal_approve": ("mugo", ("internal_review",), None, "aprovado_interno", True, False),
    "internal_changes": ("mugo", ("internal_review",), "changes", "ajuste_interno", True, True),
    "client_approve": ("any", ("client_review",), "completed", "aprovado_cliente", False, False),
    "client_changes": ("any", ("client_review",), "changes", "ajuste_cliente", False, True),
    "comment": ("any", STATUSES, None, "comentario", None, True),
}


def next_status(action: str, task: Dict[str, Any]) -> Optional[str]:
    """Destino da ação; aprovação interna vai ao cliente só se a tarefa é visível e pede aprovação dele."""
    if action == "internal_approve":
        to_client = bool(task.get("visible_to_client")) and task.get("needs_client_approval", True) is not False
        return "client_review" if to_client else "completed"
    return ACTIONS[action][2]


async def approval_action(client_id: str, task_id: str, action: str, *, comment: Optional[str], user_id: str,
                          actor_name: str, is_agency: bool, internal_comment: bool = False,
                          only_user: Optional[str] = None) -> Dict[str, Any]:
    if action not in ACTIONS:
        raise StudioError("ACTION_INVALID", "Ação inválida.")
    who, sources, _, _, internal, needs_comment = ACTIONS[action]
    # Quem é responsável pela tarefa (only_user) também manda para a aprovação interna; aprovar é da equipe.
    if who == "mugo" and not is_agency and not (action == "submit" and only_user):
        raise StudioError("FORBIDDEN", "Só quem tem a aprovação interna liberada aprova ou pede ajuste aqui.")
    task = await _owned(client_id, task_id, client_view=not (is_agency or only_user), only_user=only_user)
    if task.get("status") not in sources:
        raise StudioError("STAGE_INVALID", "A tarefa não está nesta etapa (atualize a tela).")
    if action == "submit" and str(task.get("category") or "").casefold() == "social media":
        from .social_work_stage import stage_for_task
        stage = await stage_for_task(client_id, task)
        if stage and (stage["status"] in ("internal_review", "client_review", "changes") or stage.get("source")=="calendar_plan"):
            raise StudioError("REVIEW_PENDING", "O conteúdo tem uma revisão ou ajuste no Social Media. Decida a versão no fluxo correspondente.")
    text = str(comment or "").strip()[:2000]
    if needs_comment and not text:
        raise StudioError("COMMENT_REQUIRED", "Escreva o que precisa mudar." if action != "comment" else "Escreva o comentário.")
    if internal is None:  # comentário: interno só quando a equipe marca; cliente sempre público
        internal = bool(internal_comment) and is_agency
    try:
        result = await sb_rpc("apply_studio_task_decision", {
            "p_client_id": client_id, "p_task_id": task_id, "p_expected_status": task["status"],
            "p_action": action, "p_comment": text or None, "p_actor_id": user_id or None,
            "p_actor_name": actor_name[:120], "p_actor_side": "mugo" if is_agency else "cliente",
            "p_internal": bool(internal),
        })
    except Exception as exc:
        if "REVIEW_PENDING" in str(exc):
            raise StudioError("REVIEW_PENDING", "Decida as versões pendentes antes de avançar a tarefa.") from None
        if "TASK_DELIVERABLES_INCOMPLETE" in str(exc):
            raise StudioError("TASK_DELIVERABLES_INCOMPLETE", "Conclua os entregáveis obrigatórios e suas aprovações antes de concluir a tarefa.") from None
        if "STAGE_INVALID" in str(exc):
            raise StudioError("STAGE_INVALID", "Alguém mexeu nesta tarefa agora (atualize a tela).") from None
        raise
    row = (result or {}).get("task")
    if not row:
        raise StudioError("TASK_SAVE_FAILED")
    if not is_agency and action in ("client_approve", "client_changes"):
        from .studio_chat import post_decision
        await post_decision(client_id, "aprovado" if action == "client_approve" else "ajuste_solicitado",
                            title=f"Tarefa: {task.get('title') or ''}".strip(), actor_name=actor_name,
                            comment=text or None, user_id=user_id or None)
        if result.get("outbox"):
            from .task_sync_outbox import deliver
            try:
                await deliver(result["outbox"])
            except Exception as exc:  # noqa: BLE001 - decisao ja foi confirmada; job permanece reexecutavel
                print(f"[studio_tasks] task_sync_deferred id={result['outbox'].get('id')} error_type={type(exc).__name__}")
    team = is_agency or bool(only_user)
    return {"task": task_view(row, client_view=not team), "events": await list_events(client_id, task_id, client_view=not team)}


async def list_events(client_id: str, task_id: str, *, client_view: bool) -> List[Dict[str, Any]]:
    filters = {"client_id": f"eq.{client_id}", "task_id": f"eq.{task_id}"}
    if client_view:
        filters["internal"] = "is.false"
    try:
        rows = await sb_select(EVENTS, select="id,kind,internal,comment,actor_name,actor_side,created_at", filters=filters,
                               order="created_at.asc", limit=200)
    except Exception:  # noqa: BLE001 — sem a migração 000096
        return []
    return rows


async def task_history(client_id: str, task_id: str, *, client_view: bool, only_user: Optional[str] = None) -> List[Dict[str, Any]]:
    await _owned(client_id, task_id, client_view=client_view, only_user=only_user)
    return await list_events(client_id, task_id, client_view=client_view)


# ------------------------------------------------------------------ Calendário → Tarefas
# Ajuste pedido num post (cliente ou revisão interna) vira tarefa em "Ajustes" ligada ao post; daí em diante a
# tarefa acompanha o post. A aprovação continua sendo feita no Calendário (link do cliente, Fluxo de aprovação):
# a tarefa é o "a fazer" da equipe e fecha sozinha quando o post é aprovado ou publicado.
# Uma aprovação sem ajuste anterior também gera um cartão concluído (RPC 000198).

CALENDAR_STAGE_TO_TASK = {"rejeitado": "changes", "em_revisao": "internal_review", "aprovado": "completed",
                          "publicado": "completed", "rascunho": "in_progress", "excluido": "cancelled"}


def _post_title(item: Dict[str, Any]) -> str:
    when = str(item.get("scheduled_at") or "")[:10]
    day = f"{when[8:10]}/{when[5:7]}" if len(when) == 10 else ""
    title = str(item.get("title") or "post sem título").strip()[:150]
    return f"Ajuste: {title}" + (f" ({day})" if day else "")


async def sync_calendar_item(client_id: str, item: Dict[str, Any], *, comment: Optional[str] = None,
                             actor_name: Optional[str] = None, by_client: bool = False, with_client: bool = False) -> Optional[str]:
    """Enfileira e aplica a etapa do post de forma idempotente; falhas permanecem reexecutaveis."""
    try:
        status = str(item.get("status") or "")
        target = CALENDAR_STAGE_TO_TASK.get(status)
        if status == "em_revisao" and with_client:
            target = "client_review"  # link de aprovação enviado ao cliente
        if not target or not item.get("id"):
            return None
        item_id = str(item["id"])
        note = str(comment or "").strip()[:2000] or None
        version = str(item.get("updated_at") or item.get("client_edited_at") or "legacy")[:80]
        operation = hashlib.sha256(f"{item_id}|{status}|{target}|{version}|{note or ''}|{by_client}|{with_client}".encode()).hexdigest()
        job = await sb_rpc("enqueue_studio_task_sync", {
            "p_client_id": client_id, "p_kind": "calendar_sync", "p_operation_key": operation,
            "p_payload": {"item_id": item_id, "target": target, "title": _post_title(item),
                          "due_date": str(item.get("scheduled_at") or "")[:10] or None,
                          "comment": note, "actor_name": actor_name or ("Cliente" if by_client else "Equipe Mugô"),
                          "by_client": by_client},
        })
        processed = await sb_rpc("process_calendar_task_sync", {"p_outbox_id": job["id"]})
        return str(processed.get("result") or "unchanged") if processed.get("task_id") else None
    except Exception as exc:  # noqa: BLE001 — sem a migração 000097 ou banco fora: o Calendário segue normal
        try:
            if 'job' in locals() and job.get("id"):
                await sb_update("studio_task_sync_outbox", filters={"id": f"eq.{job['id']}", "client_id": f"eq.{client_id}"},
                                patch={"status": "failed", "attempts": int(job.get("attempts") or 0) + 1,
                                       "last_error": type(exc).__name__[:120], "updated_at": datetime.now(timezone.utc).isoformat()},
                                returning="minimal")
        except Exception:  # noqa: BLE001
            pass
        print(f"[studio_tasks] calendar_sync_failed client_id={client_id} {type(exc).__name__}")
        return None


DONE_POST = ("aprovado", "publicado")


def stale_calendar_tasks(rows: List[Dict[str, Any]], posts: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    """{task_id: novo status} das tarefas abertas cujo post já foi resolvido no Calendário. Puro, para teste.

    O post é a fonte da verdade: aprovado ou publicado → tarefa concluída; post apagado → tarefa cancelada."""
    out: Dict[str, str] = {}
    for row in rows:
        item_id = str(row.get("calendar_item_id") or "")
        if not item_id or row.get("status") in ("completed", "cancelled"):
            continue
        post = posts.get(item_id)
        if post is None or post.get("deleted_at"):
            out[str(row["id"])] = "cancelled"
        elif row.get("archive_reopened_at") and str(post.get("updated_at") or "") <= str(row["archive_reopened_at"]):
            # Reabrir no Arquivo é uma nova execução; a decisão anterior continua no histórico.
            continue
        elif post.get("status") in DONE_POST:
            out[str(row["id"])] = "completed"
    return out


async def reconcile_calendar_tasks(client_id: str, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Corrige tarefas de post que ficaram para trás (aprovação que não sincronizou, publicação automática, post
    apagado): ao listar, conclui ou cancela e devolve a lista sem elas. Nunca levanta; em falha devolve a lista como veio."""
    linked = sorted({str(r["calendar_item_id"]) for r in rows if r.get("calendar_item_id") and r.get("status") not in ("completed", "cancelled")})
    if not linked:
        return rows
    try:
        posts: Dict[str, Dict[str, Any]] = {}
        for start in range(0, len(linked), 100):
            found = await sb_select("studio_calendar_items", select="id,status,deleted_at,updated_at", limit=100, filters={
                "client_id": f"eq.{client_id}", "id": f"in.({','.join(linked[start:start + 100])})"})
            posts.update({str(p["id"]): p for p in found})
        changes = stale_calendar_tasks(rows, posts)
        if not changes:
            return rows
        confirmed: set[str] = set()
        for task_id, target in changes.items():
            task = next((row for row in rows if str(row.get("id")) == task_id), {})
            item_id = str(task.get("calendar_item_id") or "")
            post = posts.get(item_id) or {"id": item_id, "status": "excluido"}
            result = await sync_calendar_item(client_id, post, actor_name="Calendário")
            if result is not None:
                confirmed.add(task_id)
        print(f"[studio_tasks] calendar_reconciled client_id={client_id} tasks={len(confirmed)}")
        return [r for r in rows if str(r.get("id")) not in confirmed]
    except Exception as exc:  # noqa: BLE001
        print(f"[studio_tasks] calendar_reconcile_failed client_id={client_id} {type(exc).__name__}")
        return rows


async def _event(client_id: str, task_id: str, kind: str, comment: Optional[str], actor_name: Optional[str], by_client: bool, at: str) -> None:
    try:
        await sb_insert(EVENTS, {"client_id": client_id, "task_id": task_id, "kind": kind, "internal": not by_client,
                                 "comment": comment, "actor_id": None, "actor_name": (actor_name or ("Cliente" if by_client else "Equipe Mugô"))[:120],
                                 "actor_side": "cliente" if by_client else "mugo", "created_at": at})
    except Exception as exc:  # noqa: BLE001
        print(f"[studio_tasks] calendar_event_failed {type(exc).__name__}")
