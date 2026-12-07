"""Contract-scoped explicit permissions for active, ordinary local members.

All state is fetched from a service-only RPC, and verified again atomically on
save. A browser revision detects stale forms; it never authorizes a request.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

import httpx

from . import team_access as ta
from .commercial_delegation import eligible_codes, plan_delegation
from .client_access import AccessError
from .ig_supabase import sb_rpc


def _denied() -> AccessError:
    return AccessError("DELEGATION_DENIED", "Você não pode alterar as permissões deste usuário nesta empresa.", status_code=403)


def _conflict() -> AccessError:
    return AccessError("DELEGATION_CONFLICT", "O contrato ou as permissões mudaram. Feche e abra novamente a edição.", status_code=409)


def _revision(state: dict) -> str:
    return hashlib.sha256(json.dumps(state, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _access(row: dict) -> tuple[set[str], bool]:
    role = row.get("role")
    if role not in {"viewer", *ta.LEGACY_ADMIN_ROLES} or row.get("status") != "active":
        raise _denied()
    flags = ({"preset": row["permission_preset"], "view_all": row["view_all"], "access_total": row["access_total"]}
             if row.get("permission_preset") else ta.legacy_flags(role))
    if flags["preset"] not in ta.PRESETS or type(flags["view_all"]) is not bool or type(flags["access_total"]) is not bool:
        raise _denied()
    raw = row.get("overrides")
    if not isinstance(raw, dict) or not raw.keys() <= ta.ALL_CODES or any(type(v) is not bool for v in raw.values()):
        raise _denied()
    # Legacy role fallback reads only the explicit generation grant.
    overrides = list(raw.items()) if row.get("permission_preset") else [(k,v) for k,v in raw.items() if k == ta.REPORT_GENERATE]
    codes = ta.resolve_codes(status="active", overrides=overrides, **flags)
    return codes, flags["access_total"] and role in ta.LEGACY_ADMIN_ROLES


async def _state(client_id: str, actor_id: str, target_id: str) -> tuple[dict, set[str], set[str], set[str], bool]:
    if not client_id or not actor_id or not target_id or actor_id == target_id:
        raise _denied()
    try:
        state = await sb_rpc("read_independent_delegation_state", {"p_client_id":client_id,"p_actor_id":actor_id,"p_target_id":target_id})
    except Exception as exc:
        raise AccessError("DELEGATION_UNAVAILABLE", "Não foi possível verificar as permissões atuais.", status_code=503) from exc
    if not isinstance(state, dict) or state.get("client_id") != client_id:
        raise _denied()
    contract, actor, target = (state.get(k) for k in ("contract","actor","target"))
    if not all(isinstance(v,dict) for v in (contract,actor,target)) or state.get("actor_internal") is not False or state.get("target_internal") is not False:
        raise _denied()
    if actor.get("user_id") != actor_id or target.get("user_id") != target_id or contract.get("operation_mode") != "independent":
        raise _denied()
    if type(contract.get("version")) is not int or contract["version"] < 1 or not isinstance(contract.get("module_keys"),list):
        raise _denied()
    if target.get("role") != "viewer" or target.get("access_total") is not False:
        raise _denied()
    actor_codes, full = _access(actor)
    current, _ = _access(target)
    # Keep even currently latent explicit paid rights protected from a delegated
    # editor. Do not grant them automatically when a prerequisite is restored.
    if target["overrides"].get(ta.REPORT_GENERATE) is True:
        current.add(ta.REPORT_GENERATE)
    try:
        eligible = set(eligible_codes(contract["module_keys"]))
        if not {"team.view","team.edit"} <= actor_codes:
            raise _denied()
    except ValueError as exc:
        raise _denied() from exc
    return state, actor_codes, current, eligible, full


async def read(client_id: str, actor_id: str, target_id: str) -> dict[str, Any]:
    state, actor, current, eligible, full = await _state(client_id,actor_id,target_id)
    editable = eligible if full else (eligible & actor) - ta.EXPLICIT_ADMIN_CODES
    return {"client_id":client_id,"user_id":target_id,"revision":_revision(state),
            "codes":sorted(current),"eligible_codes":sorted(eligible),
            "editable_codes":sorted(editable),"full_admin":full,
            "requires_admin_cleanup":bool(not full and (current - eligible or (ta.REPORT_GENERATE in current and "social_report.view" not in current)))}


async def save(client_id: str, actor_id: str, target_id: str, revision: str, codes: list[str]) -> dict:
    state, actor, current, eligible, full = await _state(client_id,actor_id,target_id)
    if revision != _revision(state):
        raise _conflict()
    if not full and (current - eligible or (ta.REPORT_GENERATE in current and "social_report.view" not in current)):
        raise _denied()
    wanted = set(codes)
    if len(codes) != len(wanted) or not wanted <= eligible:
        raise _denied()
    try:
        plan_delegation(modules=state["contract"]["module_keys"],actor_codes=actor,actor_full_admin=full,
                        current_codes=current,requested_codes=wanted)
        # Canonical resolver must yield the precise selection, with no implied
        # extra rights. Paid permissions cannot be restored from latent rows.
        resolved = ta.resolve_codes(status="active",preset="personalizado",view_all=False,access_total=False,
                                    overrides=[(c,True) for c in wanted])
        if resolved != wanted:
            raise PermissionError("implicit_permission")
    except (PermissionError,ValueError) as exc:
        raise _denied() from exc
    try:
        result = await sb_rpc("save_independent_delegation", {"p_client_id":client_id,"p_actor_id":actor_id,
            "p_target_id":target_id,"p_expected_state":state,"p_codes":sorted(wanted)})
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text if exc.response is not None else ""
        if any(code in detail for code in ("delegation_conflict","40001","55P03","lock_not_available")):
            raise _conflict() from None
        if "delegation_denied" in detail:
            raise _denied() from None
        raise AccessError("DELEGATION_SAVE_FAILED","Não foi possível confirmar a gravação. Atualize a lista.",status_code=503) from None
    except Exception:
        raise AccessError("DELEGATION_SAVE_FAILED","Não foi possível confirmar a gravação. Atualize a lista.",status_code=503) from None
    finally:
        ta.invalidate(client_id,target_id)
    if not isinstance(result,dict) or result.get("client_id") != client_id or result.get("user_id") != target_id or result.get("codes") != sorted(wanted):
        # DB sorts with its own collation; accept only an exact set below.
        if not isinstance(result,dict) or result.get("client_id") != client_id or result.get("user_id") != target_id or not isinstance(result.get("codes"),list) or set(result["codes"]) != wanted or len(result["codes"]) != len(wanted):
            raise AccessError("DELEGATION_SAVE_UNCONFIRMED","Não foi possível confirmar a gravação. Atualize a lista.",status_code=503)
    return {"ok":True,"user_id":target_id,"codes":sorted(wanted)}
