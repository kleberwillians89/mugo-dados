"""Local membership lifecycle; never mutate the person's Supabase Auth account."""
from __future__ import annotations

import httpx

from . import team_access as ta
from .client_access import AccessError
from .commercial_delegation import eligible_codes, plan_delegation
from .independent_delegation import _access, _denied, _conflict
from .ig_supabase import sb_rpc


async def change(client_id: str, actor_id: str, target_id: str, action: str, expected_status: str) -> dict:
    if (not client_id or not actor_id or not target_id or actor_id == target_id
        or action not in {"deactivate","reactivate","remove"} or expected_status not in {"active","inactive"}):
        raise _denied()
    try:
        state = await sb_rpc("read_independent_delegation_state", {
            "p_client_id":client_id,"p_actor_id":actor_id,"p_target_id":target_id})
    except Exception:
        raise AccessError("DELEGATION_UNAVAILABLE","Não foi possível verificar o vínculo atual.",status_code=503) from None
    if not isinstance(state,dict) or state.get("client_id") != client_id or state.get("actor_internal") is not False or state.get("target_internal") is not False:
        raise _denied()
    contract,actor,target = (state.get(k) for k in ("contract","actor","target"))
    if not all(isinstance(v,dict) for v in (contract,actor,target)):
        raise _denied()
    if contract.get("operation_mode") != "independent" or type(contract.get("version")) is not int or contract["version"]<1 or not isinstance(contract.get("module_keys"),list):
        raise _denied()
    if actor.get("user_id") != actor_id or target.get("user_id") != target_id:
        raise _denied()
    actor_codes,full = _access(actor)
    if not full or actor.get("access_total") is not True or not {"team.view","team.edit"} <= actor_codes:
        raise _denied()
    if target.get("role") != "viewer" or target.get("access_total") is not False:
        raise _denied()
    if target.get("status") != expected_status or (action=="deactivate" and expected_status!="active") or (action=="reactivate" and expected_status!="inactive"):
        raise _conflict()
    try:
        eligible = eligible_codes(contract["module_keys"])
        if action=="reactivate":
            raw = target.get("overrides")
            if target.get("permission_preset")!="personalizado" or target.get("view_all") is not False or not isinstance(raw,dict) or any(v is not True for v in raw.values()):
                raise PermissionError("legacy_permissions")
            wanted = set(raw)
            if not wanted <= eligible:
                raise PermissionError("outside_contract")
            plan_delegation(modules=contract["module_keys"],actor_codes=actor_codes,actor_full_admin=True,
                            current_codes=(),requested_codes=wanted)
            restored = ta.resolve_codes(status="active",preset="personalizado",view_all=False,access_total=False,
                                        overrides=list(raw.items()))
            if restored != wanted:
                raise PermissionError("implicit_permission")
    except (PermissionError,ValueError,TypeError):
        raise AccessError("MEMBER_REVIEW_REQUIRED","As permissões antigas precisam ser revisadas antes da reativação. Solicite a revisão à administração Mugô.",status_code=409) from None
    try:
        result = await sb_rpc("change_independent_member_lifecycle", {"p_client_id":client_id,"p_actor_id":actor_id,
            "p_target_id":target_id,"p_expected_state":state,"p_action":action})
    except httpx.HTTPStatusError as exc:
        detail=exc.response.text if exc.response is not None else ""
        if any(code in detail for code in ("delegation_conflict","40001","55P03","lock_not_available")):
            raise _conflict() from None
        if "delegation_denied" in detail:
            raise _denied() from None
        raise AccessError("MEMBER_CHANGE_FAILED","Não foi possível confirmar a alteração. Atualize a lista.",status_code=503) from None
    except Exception:
        raise AccessError("MEMBER_CHANGE_FAILED","Não foi possível confirmar a alteração. Atualize a lista.",status_code=503) from None
    finally:
        ta.invalidate(client_id,target_id)
    if (not isinstance(result,dict) or result.get("client_id")!=client_id or result.get("user_id")!=target_id
        or result.get("action")!=action or (action=="remove" and result.get("account_preserved") is not True)
        or (action!="remove" and result.get("status")!=("active" if action=="reactivate" else "inactive"))):
        raise AccessError("MEMBER_CHANGE_UNCONFIRMED","Não foi possível confirmar a alteração. Atualize a lista.",status_code=503)
    return result
