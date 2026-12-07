"""Áreas locais por empresa; áreas da equipe Mugô permanecem compartilhadas.

A classificação interna vem do Cadastro canônico, nunca de dados enviados pelo navegador.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from .ig_supabase import sb_rpc, sb_select
from .client_access import AccessError

TABLE = "member_departments"
SCOPED_TABLE = "tenant_member_departments"
DEPARTMENTS = ("Atendimento", "CRM", "Criação", "Dados", "Design", "Desenvolvimento", "Estratégia", "Mídia", "Operações",
               "Redação", "Social Media")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def clean_departments(values: Any) -> List[str]:
    """Só áreas do catálogo, sem repetir (aceita maiúscula/minúscula diferente). Puro, para teste."""
    by_key = {d.lower(): d for d in DEPARTMENTS}
    out: List[str] = []
    for value in values if isinstance(values, list) else []:
        name = by_key.get(str(value or "").strip().lower())
        if name and name not in out:
            out.append(name)
    return out


async def global_department_admin(user_id: str) -> bool:
    """Fresh global authority, not the tenant-scoped account_manager role."""
    from .platform_admin import is_platform_admin
    if await is_platform_admin(user_id, fresh=True):
        return True
    rows = await sb_select("client_memberships", select="role,status", filters={
        "user_id": f"eq.{user_id}", "role": "eq.agency_admin"}, limit=500)
    return any(row.get("role") == "agency_admin" and (row.get("status") or "active") == "active" for row in rows)


async def departments_of(client_id: str, members: List[Dict[str, Any]]) -> Dict[str, List[str]]:
    if not client_id:
        raise ValueError("Empresa inválida.")
    ids = {str(m.get("user_id")): bool(m.get("is_global_role")) for m in members if _UUID.match(str(m.get("user_id") or ""))}
    out: Dict[str, List[str]] = {u: [] for u in ids}
    for internal, table in ((False, SCOPED_TABLE), (True, TABLE)):
        group = sorted(u for u, role in ids.items() if role == internal)
        for start in range(0, len(group), 50):
            chunk = group[start:start + 50]
            filters = {"user_id": f"in.({','.join(chunk)})"}
            if not internal:
                filters["client_id"] = f"eq.{client_id}"
            try:
                rows = await sb_select(table, select="user_id,department" if internal else "client_id,user_id,department",
                                       filters=filters, limit=1000)
            except Exception as exc:
                print(f"[member_departments] unavailable error_type={type(exc).__name__}")
                raise AccessError("DEPARTMENTS_UNAVAILABLE", "Não foi possível carregar as áreas desta empresa.", status_code=503) from None
            for row in rows:
                uid = str(row.get("user_id") or "")
                if uid not in chunk or (not internal and row.get("client_id") != client_id):
                    raise AccessError("DEPARTMENTS_SCOPE_INVALID", "Não foi possível verificar as áreas desta empresa.", status_code=503)
                out[uid].append(str(row["department"]))
    return {u: sorted(set(v)) for u, v in out.items()}


async def set_departments(client_id: str, user_id: str, departments: Any, *, actor_id: str) -> List[str]:
    if not client_id or not _UUID.match(str(user_id or "")) or not _UUID.match(str(actor_id or "")):
        raise ValueError("Empresa ou usuário inválido.")
    wanted = clean_departments(departments)
    try:
        result = await sb_rpc("save_scoped_member_departments", {
            "p_client_id": client_id, "p_user_id": user_id, "p_departments": wanted, "p_actor_id": actor_id})
    except Exception as exc:
        print(f"[member_departments] save_failed error_type={type(exc).__name__}")
        raise AccessError("DEPARTMENTS_SAVE_FAILED", "Não foi possível salvar as áreas. Atualize a lista e tente novamente.", status_code=503) from None
    if not isinstance(result, dict) or result.get("scope") not in ("agency", "tenant") or not isinstance(result.get("departments"), list) or sorted(result["departments"]) != sorted(wanted):
        raise AccessError("DEPARTMENTS_SAVE_UNCONFIRMED", "Não foi possível confirmar a gravação das áreas.", status_code=503)
    return wanted
