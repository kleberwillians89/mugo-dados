"""Global support: explicit contract-scoped permissions, no role or identity changes."""
from __future__ import annotations
from . import team_access as ta
from .commercial_delegation import eligible_codes, plan_delegation
from .independent_admin_permissions import SPECIAL
from .independent_delegation import _access, _denied, _conflict, _revision
from .independent_support_lifecycle import _error
from .client_access import AccessError
from .ig_supabase import sb_rpc


async def _state(cid:str,actor:str,target:str):
    if not cid or not actor or not target or actor==target:
        raise _denied()
    try:
        s=await sb_rpc("read_independent_support_permission_state",{"p_client_id":cid,"p_actor_id":actor,"p_target_id":target})
    except Exception as exc:
        raise _error(exc) from None
    if not isinstance(s,dict) or s.get("client_id")!=cid or s.get("actor_internal") is not True or s.get("target_internal") is not False or type(s.get("membership_guard_enabled")) is not bool or not isinstance(s.get("membership_marker"),dict):
        raise _denied()
    contract,row=s.get("contract"),s.get("target")
    if not isinstance(contract,dict) or contract.get("operation_mode")!="independent" or type(contract.get("version")) is not int or contract["version"]<1 or not isinstance(contract.get("module_keys"),list):
        raise _denied()
    if not isinstance(row,dict) or row.get("user_id")!=target or row.get("status")!="active":
        raise _denied()
    try:
        current,full=_access(row)
        eligible=set(eligible_codes(contract["module_keys"]))
        if full and row.get("permission_preset")=="administrador" and row.get("access_total") is True:
            current={c for c,v in row["overrides"].items() if c in SPECIAL and v is True}
            eligible &= SPECIAL
        elif row.get("role")=="viewer" and row.get("access_total") is False:
            if row["overrides"].get(ta.REPORT_GENERATE) is True:
                current.add(ta.REPORT_GENERATE)
        else:
            raise _denied()
    except (ValueError,TypeError,KeyError):
        raise _denied() from None
    return s,current,eligible,full


async def read(cid:str,actor:str,target:str)->dict:
    s,current,eligible,full=await _state(cid,actor,target)
    return {"client_id":cid,"user_id":target,"revision":_revision(s),"codes":sorted(current),
            "eligible_codes":sorted(eligible),"editable_codes":sorted(eligible),"full_admin":True,
            "requires_admin_cleanup":False,"admin_special":full}


async def save(cid:str,actor:str,target:str,revision:str,codes:list[str])->dict:
    s,current,eligible,full=await _state(cid,actor,target)
    if _revision(s)!=revision:
        raise _conflict()
    wanted=set(codes)
    if len(wanted)!=len(codes) or not wanted<=eligible:
        raise _denied()
    if full:
        if "social_media.edit" in wanted and "social_media.view" not in wanted:
            raise _denied()
    else:
        try:
            plan_delegation(modules=s["contract"]["module_keys"],actor_codes=ta.ALL_CODES,actor_full_admin=True,current_codes=current,requested_codes=wanted)
            resolved=ta.resolve_codes(status="active",preset="personalizado",view_all=False,access_total=False,overrides=[(c,True) for c in wanted])
            if resolved!=wanted:
                raise PermissionError("implicit_permission")
        except (PermissionError,ValueError):
            raise _denied() from None
    try:
        result=await sb_rpc("save_independent_support_permissions",{"p_client_id":cid,"p_actor_id":actor,"p_target_id":target,"p_expected_state":s,"p_codes":sorted(wanted)})
    except Exception as exc:
        raise _error(exc) from None
    finally:
        ta.invalidate(cid,target)
    if not isinstance(result,dict) or result.get("client_id")!=cid or result.get("user_id")!=target or result.get("admin_special") is not full or not isinstance(result.get("codes"),list) or sorted(result["codes"])!=sorted(wanted):
        raise AccessError("SUPPORT_PERMISSIONS_UNCONFIRMED","Não foi possível confirmar a gravação. Atualize a lista.",status_code=503)
    return {"ok":True,"user_id":target,"codes":sorted(wanted)}
