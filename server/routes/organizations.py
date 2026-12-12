"""Dormant organization administration API. Not an operational tenant resolver."""
from __future__ import annotations

import hashlib
import os
import secrets
from datetime import date
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from services.auth import get_user_from_bearer
from services.ig_supabase import sb_rpc, mcp_safe_errors
from services.organization_scenario_advice import AdviceRequest
from services.private_scenario import Turn as ScenarioTurn
from services.organization_operations import OperationalChange as OperationConfigChange, OperationalSnapshot

class OrganizationRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            try:
                response = await handler(request)
            except RequestValidationError:
                # Never echo invitation secrets or identity fields in validation errors.
                raise HTTPException(422, "Confira os dados enviados.", headers={"Cache-Control": "no-store"}) from None
            except HTTPException as exc:
                if request.url.path.endswith(("/finance", "/scenario-advice", "/scenario-session", "/scenario-chat", "/management-access")):
                    exc.headers = {**(exc.headers or {}), "Cache-Control": "no-store"}
                raise
            except Exception:
                # Unexpected finance exceptions may contain salary data in their
                # messages, traceback locals or request context. Do not forward
                # them to the general traceback/Sentry handler.
                if request.url.path.endswith(("/finance", "/scenario-advice", "/scenario-session", "/scenario-chat", "/management-access")):
                    print("[organizations][finance] unexpected_failure")
                    raise HTTPException(503, "Dados financeiros indisponíveis. Consulte novamente.", headers={"Cache-Control": "no-store"}) from None
                raise
            response.headers["Cache-Control"] = "no-store"
            return response

        return handle


router = APIRouter(prefix="/api/organizations", tags=["organizations"], route_class=OrganizationRoute)
# Deliberately no wildcard, global enable switch or fallback to X-Client-Id.
PILOT_ENV = "ORGANIZATION_ADMIN_PILOT_IDS"


class MemberChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_version: int = Field(ge=0, le=9007199254740991)
    role: Literal["organization_admin", "organization_manager", "organization_member"]
    status: Literal["active", "inactive"]


class ClientChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_version: int = Field(ge=0, le=9007199254740991)
    status: Literal["active", "inactive"]


def _operational_ids() -> set[str]:
    from services.organization_provisioning import OPERATIONAL_ENV, _uuid_set
    return _uuid_set(OPERATIONAL_ENV)


def _pilot_ids() -> set[str]:
    allowed = set()
    for value in os.getenv(PILOT_ENV, "").split(","):
        try:
            allowed.add(str(UUID(value.strip())))
        except ValueError:
            continue
    return allowed


async def _management_gate(organization_id: UUID, actor: str) -> dict:
    return await _call("organization_pilot_gate", {"p_org": str(organization_id), "p_actor": actor})


async def pilot_actor(organization_id: UUID, request: Request, authorization: str | None = Header(default=None)) -> str:
    if str(organization_id) not in _pilot_ids():
        raise HTTPException(404, "Recurso indisponível.")
    actor = await _verified_actor(authorization)
    gate = await _management_gate(organization_id, actor)
    if gate.get("allowed") is not True or type(gate.get("explicit")) is not bool:
        raise HTTPException(403, "Acesso não autorizado.")
    if gate["explicit"]:
        # Internal agency overview is distinct from delegated operational
        # administration. No legacy mutation, invitations or provisioning.
        suffix = request.url.path.rsplit("/", 1)[-1]
        permitted = request.method == "GET" and suffix in {"overview", "dashboard", "executive"}
        permitted = permitted or (request.method == "GET" and suffix == "roster" and gate.get("role") == "organization_admin")
        permitted = permitted or (request.method in {"GET", "PATCH"} and suffix == "operation-config" and gate.get("role") == "organization_admin")
        permitted = permitted or (request.method in {"POST", "PATCH"} and suffix == "management-access" and gate.get("role") == "organization_admin")
        if not permitted or gate.get("role") not in {"organization_admin", "organization_manager"}:
            raise HTTPException(403, "Acesso não autorizado.")
    return actor


async def _verified_actor(authorization: str | None) -> str:
    # Fresh, verified identity; never require_user_id's development fallback.
    try:
        user = await get_user_from_bearer(authorization)
    except Exception:
        raise HTTPException(503, "Não foi possível validar o acesso.") from None
    if not user:
        raise HTTPException(401, "Autenticação obrigatória.")
    try:
        return str(UUID(user["id"]))
    except (KeyError, ValueError, TypeError):
        raise HTTPException(401, "Autenticação obrigatória.") from None


async def _call(function: str, args: dict) -> dict:
    privacy = mcp_safe_errors.set(True)
    try:
        return await _call_private(function, args)
    finally:
        mcp_safe_errors.reset(privacy)


async def _call_private(function: str, args: dict) -> dict:
    try:
        result = await sb_rpc(function, args)
    except httpx.HTTPStatusError as exc:
        try:
            code = exc.response.json().get("code")
        except (ValueError, AttributeError):
            code = None
        if code == "42501":
            raise HTTPException(403, "Acesso não autorizado.") from None
        if code in ("40001", "55P03", "23505", "23503"):
            raise HTTPException(409, "Estado alterado ou vínculo indisponível. Atualize o Cadastro.") from None
        if code == "22023":
            raise HTTPException(422, "Alteração inválida.") from None
        raise HTTPException(503, "Operação organizacional indisponível.") from None
    except Exception:
        raise HTTPException(503, "Operação não confirmada. Consulte o Cadastro antes de repetir.") from None
    if not isinstance(result, dict):
        raise HTTPException(503, "Operação organizacional não confirmada.")
    return result


@router.get("/mine")
async def my_management_contexts(authorization: str | None = Header(default=None)):
    allowed = sorted(_pilot_ids())
    if not allowed:
        return {"organizations": []}
    actor = await _verified_actor(authorization)
    result = await _call("list_organization_management_contexts", {
        "p_actor_id": actor, "p_allowed_ids": allowed,
    })
    rows = result.get("organizations")
    if not isinstance(rows, list) or any(
        not isinstance(row, dict) or row.get("organization_id") not in allowed
        or row.get("role") not in {"platform_admin","organization_admin","organization_manager"}
        or not isinstance(row.get("name"), str)
        for row in rows
    ):
        raise HTTPException(503, "Organizações indisponíveis.")
    return {"organizations": [{"organization_id": row["organization_id"], "name": row["name"], "role": row["role"]} for row in rows]}


class FirstAccessChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)
    new_password_confirmation: str = Field(min_length=8, max_length=200)


def _access_error(exc) -> HTTPException:
    # Stable, sanitized messages only; never echo credentials.
    return HTTPException(exc.status_code, exc.message)


@router.get("/first-access")
async def first_access_state(authorization: str | None = Header(default=None)):
    allowed = sorted(_pilot_ids())
    if not allowed:
        return {"pending": False}
    actor = await _verified_actor(authorization)
    state = await _call("read_organization_first_access", {"p_actor": actor, "p_allowed_orgs": allowed})
    if state.get("pending") is not True:
        return {"pending": False}
    return {"pending": True, "organization_name": state.get("organization_name"), "login": state.get("login"),
            "first_access": state.get("first_access")}


@router.post("/first-access")
async def complete_first_access(body: FirstAccessChange, authorization: str | None = Header(default=None)):
    from services.client_access import AccessError
    from services.organization_provisioning import complete_first_access as complete

    allowed = sorted(_pilot_ids())
    if not allowed:
        raise HTTPException(404, "Recurso indisponível.")
    try:
        user = await get_user_from_bearer(authorization)
    except Exception:
        raise HTTPException(503, "Não foi possível validar o acesso.") from None
    if not user:
        raise HTTPException(401, "Autenticação obrigatória.")
    try:
        return await complete(call=_call, user=user, authorization=authorization,
                              current_password=body.current_password, new_password=body.new_password,
                              confirmation=body.new_password_confirmation, allowed_orgs=allowed)
    except AccessError as exc:
        raise _access_error(exc) from None


@router.get("/invitations/mine")
async def my_invitations(authorization: str | None = Header(default=None)):
    allowed = sorted(_pilot_ids())
    if not allowed:
        return {"invitations": []}
    actor = await _verified_actor(authorization)
    result = await _call("list_my_organization_invitations", {"p_actor": actor, "p_allowed_orgs": allowed})
    rows = result.get("invitations")
    if not isinstance(rows, list) or any(not isinstance(r, dict) or r.get("organization_id") not in allowed for r in rows):
        raise HTTPException(503, "Convites indisponíveis.")
    return {"invitations": [{k: r.get(k) for k in ("invitation_id", "organization_id", "organization_name", "expires_at")} for r in rows]}


@router.get("/{organization_id}/overview")
async def overview(organization_id: UUID, actor: str = Depends(pilot_actor)):
    return await _call("read_organization_overview_scope", {
        "p_organization_id": str(organization_id), "p_actor_id": actor,
    })


@router.get("/{organization_id}/dashboard")
async def dashboard(organization_id: UUID, month: date, actor: str = Depends(pilot_actor)):
    if month.day != 1 or not 2000 <= month.year <= 2100:
        raise HTTPException(422, "Período inválido.")
    result = await _call("read_organization_dashboard", {
        "p_organization_id": str(organization_id), "p_actor_id": actor, "p_month": month.isoformat(),
    })
    if result.get("organization_id") != str(organization_id) or result.get("month") != month.strftime("%Y-%m"):
        raise HTTPException(503, "Dashboard indisponível.")
    return result


@router.get("/{organization_id}/executive")
async def executive(organization_id: UUID, month: date, actor: str = Depends(pilot_actor)):
    if month.day != 1 or not 2000 <= month.year <= 2100:
        raise HTTPException(422, "Período inválido.")
    result = await _call("read_organization_executive", {
        "p_organization_id": str(organization_id), "p_actor_id": actor, "p_month": month.isoformat(),
        "p_include_media": False,
    })
    if result.get("organization_id") != str(organization_id) or result.get("month") != month.strftime("%Y-%m"):
        raise HTTPException(503, "Dashboard indisponível.")
    from services.rede_shopping_executive import scenario
    result = scenario(result, month)
    if result.get("demo_finance") is not None:
        result["scenario_advice_available"] = _scenario_advice_allowed(str(organization_id), actor)
    from services.private_scenario import enabled
    if enabled(str(organization_id)):
        gate=await _management_gate(organization_id,actor)
        result["private_scenario_available"]=gate.get("allowed") is True and gate.get("role") in {"organization_admin","platform_admin"}
    return result


def _scenario_advice_allowed(org: str, actor: str) -> bool:
    from services.rede_shopping_executive import ORGANIZATION_ID
    from services.organization_provisioning import _uuid_set
    return org == ORGANIZATION_ID and actor in _uuid_set("ORGANIZATION_SCENARIO_AI_DEMO_ACTOR_IDS")


@router.post("/{organization_id}/scenario-advice")
async def scenario_advice(organization_id: UUID, month: date, body: AdviceRequest, actor: str = Depends(pilot_actor)):
    from services.rede_shopping_executive import scenario
    from services.organization_scenario_advice import prepare, advise
    if not _scenario_advice_allowed(str(organization_id), actor):
        raise HTTPException(404, "Recurso indisponível.")
    if month.day != 1 or not 2000 <= month.year <= 2100:
        raise HTTPException(422, "Período inválido.")
    result = await _call("read_organization_executive", {
        "p_organization_id": str(organization_id), "p_actor_id": actor, "p_month": month.isoformat(),
        "p_include_media": False,
    })
    # Never accept a browser-supplied reference, real portfolio or injected
    # demo_finance key from the RPC. Regenerate after exact scope validation.
    result.pop("demo_finance", None)
    result = scenario(result, month)
    if "demo_finance" not in result:
        raise HTTPException(403, "Acesso não autorizado.")
    try:
        payload = prepare(result["demo_finance"], body)
    except (ValueError, KeyError, TypeError):
        raise HTTPException(422, "Revise as premissas do cenário.") from None
    try:
        answer = await advise(payload)
    except Exception as exc:
        if getattr(exc, "code", None) == "AI_RATE_LIMIT":
            raise HTTPException(429, "Limite de consultas atingido. Tente novamente mais tarde.") from None
        raise HTTPException(503, "Consulta à IA indisponível.") from None
    return {"organization_id": str(organization_id), "month": month.strftime("%Y-%m"),
            "advice": answer.model_dump()}


async def private_scenario_actor(organization_id: UUID, authorization: str | None = Header(default=None)):
    from services.private_scenario import enabled, MUGO
    org=str(organization_id)
    if org not in _pilot_ids() or not enabled(org):
        raise HTTPException(404,"Recurso indisponível.")
    actor=await _verified_actor(authorization)
    gate=await _management_gate(organization_id,actor)
    if gate.get("allowed") is not True or gate.get("role") not in {"organization_admin","platform_admin"} or (org==MUGO and (gate.get("explicit") is not True or gate.get("role")!="organization_admin")):
        raise HTTPException(403,"Acesso não autorizado.")
    return actor


async def _scenario_reference(organization_id: UUID, month: date, actor: str):
    from services.private_scenario import context, BILLING, DEMO
    from services.rede_shopping_executive import scenario
    org=str(organization_id)
    if month.day!=1 or not 2000<=month.year<=2100:
        raise HTTPException(422,"Período inválido.")
    args={"p_organization_id":org,"p_actor_id":actor,"p_month":month.isoformat()}
    facts=await _call("read_organization_executive",{**args,"p_include_media":False})
    if facts.get("organization_id")!=org or facts.get("month")!=month.strftime("%Y-%m"):
        raise HTTPException(503,"Referência indisponível.")
    if BILLING[org] not in {c.get("client_id") for c in facts.get("clients",[]) if c.get("status")=="active"}:
        raise HTTPException(403,"Conta de referência indisponível.")
    config=None if org==DEMO else await _call("read_organization_operation_config",args)
    if config is not None and (config.get("organization_id")!=org or config.get("month")!=month.isoformat()):
        raise HTTPException(503,"Referência indisponível.")
    return context(org,month,scenario(facts,month) if org==DEMO else facts,config)


@router.get("/{organization_id}/scenario-session")
async def private_scenario_session(organization_id: UUID, month: date, actor: str=Depends(private_scenario_actor)):
    from services.private_scenario import settings
    reference=await _scenario_reference(organization_id,month,actor)
    return {"organization_id":str(organization_id),"month":month.strftime("%Y-%m"),
            "reference":reference,"ai":await settings(str(organization_id))}


@router.post("/{organization_id}/scenario-chat")
async def private_scenario_chat(organization_id: UUID, month: date, body: ScenarioTurn, actor: str=Depends(private_scenario_actor)):
    from services.private_scenario import converse, settings
    from services.ig_supabase import mcp_safe_errors
    privacy=mcp_safe_errors.set(True)
    try:
        reference=await _scenario_reference(organization_id,month,actor)
        if not (await settings(str(organization_id)))["available"]:
            raise HTTPException(409,"Configure a API própria na empresa de referência.")
        try:
            answer=await converse(str(organization_id),reference,body)
        except Exception as exc:
            if getattr(exc,"code",None)=="AI_RATE_LIMIT":
                raise HTTPException(429,"Limite de consultas atingido.") from None
            raise HTTPException(503,"Não foi possível consultar a IA. Revise a configuração e tente novamente.") from None
        return {"organization_id":str(organization_id),"month":month.strftime("%Y-%m"),"answer":answer.model_dump()}
    finally:
        mcp_safe_errors.reset(privacy)


@router.get("/{organization_id}/finance")
@router.patch("/{organization_id}/finance")
async def retired_finance(organization_id: UUID):
    # Old browser tabs and direct calls cannot submit a financial snapshot.
    raise HTTPException(410, "Cadastro financeiro desativado.")


@router.get("/{organization_id}/operation-config")
async def read_operation_config(organization_id: UUID, month: date, actor: str = Depends(pilot_actor)):
    if month.day != 1 or not 2000 <= month.year <= 2100:
        raise HTTPException(422, "Período inválido.")
    result = await _call("read_organization_operation_config", {
        "p_organization_id": str(organization_id), "p_actor_id": actor, "p_month": month.isoformat(),
    })
    try:
        if result["organization_id"] != str(organization_id) or result["month"] != month.isoformat():
            raise ValueError()
        snapshot = OperationalSnapshot.model_validate(result["snapshot"])
        return {"organization_id": str(organization_id), "month": month.isoformat(),
                "version": result["version"], "scope_token": result["scope_token"],
                "scope_changed": result["scope_changed"], "snapshot": snapshot.model_dump(),
                "workers": [{"user_id": w["user_id"], "name": w["name"]} for w in result["workers"]],
                "companies": [{"client_id": c["client_id"], "name": c["name"]} for c in result["companies"]]}
    except (ValidationError, ValueError, TypeError, KeyError):
        raise HTTPException(503, "Cadastro operacional indisponível.") from None


@router.patch("/{organization_id}/operation-config")
async def save_operation_config(organization_id: UUID, month: date, change: OperationConfigChange, actor: str = Depends(pilot_actor)):
    if month.day != 1 or not 2000 <= month.year <= 2100:
        raise HTTPException(422, "Período inválido.")
    result = await _call("save_organization_operation_config", {
        "p_organization_id": str(organization_id), "p_actor_id": actor, "p_month": month.isoformat(),
        "p_expected_version": change.expected_version, "p_scope_token": change.scope_token,
        "p_snapshot": change.snapshot.model_dump(),
    })
    if result.get("organization_id") != str(organization_id) or result.get("month") != month.isoformat() or result.get("version") != change.expected_version+1:
        raise HTTPException(503, "Gravação não confirmada.")
    return {"organization_id": str(organization_id), "month": month.isoformat(), "version": result["version"]}


class ManagementGrant(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    email: str = Field(min_length=3, max_length=254)


class ManagementRevoke(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    user_id: str = Field(pattern=r"^[a-f0-9-]{36}$")
    expected_version: int = Field(ge=1, le=9007199254740991)


@router.post("/{organization_id}/management-access")
async def grant_management_view(organization_id: UUID, body: ManagementGrant, actor: str = Depends(pilot_actor)):
    return await _call("set_organization_management_view", {
        "p_org": str(organization_id), "p_actor": actor, "p_email": body.email,
        "p_target": None, "p_version": None, "p_grant": True,
    })


@router.patch("/{organization_id}/management-access")
async def revoke_management_view(organization_id: UUID, body: ManagementRevoke, actor: str = Depends(pilot_actor)):
    try:
        target = str(UUID(body.user_id))
    except ValueError:
        raise HTTPException(422, "Confira os dados enviados.") from None
    return await _call("set_organization_management_view", {
        "p_org": str(organization_id), "p_actor": actor, "p_email": None,
        "p_target": target, "p_version": body.expected_version, "p_grant": False,
    })


@router.get("/{organization_id}/roster")
async def roster(organization_id: UUID, actor: str = Depends(pilot_actor)):
    return await _call("read_organization_roster", {
        "p_org": str(organization_id), "p_actor_id": actor,
    })


@router.patch("/{organization_id}/members/{user_id}")
async def change_member(organization_id: UUID, user_id: UUID, body: MemberChange,
                        actor: str = Depends(pilot_actor)):
    return await _call("change_organization_member", {
        "p_org": str(organization_id), "p_actor_id": actor, "p_target_id": str(user_id),
        "p_expected_version": body.expected_version, "p_role": body.role, "p_status": body.status,
    })


@router.patch("/{organization_id}/clients/{client_id}")
async def change_client(organization_id: UUID, client_id: str, body: ClientChange,
                        actor: str = Depends(pilot_actor)):
    return await _call("change_organization_client", {
        "p_org": str(organization_id), "p_actor_id": actor, "p_client_id": client_id,
        "p_expected_version": body.expected_version, "p_status": body.status,
    })


class InvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class InvitationAccept(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    token: str = Field(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]{43}$")


@router.post("/{organization_id}/invitations", status_code=201)
async def create_invitation(organization_id: UUID, body: InvitationCreate,
                            actor: str = Depends(pilot_actor)):
    token = secrets.token_urlsafe(32)
    result = await _call("create_organization_invitation", {
        "p_org": str(organization_id), "p_actor_id": actor,
        "p_email": body.email.strip().lower(),
        "p_token_hash": hashlib.sha256(token.encode("ascii")).hexdigest(),
    })
    # Return only the one-time secret. Never persist, log or place it in a URL.
    return {**result, "token": token}


@router.post("/{organization_id}/invitations/{invitation_id}/accept")
async def accept_invitation(organization_id: UUID, invitation_id: UUID, body: InvitationAccept,
                            actor: str = Depends(pilot_actor)):
    return await _call("accept_organization_invitation", {
        "p_org": str(organization_id), "p_actor_id": actor,
        "p_invitation_id": str(invitation_id),
        "p_token_hash": hashlib.sha256(body.token.encode("ascii")).hexdigest(),
    })


@router.delete("/{organization_id}/invitations/{invitation_id}")
async def revoke_invitation(organization_id: UUID, invitation_id: UUID,
                            actor: str = Depends(pilot_actor)):
    return await _call("revoke_organization_invitation", {
        "p_org": str(organization_id), "p_actor_id": actor,
        "p_invitation_id": str(invitation_id),
    })


@router.get("/{organization_id}/members/{user_id}/operational-state")
async def operational_state(organization_id: UUID, user_id: UUID,
                            actor: str = Depends(pilot_actor)):
    # This is a classification for the existing Cadastro, not a permission
    # evaluator or a new way to access an operational tenant.
    from services.organization_provisioning import editable_codes
    from services.team_access import catalog_payload
    from services.member_departments import DEPARTMENTS

    result = await _call("read_organization_operational_state", {
        "p_org": str(organization_id), "p_actor_id": actor,
        "p_target_id": str(user_id),
    })
    if result.get("organization_id") != str(organization_id) or result.get("user_id") != str(user_id) or not isinstance(result.get("clients"), list):
        raise HTTPException(503, "Cadastro indisponível.")
    catalog = catalog_payload()
    clients = []
    for original in result["clients"]:
        if not isinstance(original, dict) or not isinstance(original.get("client_id"), str):
            raise HTTPException(503, "Cadastro indisponível.")
        codes = editable_codes(str(organization_id), original) if (
            actor != str(user_id) and original.get("state") in {"unassigned", "organization_managed"}) else set()
        row = dict(original)
        row.pop("contract_modules", None)
        writer_enabled = str(organization_id) in _operational_ids()
        scoped = writer_enabled and actor != str(user_id) and row.get("operation_mode") == "independent" and row.get("membership_guard_enabled") is True
        row["editable_permissions"] = [
            {"code": p["code"], "module": p["module"], "label": p["label"]}
            for p in catalog["permissions"] if p["code"] in codes
        ]
        row["department_options"] = list(DEPARTMENTS) if codes else []
        row["can_revoke"] = bool(scoped and row.get("access_origin") == "organization" and row.get("organization_link_id"))
        clients.append(row)
    return {**result, "clients": clients}


class OperationalChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["grant", "edit", "revoke"]
    expected_member_version: int | None = Field(default=None, ge=1, le=9007199254740991)
    expected_association_version: int | None = Field(default=None, ge=1, le=9007199254740991)
    expected_contract_version: int | None = Field(default=None, ge=1, le=9007199254740991)
    expected_link: str | None = Field(default=None, max_length=36)
    codes: list[str] | None = Field(default=None, max_length=40)
    expected_codes: list[str] | None = Field(default=None, max_length=40)
    departments: list[str] | None = Field(default=None, max_length=11)
    expected_departments: list[str] | None = Field(default=None, max_length=11)


@router.patch("/{organization_id}/members/{user_id}/companies/{client_id}/access")
async def change_operational_access(organization_id: UUID, user_id: UUID, client_id: str,
                                    body: OperationalChange, actor: str = Depends(pilot_actor)):
    from services.commercial_access import pilot_selected
    from services.team_access import invalidate

    # Explicit secondary allowlist; the organization pilot alone cannot grant
    # operational access. Keep both allowlists empty before full homologation.
    selected = {value.strip() for value in os.getenv("ORGANIZATION_OPERATIONAL_PILOT_IDS", "").split(",")}
    if str(organization_id) not in selected:
        raise HTTPException(404, "Recurso indisponível.")
    try:
        link = str(UUID(body.expected_link)) if body.expected_link is not None else None
    except (ValueError, TypeError):
        raise HTTPException(422, "Confira o vínculo informado.") from None
    if (body.departments is None) != (body.expected_departments is None):
        raise HTTPException(422, "Atualize as áreas antes de salvar.")
    if body.action == "revoke":
        if link is None or body.codes is not None or body.expected_codes is not None or body.departments is not None:
            raise HTTPException(422, "Revogação inválida.")
    else:
        if not pilot_selected(client_id):
            raise HTTPException(403, "Empresa ainda não habilitada para concessão operacional.")
        if (body.expected_member_version is None or body.expected_association_version is None
                or body.expected_contract_version is None or not body.codes
                or (body.action == "grant" and (link is not None or body.expected_codes is not None))
                or (body.action == "edit" and (link is None or not body.expected_codes))):
            raise HTTPException(422, "Atualize o Cadastro antes de alterar os acessos.")
    try:
        return await _call("change_organization_operational_access", {
            "p_org": str(organization_id), "p_actor": actor, "p_target": str(user_id),
            "p_client": client_id, "p_member_version": body.expected_member_version,
            "p_client_version": body.expected_association_version,
            "p_contract_version": body.expected_contract_version,
            "p_expected_link": link, "p_codes": body.codes, "p_expected_codes": body.expected_codes,
            **({"p_departments":body.departments,"p_expected_departments":body.expected_departments} if body.departments is not None else {}),
        })
    finally:
        invalidate(client_id, str(user_id))


class PlannedAccess(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    client_id: str = Field(min_length=1, max_length=120)
    codes: list[str] = Field(min_length=1, max_length=40)
    departments: list[str] = Field(default_factory=list, max_length=11)


class MemberCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request_id: str = Field(pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
    name: str = Field(min_length=1, max_length=120)
    login: str = Field(min_length=3, max_length=14)
    password: str = Field(min_length=8, max_length=200)
    password_confirmation: str = Field(min_length=8, max_length=200)
    companies: list[PlannedAccess] = Field(default_factory=list, max_length=50)
    waive_first_access: bool = False


@router.get("/{organization_id}/provisioning-options")
async def provisioning_options(organization_id: UUID, actor: str = Depends(pilot_actor)):
    from services.organization_provisioning import editable_codes
    from services.team_access import catalog_payload
    from services.member_departments import DEPARTMENTS
    from services.organization_provisioning import waiver_allowed

    result = await _call("read_organization_provisioning_options", {"p_org": str(organization_id), "p_actor_id": actor})
    if result.get("organization_id") != str(organization_id) or not isinstance(result.get("clients"), list):
        raise HTTPException(503, "Cadastro indisponível.")
    catalog = catalog_payload()
    clients = []
    for row in result["clients"]:
        if not isinstance(row, dict) or not isinstance(row.get("client_id"), str):
            raise HTTPException(503, "Cadastro indisponível.")
        codes = editable_codes(str(organization_id), row)
        clients.append({"client_id": row["client_id"], "name": row.get("name"),
                        "editable_permissions": [{"code": p["code"], "module": p["module"], "label": p["label"]}
                                                 for p in catalog["permissions"] if p["code"] in codes],
                        "department_options": list(DEPARTMENTS) if codes else []})
    return {"organization_id": str(organization_id), "clients": clients,
            "waiver_available": waiver_allowed(str(organization_id))}


@router.post("/{organization_id}/members", status_code=201)
async def create_member(organization_id: UUID, body: MemberCreate, actor: str = Depends(pilot_actor)):
    from services.client_access import AccessError
    from services.organization_provisioning import create_member as create

    clients = [item.client_id for item in body.companies]
    if len(set(clients)) != len(clients):
        raise HTTPException(422, "Confira as empresas informadas.")
    try:
        return await create(call=_call, organization_id=str(organization_id), actor_id=actor,
                            request_id=str(UUID(body.request_id)), name=body.name, alias=body.login,
                            password=body.password, confirmation=body.password_confirmation,
                            planned=[item.model_dump() for item in body.companies],
                            waive=body.waive_first_access, allowed_orgs=sorted(_pilot_ids()))
    except AccessError as exc:
        raise _access_error(exc) from None


@router.post("/{organization_id}/provisioning/{request_id}/cancel")
async def cancel_provisioning(organization_id: UUID, request_id: UUID, actor: str = Depends(pilot_actor)):
    return await _call("cancel_organization_provisioning", {
        "p_org": str(organization_id), "p_actor_id": actor, "p_request_id": str(request_id),
    })
