"""Revisar proposta: a Mugô IA sugere mudanças no item aberto; a pessoa vê antes e depois e decide o que aplicar.

Nada muda sozinho. A proposta fica salva na mensagem da própria pessoa (quem aplica não manda o conteúdo, só QUAIS
campos). Na hora de aplicar, se alguém mexeu no campo depois da proposta, não sobrescreve: avisa. No planejamento, a
versão atual é guardada no histórico antes.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .ig_supabase import sb_update
from .studio_calendar import StudioError

# campo → (rótulo, onde fica, limite de texto). "lista" = um item por linha; tupla = colunas separadas por " | ".
BRIEFING = {
    "title": ("Título", "brief", 200), "summary": ("Resumo", "brief", 400), "objective": ("Objetivo", "brief", 400),
    "key_message": ("Mensagem", "brief", 400), "audience": ("Público", "brief", 400), "deadline": ("Prazo", "brief", 10),
    "goal": ("Meta", "brief", 400), "client_summary": ("Versão para o cliente", "brief", 400),
    "deliverables": ("Entregáveis", "lista", 6), "avoid": ("Não fazer", "lista", 4),
}
_INPUTS = {"objective": ("Objetivo", "inputs", 2000), "audience": ("Público", "inputs", 2000), "budget": ("Verba", "inputs", 600),
           "notes": ("Observações", "inputs", 600)}
PLANEJAMENTO = {
    **_INPUTS,
    "context": ("Contexto", "plan", 500), "challenge": ("Desafio", "plan", 300), "insight": ("Insight", "plan", 300),
    "strategy": ("Estratégia", "plan", 600), "big_idea": ("Grande ideia", "plan", 200), "messages": ("Mensagens", "lista", 5),
    "channels": ("Canais", ("channel", "role"), 6), "phases": ("Fases", ("phase", "when", "what"), 6),
    "kpis": ("KPIs", ("kpi", "target"), 5), "risks": ("Riscos", "lista", 4),
}
EVENTO = {**_INPUTS, "location": ("Local", "inputs", 600), "summary": ("Resumo", "plan", 400), "checklist": ("Checklist", "lista", 10)}
FIELDS = {"briefing": BRIEFING, "planejamento": PLANEJAMENTO, "evento": EVENTO}
COLUMN_LIMIT = {"channel": 60, "role": 200, "phase": 60, "when": 60, "what": 240, "kpi": 80, "target": 120}


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def values(item_type: str, row: Dict[str, Any]) -> Dict[str, List[str]]:
    """Valor atual de cada campo, como lista de linhas (o formato que a tela compara). Puro."""
    out: Dict[str, List[str]] = {}
    plan, inputs, brief = row.get("plan") or {}, row.get("inputs") or {}, row.get("brief") or {}
    for key, (_, where, _limit) in FIELDS[item_type].items():
        if where == "brief":
            current = brief.get(key)
        elif where == "inputs":
            current = inputs.get(key)
        elif where == "plan":
            current = plan.get(key)
        else:
            rows = (brief if item_type == "briefing" else plan).get(key) or []
            out[key] = ([_clean(v, 400) for v in rows if _clean(v, 400)] if where == "lista" else
                        [" | ".join(_clean(r.get(c), COLUMN_LIMIT[c]) for c in where) for r in rows if isinstance(r, dict)])
            continue
        out[key] = [_clean(current, 4000)] if _clean(current, 4000) else []
    return out


def prompt(item_type: str, current: Dict[str, List[str]]) -> str:
    lines = []
    for key, (label, where, _) in FIELDS[item_type].items():
        shape = "uma linha por item" if where == "lista" else "uma linha por item, colunas separadas por ' | ': " + ", ".join(where) if isinstance(where, tuple) else "texto"
        lines.append(f"- {key} ({label}; {shape}): {' // '.join(current.get(key) or []) or '(vazio)'}")
    return ("CAMPOS QUE VOCÊ PODE PROPOR MUDAR no item aberto (em 'revisao'):\n" + "\n".join(lines) +
            "\nUse 'revisao' SÓ quando a pessoa pedir para ajustar, melhorar, completar ou corrigir o item aberto, ou aceitar uma mudança "
            "concreta que você sugeriu. Pergunta, dúvida ou análise: revisao vazia. Em 'valor' vai o conteúdo NOVO COMPLETO do campo "
            "(em listas, todas as linhas que devem ficar, não só a nova); só campos que mudam. Nunca invente preço, prazo ou número: "
            "se depender disso, pergunte. Na answer, diga em uma linha o que propôs e que é só clicar em Revisar proposta; nunca diga "
            "que já alterou.")


SCHEMA = {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["campo", "valor", "motivo"],
          "properties": {"campo": {"type": "string"}, "valor": {"type": "array", "items": {"type": "string"}}, "motivo": {"type": "string"}}}}


def propose(item_type: str, item_id: str, title: str, current: Dict[str, List[str]], raw: Any) -> Optional[Dict[str, Any]]:
    """Proposta validada: só campo conhecido, dentro do limite, e que muda de verdade. Puro."""
    changes, seen = [], set()
    for change in raw if isinstance(raw, list) else []:
        key = change.get("campo") if isinstance(change, dict) else None
        if key not in FIELDS[item_type] or key in seen or not isinstance(change.get("valor"), list):
            continue
        label, where, limit = FIELDS[item_type][key]
        lines = [str(v) for v in change["valor"] if str(v or "").strip()]
        if where == "lista":
            after = [_clean(v, 160 if item_type == "briefing" else 200) for v in lines][:limit]
        elif isinstance(where, tuple):
            after = []
            for line in lines[:limit]:
                cols = [c.strip() for c in line.split("|")]
                if len(cols) == len(where) and cols[0]:
                    after.append(" | ".join(_clean(c, COLUMN_LIMIT[n]) for c, n in zip(cols, where)))
            if len(after) != min(len(lines), limit):
                continue  # linha fora do formato: melhor não propor do que perder conteúdo
        else:
            text = _clean(" ".join(lines), limit)
            after = [text] if text else []
        if key == "deadline" and after:
            try:
                datetime.strptime(after[0], "%Y-%m-%d")
            except ValueError:
                continue
        if not after or after == current.get(key):
            continue  # esvaziar campo fica para a mão da pessoa
        seen.add(key)
        changes.append({"campo": key, "rotulo": label, "antes": current.get(key) or [], "depois": after,
                        "motivo": _clean(change.get("motivo"), 240)})
    return {"tipo": item_type, "id": item_id, "titulo": title, "status": "proposta", "campos": changes} if changes else None


def _patch(item_type: str, row: Dict[str, Any], changes: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Só o que a pessoa escolheu, no formato que a própria tela salva. Puro."""
    patch: Dict[str, Any] = {}
    plan, inputs = dict(row.get("plan") or {}), dict(row.get("inputs") or {})
    for c in changes:
        key, after = c["campo"], c["depois"]
        _, where, _ = FIELDS[item_type][key]
        value: Any = (after if where == "lista" else [dict(zip(where, [x.strip() for x in line.split("|")])) for line in after]
                      if isinstance(where, tuple) else after[0])
        if item_type == "briefing":
            patch[key] = value
        elif where == "inputs":
            inputs[key] = value
            patch["inputs"] = inputs
        else:
            plan[key] = value
            patch["plan"] = plan
    return patch


async def apply(client_id: str, message_id: str, *, user_id: str, user_name: str, fields: List[str]) -> Dict[str, Any]:
    """A rota confere a permissão da tela antes. Aqui: proposta da própria pessoa, item desta empresa, sem atropelar edição."""
    from .mugo_ia_actions import MESSAGES, _message
    message = await _message(client_id, user_id, message_id)
    meta = dict(message.get("meta") or {})
    review = dict(meta.get("revisao") or {})
    kind = review.get("tipo")
    if kind not in FIELDS:
        raise StudioError("MUGO_IA_ACTION_NOT_FOUND", "Proposta não encontrada.")
    if review.get("status") == "aplicada":
        return {"revisao": review, "already": True}
    chosen = [c for c in review.get("campos") or [] if c.get("campo") in set(fields) and c.get("campo") in FIELDS[kind]]
    if not chosen:
        raise StudioError("MUGO_IA_ACTION_INVALID", "Escolha pelo menos uma mudança.")
    if kind == "briefing":
        from .studio_briefs import get_brief, update_brief
        row = await get_brief(client_id, review["id"], team=True)
    else:
        from .studio_projects import _keep_current, get_project, require_project_kind, update_project
        await require_project_kind(client_id, review["id"], kind)
        row = await get_project(client_id, review["id"])
    now = values(kind, row)
    changed = [c["rotulo"] for c in chosen if now.get(c["campo"]) != c["antes"]]
    if changed:
        raise StudioError("MUGO_IA_REVIEW_STALE", f"Alguém mudou {', '.join(changed)} depois desta proposta. Peça uma nova para não perder a edição.")
    patch = _patch(kind, row, chosen)
    if kind == "briefing":
        await update_brief(client_id, review["id"], patch)
    else:
        await _keep_current(client_id, row, user_id=user_id, user_name=user_name)
        await update_project(client_id, review["id"], patch, user_id=user_id, user_name=user_name)
    review.update({"status": "aplicada", "aplicados": [c["campo"] for c in chosen], "aplicada_em": datetime.now(timezone.utc).isoformat()})
    try:
        await sb_update(MESSAGES, filters={"id": f"eq.{message_id}", "client_id": f"eq.{client_id}"}, patch={"meta": {**meta, "revisao": review}})
    except Exception as exc:  # noqa: BLE001 — a mudança já foi salva; só a marcação ficou para trás
        print(f"[mugo_ia_review] mark client_id={client_id} error_type={type(exc).__name__}")
    return {"revisao": review, "already": False}


async def target(client_id: str, message_id: str, *, user_id: str) -> Dict[str, Any]:
    """Que item a proposta muda (para a rota pedir a permissão certa)."""
    from .mugo_ia_actions import _message
    review = (await _message(client_id, user_id, message_id)).get("meta", {}).get("revisao") or {}
    if review.get("tipo") not in FIELDS:
        raise StudioError("MUGO_IA_ACTION_NOT_FOUND", "Proposta não encontrada.")
    return review
