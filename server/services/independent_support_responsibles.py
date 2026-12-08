"""Audited links of already-established internal staff, never creates identities."""
from __future__ import annotations

import httpx
from uuid import UUID
from . import team_access as ta
from .client_access import AccessError, _admin_request, _auth_user_view
from .team_admin import display_login
from .independent_delegation import _denied, _conflict, _revision
from .independent_support_lifecycle import _error as _lifecycle_error
from .ig_supabase import sb_rpc


def _error(exc:Exception)->AccessError:
    detail=exc.response.text if isinstance(exc,httpx.HTTPStatusError) and exc.response is not None else ""
    if "responsible_anchor_required" in detail:
        return AccessError("RESPONSIBLE_ANCHOR_REQUIRED","Este é o último vínculo ativo que identifica a pessoa como equipe Mugô. Revise seu cadastro interno antes de desvincular.",status_code=409)
    return _lifecycle_error(exc)


def _uuid(value):
    try:
        return str(UUID(str(value)))==value
    except (ValueError,TypeError,AttributeError):
        return False


async def search(cid:str,actor:str,query:str)->dict:
    term=query.strip().lower()
    if not cid or not actor:
        raise _denied()
    try:
        state=await sb_rpc("list_independent_support_responsibles",{"p_client_id":cid,"p_actor_id":actor})
    except Exception as exc:
        raise _error(exc) from None
    if not isinstance(state,dict) or state.get("client_id")!=cid or not isinstance(state.get("user_ids"),list) or any(not _uuid(u) or u==actor for u in state["user_ids"]):
        raise _denied()
    eligible=set(state["user_ids"])
    if len(term)<2 or not eligible:
        return {"client_id":cid,"items":[]}
    try:
        payload=await _admin_request("GET","/users",params={"page":1,"per_page":1000})
    except Exception:
        raise AccessError("RESPONSIBLES_UNAVAILABLE","Não foi possível consultar a equipe Mugô.",status_code=503) from None
    listed=payload.get("users") if isinstance(payload,dict) else payload
    if not isinstance(listed,list):
        raise _denied()
    found=[]
    for user in listed:
        if not isinstance(user,dict) or user.get("id") not in eligible:
            continue
        v=_auth_user_view(user)
        if term in (v["name"] or "").lower() or term in (v["email"] or ""):
            found.append({"user_id":v["user_id"],"name":v["name"],"login":display_login(v["email"],None),"team":True})
        if len(found)>=20:
            break
    return {"client_id":cid,"items":found}


async def _state(cid:str,actor:str,target:str)->dict:
    if not cid or not actor or not _uuid(target) or actor==target:
        raise _denied()
    try:
        s=await sb_rpc("read_independent_support_responsible_state",{"p_client_id":cid,"p_actor_id":actor,"p_target_id":target})
    except Exception as exc:
        raise _error(exc) from None
    if not isinstance(s,dict) or s.get("client_id")!=cid or s.get("actor_internal") is not True or s.get("target_internal") is not True or s.get("anchored") is not True or type(s.get("membership_guard_enabled")) is not bool:
        raise _denied()
    contract=s.get("contract")
    if not isinstance(contract,dict) or contract.get("operation_mode")!="independent" or type(contract.get("version")) is not int or contract["version"]<1 or "target" not in s:
        raise _denied()
    row=s["target"]
    if row is not None and (not isinstance(row,dict) or row.get("user_id")!=target or row.get("role")!="account_manager" or not isinstance(s.get("membership_marker"),dict)):
        raise _denied()
    return s


async def read(cid:str,actor:str,target:str)->dict:
    s=await _state(cid,actor,target)
    return {"client_id":cid,"user_id":target,"revision":_revision(s),"linked":s["target"] is not None}


async def change(cid:str,actor:str,target:str,revision:str,action:str)->dict:
    if action not in {"link","unlink"}:
        raise _denied()
    s=await _state(cid,actor,target)
    if _revision(s)!=revision or (s["target"] is None)!=(action=="link"):
        raise _conflict()
    try:
        result=await sb_rpc("change_independent_support_responsible",{"p_client_id":cid,"p_actor_id":actor,"p_target_id":target,"p_expected_state":s,"p_action":action})
    except Exception as exc:
        raise _error(exc) from None
    finally:
        ta.invalidate(cid,target)
    if not isinstance(result,dict) or result.get("client_id")!=cid or result.get("user_id")!=target or result.get("action")!=action or result.get("account_preserved") is not True:
        raise AccessError("RESPONSIBLE_CHANGE_UNCONFIRMED","Não foi possível confirmar a alteração. Atualize a lista.",status_code=503)
    return result
