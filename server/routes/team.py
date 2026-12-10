"""Usuários da empresa ativa, com permissões por módulo (tela Usuários).

Leitura da lista: ``team.view``; mudanças: ``team.edit`` — os dois checados pela guarda de tenant
(team_access.route_module). Equipe Mugô gerencia qualquer empresa; o admin do cliente, a própria.
"""

from __future__ import annotations

from uuid import UUID
from typing import Annotated, Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from services import team_access as ta
from services import team_admin
from services.client_access import AccessError
from services.tenant import is_agency_user, list_memberships_from_auth, require_agency_admin, require_client_read, require_client_role, require_user_id

class TeamRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            try:
                return await handler(request)
            except RequestValidationError as exc:
                if request.method != "POST" or not (
                    self.path.endswith("/members") or self.path.endswith("/password") or self.path.endswith("/members/independent") or self.path.endswith("/members/support-independent")
                ):
                    raise
                # Validation errors can include the input, including credentials.
                raise HTTPException(422, "Confira os dados de acesso e o tamanho da senha.") from None

        return handle


router = APIRouter(prefix="/api/team", tags=["team"], route_class=TeamRoute)
Password = Annotated[str, StringConstraints(strip_whitespace=False)]
MANAGERS = ("agency_admin", "client_admin")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Permissions(Strict):
    preset: str = Field(min_length=1, max_length=40)
    view_all: bool = False
    access_total: bool = False
    codes: Optional[List[str]] = Field(default=None, max_length=200)


class NewMember(Permissions):
    name: str = Field(default="", max_length=120)
    login: str = Field(min_length=3, max_length=200)
    # Só usada se a conta for NOVA; conta que já existe é vinculada sem tocar na senha.
    password: Optional[Password] = Field(default=None, max_length=200)


class LinkMember(Strict):
    user_id: str = Field(min_length=36, max_length=36)
    preset: Optional[str] = Field(default=None, max_length=40)
    view_all: bool = False
    access_total: bool = False
    codes: Optional[List[str]] = Field(default=None, max_length=200)


class StatusInput(Strict):
    status: str


class DisplayNameInput(Strict):
    name: str = Field(min_length=1, max_length=120)


class PasswordInput(Strict):
    password: Password = Field(min_length=8, max_length=200)


def _fail(exc: AccessError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message})


async def _manager(client_id: Optional[str], authorization: Optional[str], *, legacy_membership_write: bool = False) -> tuple[str, Dict[str, Any]]:
    cid = await require_client_role(client_id, authorization, allowed_roles=MANAGERS)
    if legacy_membership_write:
        from services.legacy_admin_guard import require_legacy_admin_write
        await require_legacy_admin_write(cid)
    uid = await require_user_id(authorization)
    return cid, await team_admin.actor_scope(cid, uid, team=await is_agency_user(authorization, cid))


@router.get("/catalog")
async def team_catalog(authorization: Optional[str] = Header(default=None)):
    await require_user_id(authorization)
    return ta.catalog_payload()


@router.get("/me")
async def team_me(client_id: Optional[str] = Query(default=None),
                  x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                  authorization: Optional[str] = Header(default=None)):
    """O que o próprio usuário pode ver e fazer na empresa ativa (menu e telas usam isto)."""
    cid = await require_client_read(client_id or x_client_id, authorization)
    uid = await require_user_id(authorization)
    if await is_agency_user(authorization, cid):
        return {"client_id": cid, "team": True, "access_total": True, "codes": sorted(ta.ALL_CODES)}
    from services.commercial_access import contract_for
    from services.commercial_delegation import project_codes
    contract = await contract_for(cid)
    if contract:
        try:
            access = await ta._member_access(cid,uid,fresh=True)
        except Exception:
            raise HTTPException(503,"Não foi possível verificar as permissões atuais.") from None
        if not access or access["status"]!="active":
            raise HTTPException(403,"Seu usuário não tem acesso ativo nesta empresa.")
        access={**access,"codes":project_codes(contract["module_keys"],access["codes"])}
    else:
        access = await ta.member_access(cid, uid) or {"access_total": False, "codes": set(), "preset": None}
    return {"client_id": cid, "team": False, "access_total": bool(access["access_total"]),
            "preset": access.get("preset"), "codes": sorted(access["codes"]),
            **({"commercial": {**contract, "reviewed_routes": ["users"]}} if contract else {})}


@router.get("/members")
async def team_members(client_id: Optional[str] = Query(default=None),
                       x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                       authorization: Optional[str] = Header(default=None)):
    cid = await require_client_read(client_id or x_client_id, authorization)
    include_internal = await is_agency_user(authorization, cid)
    try:
        result=await team_admin.list_members(cid, include_internal=include_internal)
        if include_internal:
            memberships = await list_memberships_from_auth(authorization)
            result["can_rename"] = any(row.get("role") == "agency_admin" for row in memberships)
        if not include_internal:
            from services.commercial_access import contract_for
            from services.commercial_delegation import project_codes
            contract=await contract_for(cid)
            if contract:
                result={**result,"items":[{**m,"codes":sorted(project_codes(contract["module_keys"],m["codes"])),"view_all":False} for m in result["items"]]}
        return result
    except AccessError as exc:
        raise _fail(exc) from None


@router.post("/members", status_code=201)
async def team_create(body: NewMember, client_id: Optional[str] = Query(default=None),
                      x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                      authorization: Optional[str] = Header(default=None)):
    cid, actor = await _manager(client_id or x_client_id, authorization, legacy_membership_write=True)
    try:
        return await team_admin.create_member(client_id=cid, actor=actor, name=body.name, login=body.login,
                                              password=body.password, preset=body.preset, view_all=body.view_all,
                                              access_total=body.access_total, codes=body.codes)
    except AccessError as exc:
        raise _fail(exc) from None


@router.get("/linkable")
async def team_linkable(q: str = Query(default="", max_length=80), client_id: Optional[str] = Query(default=None),
                        x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                        authorization: Optional[str] = Header(default=None)):
    """Contas já existentes para vincular a esta empresa (só equipe Mugô)."""
    cid, actor = await _manager(client_id or x_client_id, authorization)
    try:
        return await team_admin.search_linkable(client_id=cid, actor=actor, query=q)
    except AccessError as exc:
        raise _fail(exc) from None


@router.post("/members/link", status_code=201)
async def team_link(body: LinkMember, client_id: Optional[str] = Query(default=None),
                    x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                    authorization: Optional[str] = Header(default=None)):
    """Vincula uma conta existente (sem senha, sem nova conta, sem mexer em papel global)."""
    cid, actor = await _manager(client_id or x_client_id, authorization, legacy_membership_write=True)
    try:
        return await team_admin.link_existing(client_id=cid, actor=actor, user_id=body.user_id, preset=body.preset,
                                              view_all=body.view_all, access_total=body.access_total, codes=body.codes)
    except AccessError as exc:
        raise _fail(exc) from None


@router.patch("/members/{user_id}/display-name")
async def team_rename(user_id: UUID, body: DisplayNameInput,
                      x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                      authorization: Optional[str] = Header(default=None)):
    await require_agency_admin(authorization)
    cid = await require_client_read(x_client_id, authorization)
    try:
        return await team_admin.rename_member(client_id=cid, user_id=str(user_id), name=body.name)
    except AccessError as exc:
        raise _fail(exc) from None


@router.put("/members/{user_id}")
async def team_update(user_id: str, body: Permissions, client_id: Optional[str] = Query(default=None),
                      x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                      authorization: Optional[str] = Header(default=None)):
    cid, actor = await _manager(client_id or x_client_id, authorization, legacy_membership_write=True)
    try:
        return await team_admin.update_permissions(client_id=cid, actor=actor, user_id=user_id, preset=body.preset,
                                                   view_all=body.view_all, access_total=body.access_total, codes=body.codes)
    except AccessError as exc:
        raise _fail(exc) from None


class DelegationInput(Strict):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    codes: List[str] = Field(max_length=100)


async def _delegation_actor(client_id: Optional[str], authorization: Optional[str]) -> tuple[str,str]:
    from services.commercial_access import contract_for
    cid = await require_client_role(client_id, authorization, allowed_roles=MANAGERS)
    if not await contract_for(cid):
        raise HTTPException(403, "Delegação por contrato ainda não está disponível para esta empresa.")
    return cid, await require_user_id(authorization)


@router.get("/members/{user_id}/delegation")
async def team_delegation_read(user_id: str, client_id: Optional[str] = Query(default=None),
                               x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                               authorization: Optional[str] = Header(default=None)):
    from services.independent_delegation import read
    cid, uid = await _delegation_actor(client_id or x_client_id, authorization)
    try:
        return await read(cid, uid, user_id)
    except AccessError as exc:
        raise _fail(exc) from None


@router.put("/members/{user_id}/delegation")
async def team_delegation_save(user_id: str, body: DelegationInput, client_id: Optional[str] = Query(default=None),
                               x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                               authorization: Optional[str] = Header(default=None)):
    from services.independent_delegation import save
    cid, uid = await _delegation_actor(client_id or x_client_id, authorization)
    try:
        return await save(cid, uid, user_id, body.revision, body.codes)
    except AccessError as exc:
        raise _fail(exc) from None


class IndependentNewMember(Strict):
    name: str = Field(default="",max_length=120)
    alias: str = Field(min_length=3,max_length=14)
    password: Password = Field(min_length=8,max_length=200)


@router.post("/members/independent",status_code=201)
async def team_create_independent(body: IndependentNewMember,client_id: Optional[str] = Query(default=None),
                                  x_client_id: Optional[str] = Header(default=None,alias="X-Client-Id"),
                                  authorization: Optional[str] = Header(default=None)):
    from services.independent_member_create import create
    cid,uid=await _delegation_actor(client_id or x_client_id,authorization)
    try:
        return await create(cid,uid,body.name,body.alias,body.password)
    except AccessError as exc:
        raise _fail(exc) from None


class LifecycleInput(Strict):
    action: Literal["deactivate","reactivate","remove"]
    expected_status: Literal["active","inactive"]


@router.post("/members/{user_id}/lifecycle")
async def team_member_lifecycle(user_id: str, body: LifecycleInput, client_id: Optional[str] = Query(default=None),
                                x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                                authorization: Optional[str] = Header(default=None)):
    from services.independent_member_lifecycle import change
    cid, uid = await _delegation_actor(client_id or x_client_id, authorization)
    try:
        return await change(cid,uid,user_id,body.action,body.expected_status)
    except AccessError as exc:
        raise _fail(exc) from None


class LocalAdminInput(Strict):
    action: Literal["promote","demote"]


@router.post("/members/{user_id}/local-admin")
async def team_local_admin(user_id: str, body: LocalAdminInput, client_id: Optional[str] = Query(default=None),
                           x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                           authorization: Optional[str] = Header(default=None)):
    from services.independent_local_admin import change
    cid, uid = await _delegation_actor(client_id or x_client_id, authorization)
    try:
        return await change(cid,uid,user_id,body.action)
    except AccessError as exc:
        raise _fail(exc) from None


@router.get("/members/{user_id}/admin-permissions")
async def team_admin_permissions_read(user_id: str, client_id: Optional[str] = Query(default=None),
                                      x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                                      authorization: Optional[str] = Header(default=None)):
    from services.independent_admin_permissions import read
    cid,uid=await _delegation_actor(client_id or x_client_id,authorization)
    try:
        return await read(cid,uid,user_id)
    except AccessError as exc:
        raise _fail(exc) from None


@router.put("/members/{user_id}/admin-permissions")
async def team_admin_permissions_save(user_id: str, body: DelegationInput, client_id: Optional[str] = Query(default=None),
                                      x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                                      authorization: Optional[str] = Header(default=None)):
    from services.independent_admin_permissions import save
    cid,uid=await _delegation_actor(client_id or x_client_id,authorization)
    try:
        return await save(cid,uid,user_id,body.revision,body.codes)
    except AccessError as exc:
        raise _fail(exc) from None


async def _support_actor(client_id: Optional[str], authorization: Optional[str]) -> tuple[str,str]:
    from services.member_departments import global_department_admin
    if not client_id or not client_id.strip():
        raise HTTPException(400,"Informe a empresa.")
    uid=await require_user_id(authorization)
    if not await global_department_admin(uid):
        raise HTTPException(403,"Acesso exclusivo da administração global Mugô.")
    cid=await require_client_read(client_id,authorization)
    return cid,uid


@router.get("/independent-support")
async def team_support_config(client_id: Optional[str] = Query(default=None),
                              authorization: Optional[str] = Header(default=None)):
    from services.tenant_commercial_config import get_configuration
    from services.member_departments import global_department_admin
    if not client_id or not client_id.strip():
        raise HTTPException(400,"Informe a empresa.")
    cid=await require_client_read(client_id,authorization)
    uid=await require_user_id(authorization)
    if not await is_agency_user(authorization,cid):
        raise HTTPException(403,"Acesso exclusivo da equipe Mugô.")
    try:
        config=await get_configuration(cid)
        if config.get("client_id")!=cid or type(config.get("membership_guard_enabled")) is not bool:
            raise ValueError("invalid_support_config")
        return {"client_id":cid,"independent":config.get("operation_mode")=="independent",
                "guarded":config["membership_guard_enabled"],"can_support":await global_department_admin(uid)}
    except Exception:
        raise HTTPException(503,"Não foi possível verificar a administração da empresa.") from None


@router.post("/members/support-independent",status_code=201)
async def team_support_create(body: IndependentNewMember, client_id: Optional[str] = Query(default=None),
                              authorization: Optional[str] = Header(default=None)):
    from services.independent_member_create import create
    cid,uid=await _support_actor(client_id,authorization)
    try:
        return await create(cid,uid,body.name,body.alias,body.password,support=True)
    except AccessError as exc:
        raise _fail(exc) from None


class SupportRecoveryInput(Strict):
    login: str = Field(min_length=20,max_length=31)
    action: Literal["inspect","recover"]


@router.post("/members/support-recover")
async def team_support_recover(body: SupportRecoveryInput,client_id: Optional[str] = Query(default=None),
                               authorization: Optional[str] = Header(default=None)):
    from services.independent_member_create import recover
    cid,uid=await _support_actor(client_id,authorization)
    try:
        return await recover(cid,uid,body.login,confirm=body.action=="recover")
    except AccessError as exc:
        raise _fail(exc) from None


class SupportAdminInput(Strict):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    action: Literal["promote","demote"]


@router.get("/members/{user_id}/support-admin")
async def team_support_admin_read(user_id: str, client_id: Optional[str] = Query(default=None),
                                  authorization: Optional[str] = Header(default=None)):
    from services.independent_support_admin import read
    cid,uid=await _support_actor(client_id,authorization)
    try:
        return await read(cid,uid,user_id)
    except AccessError as exc:
        raise _fail(exc) from None


@router.post("/members/{user_id}/support-admin")
async def team_support_admin_change(user_id: str, body: SupportAdminInput, client_id: Optional[str] = Query(default=None),
                                    authorization: Optional[str] = Header(default=None)):
    from services.independent_support_admin import change
    cid,uid=await _support_actor(client_id,authorization)
    try:
        return await change(cid,uid,user_id,body.revision,body.action)
    except AccessError as exc:
        raise _fail(exc) from None


@router.get("/members/{user_id}/support-permissions")
async def team_support_permissions_read(user_id: str,client_id: Optional[str] = Query(default=None),
                                        authorization: Optional[str] = Header(default=None)):
    from services.independent_support_permissions import read
    cid,uid=await _support_actor(client_id,authorization)
    try:
        return await read(cid,uid,user_id)
    except AccessError as exc:
        raise _fail(exc) from None


@router.put("/members/{user_id}/support-permissions")
async def team_support_permissions_save(user_id: str,body: DelegationInput,client_id: Optional[str] = Query(default=None),
                                        authorization: Optional[str] = Header(default=None)):
    from services.independent_support_permissions import save
    cid,uid=await _support_actor(client_id,authorization)
    try:
        return await save(cid,uid,user_id,body.revision,body.codes)
    except AccessError as exc:
        raise _fail(exc) from None


@router.get("/support-responsibles")
async def team_support_responsibles(q: str = Query(default="",max_length=80),client_id: Optional[str] = Query(default=None),
                                    authorization: Optional[str] = Header(default=None)):
    from services.independent_support_responsibles import search
    cid,uid=await _support_actor(client_id,authorization)
    try:
        return await search(cid,uid,q)
    except AccessError as exc:
        raise _fail(exc) from None


class SupportResponsibleInput(Strict):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    action: Literal["link","unlink"]


@router.get("/members/{user_id}/support-responsible")
async def team_support_responsible_read(user_id: str,client_id: Optional[str] = Query(default=None),
                                       authorization: Optional[str] = Header(default=None)):
    from services.independent_support_responsibles import read
    cid,uid=await _support_actor(client_id,authorization)
    try:
        return await read(cid,uid,user_id)
    except AccessError as exc:
        raise _fail(exc) from None


@router.post("/members/{user_id}/support-responsible")
async def team_support_responsible_change(user_id: str,body: SupportResponsibleInput,client_id: Optional[str] = Query(default=None),
                                         authorization: Optional[str] = Header(default=None)):
    from services.independent_support_responsibles import change
    cid,uid=await _support_actor(client_id,authorization)
    try:
        return await change(cid,uid,user_id,body.revision,body.action)
    except AccessError as exc:
        raise _fail(exc) from None


class SupportLifecycleInput(Strict):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    action: Literal["deactivate","reactivate","remove"]


@router.get("/members/{user_id}/support-lifecycle")
async def team_support_lifecycle_read(user_id: str,client_id: Optional[str] = Query(default=None),
                                      authorization: Optional[str] = Header(default=None)):
    from services.independent_support_lifecycle import read
    cid,uid=await _support_actor(client_id,authorization)
    try:
        return await read(cid,uid,user_id)
    except AccessError as exc:
        raise _fail(exc) from None


@router.post("/members/{user_id}/support-lifecycle")
async def team_support_lifecycle_change(user_id: str,body: SupportLifecycleInput,client_id: Optional[str] = Query(default=None),
                                        authorization: Optional[str] = Header(default=None)):
    from services.independent_support_lifecycle import change
    cid,uid=await _support_actor(client_id,authorization)
    try:
        return await change(cid,uid,user_id,body.revision,body.action)
    except AccessError as exc:
        raise _fail(exc) from None


class Departments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    departments: List[str] = Field(default_factory=list, max_length=20)


@router.get("/departments")
async def team_departments(client_id: Optional[str] = Query(default=None),
                           x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                           authorization: Optional[str] = Header(default=None)):
    """Áreas de cada integrante desta empresa (para a Nova tarefa e para a tela de Usuários)."""
    from services.member_departments import DEPARTMENTS, departments_of, global_department_admin
    cid = await require_client_read(client_id or x_client_id, authorization)
    uid = await require_user_id(authorization)
    try:
        global_actor = await global_department_admin(uid)
        scoped_manager = False
        if not global_actor:
            access = await ta._member_access(cid, uid, fresh=True)
            if not access or access["status"] != "active" or (access["role"] != "account_manager" and "team.view" not in access["codes"]):
                raise HTTPException(403, "Seu usuário não tem permissão para consultar as áreas.")
            scoped_manager = access["role"] == "account_manager"
        members = (await team_admin.list_members(cid, include_internal=global_actor or scoped_manager)).get("items") or []
        return {"catalog": list(DEPARTMENTS), "by_user": await departments_of(cid, members),
                "can_edit_internal": global_actor}
    except AccessError as exc:
        raise _fail(exc) from None


@router.put("/members/{user_id}/departments")
async def team_set_departments(user_id: str, body: Departments, client_id: Optional[str] = Query(default=None),
                               x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                               authorization: Optional[str] = Header(default=None)):
    """Define as áreas de um integrante desta empresa (só quem administra usuários)."""
    from services.member_departments import set_departments, global_department_admin
    cid, actor = await _manager(client_id or x_client_id, authorization)
    uid = actor["user_id"]
    try:
        global_actor = await global_department_admin(uid)
        scoped_manager = False
        if not global_actor:
            access = await ta._member_access(cid, uid, fresh=True)
            if not access or access["status"] != "active" or (access["role"] != "account_manager" and "team.edit" not in access["codes"]):
                raise HTTPException(403, "Seu usuário não tem permissão para editar as áreas.")
            scoped_manager = access["role"] == "account_manager"
        members = (await team_admin.list_members(cid, include_internal=global_actor or scoped_manager)).get("items") or []
        target = next((m for m in members if str(m.get("user_id")) == user_id), None)
        if not target:
            raise HTTPException(404, "Usuário não encontrado nesta empresa.")
        if target.get("is_global_role") and not global_actor:
            raise HTTPException(403, "As áreas da equipe Mugô só podem ser alteradas por um administrador global.")
        return {"user_id": user_id, "departments": await set_departments(cid, user_id, body.departments, actor_id=uid)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except AccessError as exc:
        raise _fail(exc) from None


@router.post("/members/{user_id}/status")
async def team_status(user_id: str, body: StatusInput, client_id: Optional[str] = Query(default=None),
                      x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                      authorization: Optional[str] = Header(default=None)):
    cid, actor = await _manager(client_id or x_client_id, authorization, legacy_membership_write=True)
    try:
        return await team_admin.set_status(client_id=cid, actor=actor, user_id=user_id, status=body.status)
    except AccessError as exc:
        raise _fail(exc) from None


@router.post("/members/{user_id}/password")
async def team_password(user_id: str, body: PasswordInput, client_id: Optional[str] = Query(default=None),
                        x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                        authorization: Optional[str] = Header(default=None)):
    cid, actor = await _manager(client_id or x_client_id, authorization, legacy_membership_write=True)
    try:
        return await team_admin.reset_password(client_id=cid, actor=actor, user_id=user_id, password=body.password)
    except AccessError as exc:
        raise _fail(exc) from None


@router.delete("/members/{user_id}")
async def team_remove(user_id: str, client_id: Optional[str] = Query(default=None),
                      x_client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
                      authorization: Optional[str] = Header(default=None)):
    cid, actor = await _manager(client_id or x_client_id, authorization, legacy_membership_write=True)
    try:
        return await team_admin.remove_member(client_id=cid, actor=actor, user_id=user_id)
    except AccessError as exc:
        raise _fail(exc) from None
