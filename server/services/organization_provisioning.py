"""Direct organization member creation and server-verified first access.

Reuses the existing account services: Supabase Auth owns the identity
(`client_access._create_auth_user` / `_admin_request`) and the internal-login
namespace and alias rule of `independent_member_create`. No second login
system, profile table or permission store.

Guarantees enforced here and again in SQL (migration 000228):

- The reservation (request UUID) precedes Auth creation; a retry with the same
  UUID never creates a second account. An uncertain creation is resumed only
  for the exact reserved login, which Auth keeps unique, and only while the
  account was never used.
- The new account starts without rights: inactive organization membership,
  no company membership. Planned company access is stored as intent and is
  applied at completion by the canonical writer, under current authority.
- First access: the backend verifies the current (temporary) password with
  Auth, sets the new one, revokes every session of the account and only then
  asks the database to activate. A browser flag is never evidence.
- The test-account waiver requires a platform administrator (checked in SQL)
  and an explicit server policy listing the organization.
- Passwords, tokens and session secrets are never logged, audited or returned.
"""
from __future__ import annotations

import os
import secrets
from typing import Any
from uuid import UUID

import httpx

from .client_access import AccessError, _admin_request, _create_auth_user, find_auth_user_by_email, validate_password
from .independent_member_create import ALIAS

LOGIN_DOMAIN = "acesso.mugo.ag"
WAIVER_ENV = "ORGANIZATION_FIRST_ACCESS_WAIVER_IDS"
OPERATIONAL_ENV = "ORGANIZATION_OPERATIONAL_PILOT_IDS"
EXCLUDED_CODES = frozenset({"team.view", "team.edit", "social_report.generate"})


def _uuid_set(env: str) -> set[str]:
    allowed = set()
    for value in os.getenv(env, "").split(","):
        try:
            allowed.add(str(UUID(value.strip())))
        except ValueError:
            continue
    return allowed


def waiver_allowed(organization_id: str) -> bool:
    return organization_id in _uuid_set(WAIVER_ENV)


def operational_clients(organization_id: str, client_ids: list[str]) -> list[str]:
    """Clients for which the server allows organization grants right now."""
    from .commercial_access import pilot_selected

    if organization_id not in _uuid_set(OPERATIONAL_ENV):
        return []
    return sorted({cid for cid in client_ids if isinstance(cid, str) and pilot_selected(cid)})


def editable_codes(organization_id: str, row: dict[str, Any]) -> set[str]:
    """Reviewed codes the server offers for a company (catalog, not authority)."""
    from .commercial_delegation import eligible_codes

    modules = row.get("contract_modules")
    if (row.get("operation_mode") != "independent" or row.get("membership_guard_enabled") is not True
            or not isinstance(modules, list) or not operational_clients(organization_id, [row.get("client_id")])):
        return set()
    try:
        return set(eligible_codes(modules)) - EXCLUDED_CODES
    except (TypeError, ValueError):
        return set()


def _email(login: str) -> str:
    return f"{login}@{LOGIN_DOMAIN}"


def _unconfirmed(request_id: str) -> AccessError:
    return AccessError(
        "MEMBER_CREATE_UNCONFIRMED",
        f"Criação não confirmada. Repita com a mesma referência ({request_id}) para retomar sem criar outra conta.",
        status_code=502,
    )


async def create_member(*, call, organization_id: str, actor_id: str, request_id: str, name: str, alias: str,
                        password: str, confirmation: str, planned: list[dict[str, Any]], waive: bool,
                        allowed_orgs: list[str]) -> dict[str, Any]:
    """`call(function, args)` is the organization RPC transport (sanitized errors)."""
    alias = (alias or "").strip().lower()
    if not ALIAS.fullmatch(alias):
        raise AccessError("MEMBER_ALIAS_INVALID", "Use de 3 a 14 letras minúsculas, números, ponto, hífen ou _.")
    secret = validate_password(password, confirmation)
    display_name = (name or "").strip()[:120]
    if not display_name:
        raise AccessError("MEMBER_NAME_REQUIRED", "Informe o nome do funcionário.")
    if waive and not waiver_allowed(organization_id):
        raise AccessError("MEMBER_WAIVER_NOT_ALLOWED", "Dispensa de primeiro acesso não autorizada para esta organização.", status_code=403)

    reserved = await call("provision_organization_member", {
        "p_org": organization_id, "p_actor_id": actor_id, "p_request_id": request_id,
        "p_login": f"mgi-{alias}-{secrets.token_hex(6)}", "p_target_id": None,
        "p_planned": planned, "p_waive_first_access": waive,
    })
    login = reserved.get("login")
    if reserved.get("request_id") != request_id or not isinstance(login, str) or not login.startswith("mgi-"):
        raise _unconfirmed(request_id)
    status = reserved.get("status")
    if status == "cancelled":
        raise AccessError("MEMBER_CREATE_CANCELLED", "Esta referência foi cancelada. Inicie um novo cadastro.", status_code=409)
    if status == "pending_first_access" and reserved.get("first_access") == "waived_for_test" and reserved.get("user_id"):
        # Replay of a test account whose waiver completion was not confirmed.
        completion = await _complete(call, str(reserved["user_id"]), allowed_orgs, organization_id,
                                     [p.get("client_id") for p in planned or []], "waived_for_test")
        return {"request_id": request_id, "login": login, "user_id": reserved["user_id"], "status": "completed",
                "first_access": "waived_for_test", "account_created": False, "replayed": True,
                "applied": completion.get("applied", []), "skipped": completion.get("skipped", [])}
    if status in {"pending_first_access", "completed"}:
        # Idempotent replay: the account already exists; credentials untouched.
        return {"request_id": request_id, "login": login, "user_id": reserved.get("user_id"), "status": status,
                "first_access": reserved.get("first_access"), "account_created": False, "replayed": True}
    if status != "reserved":
        raise _unconfirmed(request_id)

    email = _email(login)
    recovered = False
    try:
        if reserved.get("new_reservation") is True:
            created = await _create_auth_user(email=email, password=secret, name=display_name)
        else:
            # Retry of an uncertain attempt. Never change an existing account's
            # credentials here: a concurrent retry may already have linked it
            # and the owner may have completed first access after this read.
            created = await find_auth_user_by_email(email)
            if created is None:
                created = await _create_auth_user(email=email, password=secret, name=display_name)
            else:
                if created.get("last_sign_in_at") is not None:
                    raise ValueError("used")
                recovered = True
        target = str(UUID(str(created.get("id"))))
        if str(created.get("email") or "").lower() != email or target == actor_id:
            raise ValueError("identity_mismatch")
    except AccessError as exc:
        if exc.code == "ACCESS_ADMIN_API_NOT_CONFIGURED":
            raise  # Nothing was attempted in Auth.
        print(f"[organization_provisioning] organization_id={organization_id} request_id={request_id} stage=auth status=unconfirmed")
        raise _unconfirmed(request_id) from None
    except Exception:
        print(f"[organization_provisioning] organization_id={organization_id} request_id={request_id} stage=auth status=unconfirmed")
        raise _unconfirmed(request_id) from None

    try:
        linked = await call("provision_organization_member", {
            "p_org": organization_id, "p_actor_id": actor_id, "p_request_id": request_id,
            "p_login": login, "p_target_id": target,
        })
        if linked.get("user_id") != target or linked.get("status") != "pending_first_access":
            raise ValueError("unconfirmed")
    except Exception:
        # Auth and Postgres share no transaction. Never delete the account on an
        # ambiguous failure; the same reference resumes and links it.
        print(f"[organization_provisioning] organization_id={organization_id} request_id={request_id} stage=link status=unconfirmed")
        raise _unconfirmed(request_id) from None

    result = {"request_id": request_id, "login": login, "user_id": target, "status": "pending_first_access",
              "first_access": linked.get("first_access"), "account_created": not recovered, "replayed": recovered}
    if linked.get("first_access") == "waived_for_test":
        completion = await _complete(call, target, allowed_orgs, organization_id,
                                     [p.get("client_id") for p in planned or []], "waived_for_test")
        result.update(status="completed", applied=completion.get("applied", []), skipped=completion.get("skipped", []))
    print(f"[organization_provisioning] organization_id={organization_id} request_id={request_id} status={result['status']}")
    return result


async def _complete(call, target: str, allowed_orgs: list[str], organization_id: str,
                    planned_clients: list[Any], mode: str) -> dict[str, Any]:
    from .team_access import invalidate

    allowed_clients = operational_clients(organization_id, [c for c in planned_clients if isinstance(c, str)])
    try:
        result = await call("complete_organization_first_access", {
            "p_target": target, "p_allowed_orgs": allowed_orgs,
            "p_allowed_clients": allowed_clients, "p_mode": mode,
        })
    finally:
        for client_id in allowed_clients:
            invalidate(client_id, target)
    if result.get("user_id") != target or result.get("status") != "completed":
        raise AccessError("FIRST_ACCESS_UNCONFIRMED", "Conclusão não confirmada.", status_code=502)
    return result


def _auth_config() -> tuple[str, str]:
    base = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    key = (os.getenv("SUPABASE_ANON_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    if not base.startswith("http") or len(key) < 20:
        raise AccessError("ACCESS_ADMIN_API_NOT_CONFIGURED", "Autenticação indisponível.", status_code=503)
    return base, key


async def _verify_password(email: str, password: str, user_id: str) -> str:
    """Returns a fresh access token proving the current password. Never logged."""
    base, key = _auth_config()
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(f"{base}/auth/v1/token", params={"grant_type": "password"},
                                         headers={"apikey": key, "Content-Type": "application/json"},
                                         json={"email": email, "password": password})
    except httpx.HTTPError:
        raise AccessError("FIRST_ACCESS_UNAVAILABLE", "Autenticação indisponível.", status_code=503) from None
    if response.status_code in (400, 401, 422):
        raise AccessError("FIRST_ACCESS_PASSWORD_INVALID", "Senha temporária incorreta.", status_code=403)
    if response.status_code == 429:
        raise AccessError("FIRST_ACCESS_RATE_LIMITED", "Muitas tentativas. Aguarde e tente novamente.", status_code=429)
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    token = payload.get("access_token") if response.status_code == 200 and isinstance(payload, dict) else None
    user = payload.get("user") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not isinstance(user, dict) or user.get("id") != user_id:
        raise AccessError("FIRST_ACCESS_UNAVAILABLE", "Autenticação indisponível.", status_code=503)
    return token


async def _revoke_sessions(token: str) -> None:
    """Global sign-out: revokes every refresh token/session of the account."""
    base, key = _auth_config()
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(f"{base}/auth/v1/logout", params={"scope": "global"},
                                         headers={"apikey": key, "Authorization": f"Bearer {token}"})
    except httpx.HTTPError:
        raise ValueError("logout_unavailable") from None
    if response.status_code in (200, 204):
        return
    try:
        code = response.json().get("error_code")
    except (ValueError, AttributeError):
        code = None
    # Current Auth versions already delete every session when the password is
    # changed; the fresh proof session is then gone as well.
    if response.status_code == 403 and code == "session_not_found":
        return
    raise ValueError("logout_rejected")


async def _session_alive(authorization: str | None) -> bool:
    """True if the caller's original session is still accepted by Auth."""
    base, key = _auth_config()
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(f"{base}/auth/v1/user", headers={"apikey": key, "Authorization": authorization or ""})
    except httpx.HTTPError:
        return True  # Unknown: treat as alive (fail closed).
    # Only an explicit Auth rejection of the session is evidence. Rate
    # limiting, upstream errors, redirects and malformed responses are unknown.
    if response.status_code not in (401, 403):
        return True
    try:
        payload = response.json()
    except ValueError:
        return True
    return not (isinstance(payload, dict) and payload.get("error_code") == "session_not_found")


async def complete_first_access(*, call, user: dict[str, Any], authorization: str | None, current_password: str,
                                new_password: str, confirmation: str, allowed_orgs: list[str]) -> dict[str, Any]:
    from .auth import forget_token

    user_id = str(UUID(str(user.get("id"))))
    state = await call("read_organization_first_access", {"p_actor": user_id, "p_allowed_orgs": allowed_orgs})
    login = state.get("login")
    if state.get("pending") is not True or not isinstance(login, str) or state.get("first_access") != "required":
        raise AccessError("FIRST_ACCESS_NOT_PENDING", "Não há primeiro acesso pendente para esta conta.", status_code=409)
    email = _email(login)
    if str(user.get("email") or "").lower() != email:
        raise AccessError("FIRST_ACCESS_NOT_PENDING", "Não há primeiro acesso pendente para esta conta.", status_code=409)
    secret = validate_password(new_password, confirmation)
    if secret == str(current_password or ""):
        raise AccessError("FIRST_ACCESS_PASSWORD_REUSED", "A nova senha deve ser diferente da senha temporária.")

    proof = await _verify_password(email, str(current_password or ""), user_id)
    await _admin_request("PUT", f"/users/{user_id}", json={"password": secret})
    forget_token(authorization)
    try:
        await _revoke_sessions(proof)
        if await _session_alive(authorization):
            raise ValueError("session_still_valid")
    except ValueError:
        print(f"[organization_first_access] user_id={user_id} stage=revoke status=failed")
        raise AccessError("FIRST_ACCESS_SESSIONS_PENDING",
                          "Senha alterada, mas as sessões anteriores não foram encerradas. Entre com a nova senha para concluir.",
                          status_code=502) from None
    try:
        organization_id = str(state.get("organization_id"))
        planned = await _planned_clients(call, user_id, allowed_orgs)
        result = await _complete(call, user_id, allowed_orgs, organization_id, planned, "password_changed")
    except Exception:
        print(f"[organization_first_access] user_id={user_id} stage=activate status=unconfirmed")
        raise AccessError("FIRST_ACCESS_UNCONFIRMED",
                          "Senha alterada e sessões encerradas. Entre com a nova senha para concluir a liberação.",
                          status_code=502) from None
    print(f"[organization_first_access] user_id={user_id} status=completed")
    return {"status": "completed", "reauthenticate": True,
            "applied": result.get("applied", []), "skipped": result.get("skipped", [])}


async def _planned_clients(call, user_id: str, allowed_orgs: list[str]) -> list[str]:
    from .ig_supabase import sb_select

    rows = await sb_select("organization_provisioning", select="planned_access,organization_id",
                           filters={"target_user_id": f"eq.{user_id}"}, limit=1)
    if not rows or str(rows[0].get("organization_id")) not in allowed_orgs:
        return []
    planned = rows[0].get("planned_access")
    return [item.get("client_id") for item in planned if isinstance(item, dict)] if isinstance(planned, list) else []
