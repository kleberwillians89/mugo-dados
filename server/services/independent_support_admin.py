"""Audited support for existing local administrators; no identity or password changes."""
from __future__ import annotations
import httpx
from . import team_access as ta
from .client_access import AccessError
from .commercial_delegation import eligible_codes
from .independent_delegation import _denied, _conflict, _revision
from .ig_supabase import sb_rpc


def _error(exc: Exception) -> AccessError:
    detail=exc.response.text if isinstance(exc,httpx.HTTPStatusError) and exc.response is not None else ""
    if "independent_last_local_admin" in detail:
        return AccessError("LAST_LOCAL_ADMIN","Defina outro administrador ativo antes de retirar esta administração.",status_code=409)
    if any(code in detail for code in ("delegation_conflict","40001","55P03","lock_not_available")):
        return _conflict()
    if "delegation_denied" in detail:
        return _denied()
    return AccessError("SUPPORT_ADMIN_UNAVAILABLE","Não foi possível confirmar a administração local. Atualize a lista.",status_code=503)


async def _state(cid:str,actor:str,target:str)->dict:
    if not cid or not actor or not target or actor==target:
        raise _denied()
    try:
        s=await sb_rpc("read_independent_support_admin_state",{"p_client_id":cid,"p_actor_id":actor,"p_target_id":target})
    except Exception as exc:
        raise _error(exc) from None
    if not isinstance(s,dict) or s.get("client_id")!=cid or s.get("actor_internal") is not True or s.get("target_internal") is not False or type(s.get("membership_guard_enabled")) is not bool:
        raise _denied()
    contract,row=s.get("contract"),s.get("target")
    if not isinstance(contract,dict) or contract.get("operation_mode")!="independent" or type(contract.get("version")) is not int or contract["version"]<1 or not isinstance(contract.get("module_keys"),list):
        raise _denied()
    if not isinstance(row,dict) or row.get("user_id")!=target or row.get("status")!="active" or row.get("role") not in {"viewer",*ta.LEGACY_ADMIN_ROLES}:
        raise _denied()
    try:eligible_codes(contract["module_keys"])
    except (ValueError,TypeError):raise _denied() from None
    return s


async def read(cid:str,actor:str,target:str)->dict:
    s=await _state(cid,actor,target)
    row=s["target"]
    return {"client_id":cid,"user_id":target,"revision":_revision(s),"role":row["role"],
            "canonical_admin":row["role"]=="client_admin" and row.get("permission_preset")=="administrador" and row.get("access_total") is True and row.get("view_all") is True}


async def change(cid:str,actor:str,target:str,revision:str,action:str)->dict:
    if action not in {"promote","demote"}:raise _denied()
    s=await _state(cid,actor,target)
    if _revision(s)!=revision:raise _conflict()
    if action=="demote" and s["target"]["role"] not in ta.LEGACY_ADMIN_ROLES:raise _denied()
    try:
        result=await sb_rpc("change_independent_support_admin",{"p_client_id":cid,"p_actor_id":actor,"p_target_id":target,"p_expected_state":s,"p_action":action})
    except Exception as exc:
        raise _error(exc) from None
    finally:
        ta.invalidate(cid,target)
    if not isinstance(result,dict) or result.get("client_id")!=cid or result.get("user_id")!=target or result.get("role")!=("client_admin" if action=="promote" else "viewer") or result.get("access_total") is not (action=="promote") or result.get("explicit_grants_reset") is not True:
        raise AccessError("SUPPORT_ADMIN_UNCONFIRMED","Não foi possível confirmar a alteração. Atualize a lista.",status_code=503)
    return result
