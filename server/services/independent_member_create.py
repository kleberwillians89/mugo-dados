"""Create a new internal login only; never claim or modify an existing identity."""
from __future__ import annotations

import re
import secrets
from uuid import UUID

from .client_access import AccessError, _create_auth_user, validate_password
from .independent_delegation import _access, _denied
from .commercial_delegation import eligible_codes
from .ig_supabase import sb_rpc
from .team_access import invalidate

ALIAS = re.compile(r"^[a-z0-9._-]{3,14}$")
RPC = "create_independent_member_link"
SUPPORT_RPC = "create_independent_support_member_link"


async def create(client_id: str, actor_id: str, name: str, alias: str, password: str, *, support: bool = False) -> dict:
    alias = alias.strip().lower()
    if not ALIAS.fullmatch(alias):
        raise AccessError("MEMBER_ALIAS_INVALID","Use de 3 a 14 letras minúsculas, números, ponto, hífen ou _.")
    secret = validate_password(password,password)
    rpc = SUPPORT_RPC if support else RPC
    args = {"p_client_id":client_id,"p_actor_id":actor_id,"p_target_id":None,"p_username":None,"p_expected_state":None}
    try:
        state = await sb_rpc(rpc,args)
    except Exception:
        raise AccessError("MEMBER_CREATE_UNAVAILABLE","Não foi possível verificar a autorização para criar usuários.",status_code=503) from None
    if not isinstance(state,dict) or state.get("client_id")!=client_id or state.get("actor_internal") is not support:
        raise _denied()
    actor,contract=state.get("actor"),state.get("contract")
    if not isinstance(contract,dict) or contract.get("operation_mode")!="independent" or type(contract.get("version")) is not int or contract["version"]<1 or not isinstance(contract.get("module_keys"),list):
        raise _denied()
    if support:
        if state.get("actor_id")!=actor_id or type(state.get("membership_guard_enabled")) is not bool:
            raise _denied()
    else:
        if not isinstance(actor,dict) or actor.get("user_id")!=actor_id:
            raise _denied()
        codes,full=_access(actor)
        if not full or actor.get("access_total") is not True or not {"team.view","team.edit"}<=codes:
            raise _denied()
    try:
        eligible_codes(contract["module_keys"])
    except (TypeError,ValueError):
        raise _denied() from None
    username=f"mgi-{alias}-{secrets.token_hex(6)}"
    email=f"{username}@acesso.mugo.ag"
    # No search, linking, password reset or supplied real email. Reserved
    # namespace cannot match an outstanding invitation (migration 000208).
    try:
        created=await _create_auth_user(email=email,password=secret,name=name.strip()[:120])
        target=str(UUID(str(created.get("id"))))
        if created.get("email")!=email or target==actor_id:
            raise ValueError("identity_mismatch")
    except Exception:
        raise AccessError("MEMBER_CREATE_UNCONFIRMED","Não foi possível confirmar a nova conta. Não repita sem verificar com a administração Mugô.",status_code=502) from None
    try:
        result=await sb_rpc(rpc,{**args,"p_target_id":target,"p_username":username,"p_expected_state":state})
        if not isinstance(result,dict) or result.get("client_id")!=client_id or result.get("user_id")!=target or result.get("login")!=username or result.get("codes")!=[]:
            raise ValueError("membership_unconfirmed")
    except Exception:
        # Auth and Postgres are not one transaction. Do not delete an account
        # on ambiguous failure; the membership may already have committed.
        print(f"[independent_member_create] client_id={client_id} user_id={target} status=membership_unconfirmed")
        raise AccessError("MEMBER_CREATE_UNCONFIRMED","A conta pode ter sido criada. Atualize a lista e solicite revisão à administração Mugô antes de repetir.",status_code=502) from None
    finally:
        invalidate(client_id,target)
    return {"user_id":target,"login":username,"account_created":True,"password_applied":True,"email_confirmed":True}
