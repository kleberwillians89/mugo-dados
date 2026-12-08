"""Global support of an ordinary local membership, without changing the account."""
from __future__ import annotations

import httpx
from . import team_access as ta
from .client_access import AccessError
from .independent_delegation import _denied, _conflict, _revision
from .ig_supabase import sb_rpc


def _error(exc:Exception)->AccessError:
    detail=exc.response.text if isinstance(exc,httpx.HTTPStatusError) and exc.response is not None else ""
    if any(code in detail for code in ("delegation_conflict","40001","55P03","lock_not_available")):
        return _conflict()
    if "delegation_denied" in detail:
        return _denied()
    return AccessError("SUPPORT_LIFECYCLE_UNAVAILABLE","Não foi possível confirmar a alteração do vínculo. Atualize a lista.",status_code=503)


async def _state(cid:str,actor:str,target:str)->dict:
    if not cid or not actor or not target or actor==target:
        raise _denied()
    try:
        s=await sb_rpc("read_independent_support_lifecycle_state",{"p_client_id":cid,"p_actor_id":actor,"p_target_id":target})
    except Exception as exc:
        raise _error(exc) from None
    if not isinstance(s,dict) or s.get("client_id")!=cid or s.get("actor_internal") is not True or s.get("target_internal") is not False or type(s.get("membership_guard_enabled")) is not bool:
        raise _denied()
    contract,row=s.get("contract"),s.get("target")
    if not isinstance(contract,dict) or contract.get("operation_mode")!="independent" or type(contract.get("version")) is not int or contract["version"]<1:
        raise _denied()
    if not isinstance(row,dict) or row.get("user_id")!=target or row.get("role")!="viewer" or row.get("access_total") is not False or row.get("status") not in {"active","inactive"} or not isinstance(s.get("membership_marker"),dict):
        raise _denied()
    return s


async def read(cid:str,actor:str,target:str)->dict:
    s=await _state(cid,actor,target)
    return {"client_id":cid,"user_id":target,"status":s["target"]["status"],"revision":_revision(s)}


async def change(cid:str,actor:str,target:str,revision:str,action:str)->dict:
    if action not in {"deactivate","reactivate","remove"}:
        raise _denied()
    s=await _state(cid,actor,target)
    if _revision(s)!=revision or (action=="deactivate" and s["target"]["status"]!="active") or (action=="reactivate" and s["target"]["status"]!="inactive"):
        raise _conflict()
    try:
        result=await sb_rpc("change_independent_support_lifecycle",{"p_client_id":cid,"p_actor_id":actor,
            "p_target_id":target,"p_expected_state":s,"p_action":action})
    except Exception as exc:
        raise _error(exc) from None
    finally:
        ta.invalidate(cid,target)
    expected={"deactivate":"inactive","reactivate":"active","remove":None}[action]
    if not isinstance(result,dict) or result.get("client_id")!=cid or result.get("user_id")!=target or result.get("action")!=action or result.get("status")!=expected or result.get("account_preserved") is not True or result.get("explicit_grants_reset") is not (action=="reactivate"):
        raise AccessError("SUPPORT_LIFECYCLE_UNCONFIRMED","Não foi possível confirmar a alteração. Atualize a lista.",status_code=503)
    return result
