"""Explicit opt-ins for full local administrators, without changing their role."""
from __future__ import annotations

import httpx

from . import team_access as ta
from .client_access import AccessError
from .commercial_delegation import eligible_codes
from .independent_delegation import _access, _denied, _conflict, _revision
from .ig_supabase import sb_rpc

SPECIAL = frozenset(ta.OPT_IN_CODES | ta.EXPLICIT_ADMIN_CODES)


async def _state(cid: str, actor_id: str, target_id: str) -> tuple[dict, set[str], set[str]]:
    if not cid or not actor_id or not target_id:
        raise _denied()
    try:
        state = await sb_rpc("read_independent_delegation_state", {
            "p_client_id":cid,"p_actor_id":actor_id,"p_target_id":target_id})
    except Exception:
        raise AccessError("DELEGATION_UNAVAILABLE","Não foi possível verificar as permissões atuais.",status_code=503) from None
    if not isinstance(state,dict) or state.get("client_id")!=cid or state.get("actor_internal") is not False or state.get("target_internal") is not False:
        raise _denied()
    contract,actor,target=(state.get(k) for k in ("contract","actor","target"))
    if not all(isinstance(v,dict) for v in (contract,actor,target)):
        raise _denied()
    if actor.get("user_id")!=actor_id or target.get("user_id")!=target_id or contract.get("operation_mode")!="independent" or type(contract.get("version")) is not int or contract["version"]<1 or not isinstance(contract.get("module_keys"),list):
        raise _denied()
    actor_codes,full=_access(actor)
    _,target_full=_access(target)
    if not full or not target_full or actor.get("access_total") is not True or target.get("access_total") is not True or target.get("permission_preset")!="administrador" or not {"team.view","team.edit"}<=actor_codes:
        raise _denied()
    try:
        eligible=set(eligible_codes(contract["module_keys"])) & SPECIAL
    except (TypeError,ValueError):
        raise _denied() from None
    current={c for c,v in target["overrides"].items() if c in SPECIAL and v is True}
    return state,current,eligible


async def read(cid: str, actor_id: str, target_id: str) -> dict:
    state,current,eligible=await _state(cid,actor_id,target_id)
    return {"client_id":cid,"user_id":target_id,"revision":_revision(state),
            "codes":sorted(current),"eligible_codes":sorted(eligible),"editable_codes":sorted(eligible),
            "full_admin":True,"requires_admin_cleanup":False,"admin_special":True}


async def save(cid: str, actor_id: str, target_id: str, revision: str, codes: list[str]) -> dict:
    state,current,eligible=await _state(cid,actor_id,target_id)
    if revision!=_revision(state):
        raise _conflict()
    wanted=set(codes)
    if len(wanted)!=len(codes) or not wanted<=eligible or ("social_media.edit" in wanted and "social_media.view" not in wanted):
        raise _denied()
    try:
        result=await sb_rpc("save_independent_admin_permissions",{
            "p_client_id":cid,"p_actor_id":actor_id,"p_target_id":target_id,
            "p_expected_state":state,"p_codes":sorted(wanted)})
    except httpx.HTTPStatusError as exc:
        detail=exc.response.text if exc.response is not None else ""
        if any(code in detail for code in ("delegation_conflict","40001","55P03","lock_not_available")):
            raise _conflict() from None
        if "delegation_denied" in detail:
            raise _denied() from None
        raise AccessError("DELEGATION_SAVE_FAILED","Não foi possível confirmar a gravação. Atualize a lista.",status_code=503) from None
    except Exception:
        raise AccessError("DELEGATION_SAVE_FAILED","Não foi possível confirmar a gravação. Atualize a lista.",status_code=503) from None
    finally:
        ta.invalidate(cid,target_id)
    if not isinstance(result,dict) or result.get("client_id")!=cid or result.get("user_id")!=target_id or not isinstance(result.get("codes"),list) or sorted(result["codes"])!=sorted(wanted):
        raise AccessError("DELEGATION_SAVE_UNCONFIRMED","Não foi possível confirmar a gravação. Atualize a lista.",status_code=503)
    return {"ok":True,"user_id":target_id,"codes":sorted(wanted)}
