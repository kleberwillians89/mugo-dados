"""Mugô IA dentro das telas: o que está aberto e qual conversa continua.

A tela manda só o TIPO e o ID do item aberto (briefing, planejamento, evento). O conteúdo é lido aqui, do banco, já
com a permissão conferida pela rota: nada do que o navegador escreve vira "conteúdo do item". É a última versão
SALVA; edição ainda não salva não entra.

Cada tela (e cada item aberto) tem a própria conversa por pessoa e empresa. O id sai de uuid5, então a mesma pessoa
reencontra a conversa em qualquer aparelho, sem tabela nova.
"""
from __future__ import annotations

from typing import Any, Dict, Optional
from uuid import UUID, uuid5

NAMESPACE = UUID("6d3c1d6e-0f0a-5f6b-9b51-2a0a7c1de907")
ITEM_LABELS = {"briefing": "Briefing", "planejamento": "Planejamento", "evento": "Evento"}
ITEM_CHARS = 6000


def conversation_for(client_id: str, user_id: str, screen: str, item_type: Optional[str] = None,
                     item_id: Optional[str] = None) -> str:
    return str(uuid5(NAMESPACE, "|".join((client_id, user_id, screen, item_type or "", item_id or ""))))


def _lines(pairs) -> str:
    return "\n".join(f"{label}: {value}" for label, value in pairs if value)


def briefing_text(row: Dict[str, Any], *, team: bool) -> str:
    """Puro. O cliente recebe só o que a tela Briefing já mostra a ele (``client_view``)."""
    b = row.get("brief") or {}
    if not team:
        return _lines((("Pedido", row.get("request")), ("Título", b.get("title")), ("Resumo", b.get("client_summary")),
                       ("Prazo", b.get("deadline")), ("Meta", b.get("goal")), ("Situação", row.get("status"))))[:ITEM_CHARS]
    return _lines((("Pedido original", row.get("request")), ("Título", b.get("title")), ("Resumo", b.get("summary")),
                   ("Objetivo", b.get("objective")), ("Mensagem", b.get("key_message")), ("Público", b.get("audience")),
                   ("Prazo", b.get("deadline")), ("Meta", b.get("goal")),
                   ("Entregáveis", "; ".join(map(str, b.get("deliverables") or []))),
                   ("Não fazer", "; ".join(map(str, b.get("avoid") or []))),
                   ("Situação", row.get("status"))))[:ITEM_CHARS]


async def load_item(client_id: str, item_type: str, item_id: str, *, team: bool) -> Dict[str, Any]:
    """Conteúdo salvo do item desta empresa. A rota confere a permissão ANTES de chamar."""
    if item_type == "briefing":
        from .studio_briefs import get_brief
        row = await get_brief(client_id, item_id, team=team)
        title, text = (row.get("brief") or {}).get("title"), briefing_text(row, team=team)
        source = row if team else None  # o cliente não edita o briefing: sem "Revisar proposta"
    else:
        from .studio_projects import get_project, plan_text, require_project_kind
        await require_project_kind(client_id, item_id, item_type)
        project = await get_project(client_id, item_id)
        notes = (project.get("inputs") or {}).get("notes")
        text = plan_text(project) + (f"\nObservações: {notes}" if notes else "")
        text += "" if project.get("plan") else "\n(O plano ainda não foi gerado.)"
        title, source = project.get("title"), project
    from .mugo_ia_review import values
    return {"id": item_id, "campos": values(item_type, source) if source else None, "tipo": item_type, "titulo": " ".join(str(title or ITEM_LABELS[item_type]).split())[:120], "texto": text[:ITEM_CHARS]}
