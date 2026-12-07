"""Explicit role transitions within the dormant independent-tenant pilot."""
from __future__ import annotations

import httpx

from . import team_access as ta
from .client_access import AccessError
from .commercial_delegation import eligible_codes
from .independent_delegation import _access, _denied, _conflict
from .ig_supabase import sb_rpc


async def change(client_id: str, actor_id: str, target_id: str, action: str) -> dict:
    if not client_id or not actor_id or not target_id or actor_id == target_id or action not in {"promote","demote"}:
        raise _denied()
    try:
        state = await sb_rpc("read_independent_delegation_state", {
            "p_client_id":client_id,"p_actor_id":actor_id,"p_target_id":target_id})
    except Exception:
        raise AccessError("DELEGATION_UNAVAILABLE","Não foi possível verificar a administração desta empresa.",status_code=503) from None
    if not isinstance(state,dict) or state.get("client_id") != client_id or state.get("actor_internal") is not False or state.get("target_internal") is not False:
        raise _denied()
    contract,actor,target=(state.get(k) for k in ("contract","actor","target"))
    if not all(isinstance(v,dict) for v in (contract,actor,target)):
        raise _denied()
    if contract.get("operation_mode")!="independent" or type(contract.get("version")) is not int or contract["version"]<1 or not isinstance(contract.get("module_keys"),list):
        raise _denied()
    if actor.get("user_id")!=actor_id or target.get("user_id")!=target_id:
        raise _denied()
    actor_codes,full=_access(actor)
    if not full or actor.get("access_total") is not True or not {"team.view","team.edit"}<=actor_codes:
        raise _denied()
    if target.get("status")!="active":
        raise _denied()
    if action=="promote":
        if target.get("role")!="viewer" or target.get("access_total") is not False:
            raise _conflict()
    elif target.get("role") not in ta.LEGACY_ADMIN_ROLES or target.get("access_total") is not True:
        raise _conflict()
    try:
        eligible_codes(contract["module_keys"])
    except (ValueError,TypeError):
        raise _denied() from None
    try:
        result=await sb_rpc("change_independent_local_admin", {
            "p_client_id":client_id,"p_actor_id":actor_id,"p_target_id":target_id,
            "p_expected_state":state,"p_action":action})
    except httpx.HTTPStatusError as exc:
        detail=exc.response.text if exc.response is not None else ""
        if any(code in detail for code in ("delegation_conflict","40001","55P03","lock_not_available")):
            raise _conflict() from None
        if "delegation_denied" in detail:
            raise _denied() from None
        raise AccessError("ADMIN_CHANGE_FAILED","Não foi possível confirmar a alteração. Atualize a lista.",status_code=503) from None
    except Exception:
        raise AccessError("ADMIN_CHANGE_FAILED","Não foi possível confirmar a alteração. Atualize a lista.",status_code=503) from None
    finally:
        ta.invalidate(client_id,target_id)
    expected_role="client_admin" if action=="promote" else "viewer"
    if (not isinstance(result,dict) or result.get("client_id")!=client_id or result.get("user_id")!=target_id
        or result.get("role")!=expected_role or result.get("access_total") is not (action=="promote")
        or result.get("explicit_grants_reset") is not True):
        raise AccessError("ADMIN_CHANGE_UNCONFIRMED","Não foi possível confirmar a alteração. Atualize a lista.",status_code=503)
    return result
