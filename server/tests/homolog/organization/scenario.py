"""Authenticated multi-company homologation against the disposable stack.

Synthetic organizations A (four companies) and B (one company), synthetic
accounts only, real GoTrue sessions, real PostgREST/RLS and the real backend.
Run after `stack.sh up`. Prints PASS/FAIL per check; never prints secrets.
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
import sys
import time
import uuid

import httpx

API = "http://localhost:58080"
GW = "http://localhost:58000"
ORG_A = "aaaaaaaa-0000-4000-8000-00000000000a"
ORG_B = "bbbbbbbb-0000-4000-8000-00000000000b"
PSQL = ["psql", "-h", "localhost", "-p", "56432", "-U", "postgres", "-d", "postgres", "-X", "-qAt", "-v", "ON_ERROR_STOP=1"]
ENV = {**os.environ, "PGPASSWORD": "homolog"}
PASSWORD = "Homolog#Temp-2026"
results: list[tuple[bool, str]] = []
keys = dict(line.split("=", 1) for line in subprocess.check_output(
    [sys.executable, os.path.join(os.path.dirname(__file__), "keys.py"),
     os.environ.get("HOMOLOG_JWT_SECRET", "homolog-only-secret-0123456789abcdef0123")], text=True).split())
ANON, SERVICE = keys["ANON_KEY"], keys["SERVICE_KEY"]
http = httpx.Client(timeout=30)


def check(ok: bool, label: str, detail: object = "") -> bool:
    results.append((bool(ok), label))
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else f" :: {str(detail)[:300]}"))
    return bool(ok)


def sql(statement: str) -> str:
    return subprocess.check_output(PSQL + ["-c", statement], env=ENV, text=True).strip()


def admin_user(email: str, name: str) -> str:
    r = http.post(f"{GW}/auth/v1/admin/users", headers={"apikey": SERVICE, "Authorization": f"Bearer {SERVICE}"},
                  json={"email": email, "password": PASSWORD, "email_confirm": True, "user_metadata": {"full_name": name}})
    r.raise_for_status()
    return r.json()["id"]


def login(email: str, password: str = PASSWORD) -> str | None:
    r = http.post(f"{GW}/auth/v1/token", params={"grant_type": "password"}, headers={"apikey": ANON},
                  json={"email": email, "password": password})
    return r.json().get("access_token") if r.status_code == 200 else None


def api(method: str, path: str, token: str | None, *, client: str | None = None, body: object = None) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if client:
        headers["X-Client-Id"] = client
    return http.request(method, API + path, headers=headers, json=body)


def rest(method: str, path: str, token: str, body: object = None) -> httpx.Response:
    return http.request(method, f"{GW}/rest/v1{path}", headers={"apikey": ANON, "Authorization": f"Bearer {token}",
                                                                "Content-Type": "application/json"}, json=body)


def client_ids(token: str) -> set[str]:
    r = api("GET", "/api/clients", token)
    if r.status_code != 200:
        return {f"<status {r.status_code}>"}
    data = r.json()
    rows = data.get("clients", data) if isinstance(data, dict) else data
    return {str(row.get("id") or row.get("client_id")) for row in rows if isinstance(row, dict)}


def seed() -> dict[str, str]:
    users = {name: admin_user(f"{name}@homolog.test", name.replace("_", " ").title()) for name in (
        "mugo_admin", "admin_a", "manager_a", "admin_b", "unit_a1", "unit_a2_admin", "unit_a3_admin", "unit_a4_admin",
        "unit_b1_admin", "direct_a3", "invitee")}
    values = ",".join(f"('{c}','Empresa {c.upper()}')" for c in ("a1", "a2", "a3", "a4", "b1"))
    owners = {"a1": "unit_a1", "a2": "unit_a2_admin", "a3": "unit_a3_admin", "a4": "unit_a4_admin", "b1": "unit_b1_admin"}
    statements = [
        f"insert into public.clients(id,name) values {values};",
        f"insert into public.platform_admins values ('{users['mugo_admin']}','platform_admin');",
        *[f"insert into public.client_memberships(user_id,client_id,role,status,permission_preset,view_all,access_total) values ('{users[u]}','{c}','client_admin','active','administrador',true,true);" for c, u in owners.items()],
        f"insert into public.client_memberships(user_id,client_id,role,status) values ('{users['direct_a3']}','a3','viewer','active');",
        "insert into public.tenant_commercial_modules(client_id,operation_mode,version,module_keys) select id,'independent',1,'[\"meta\",\"social_media\",\"reports\"]' from public.clients;",
        "update public.tenant_commercial_modules set membership_guard_enabled=true;",
        "insert into public.homolog_tenant_notes(client_id,body) select id,'nota sintética '||id from public.clients;",
        f"insert into public.organizations(id,name) values ('{ORG_A}','Rede Shopping Homolog'),('{ORG_B}','Carteira Independente Homolog');",
    ]
    sql("\n".join(statements))
    root = users["mugo_admin"]
    for org, clients in ((ORG_A, ("a1", "a2", "a3", "a4")), (ORG_B, ("b1",))):
        for cid in clients:
            rpc("change_organization_client", {"p_org": org, "p_actor_id": root, "p_client_id": cid, "p_expected_version": 0, "p_status": "active"})
    for org, user, role in ((ORG_A, "admin_a", "organization_admin"), (ORG_A, "manager_a", "organization_manager"), (ORG_B, "admin_b", "organization_admin")):
        rpc("change_organization_member", {"p_org": org, "p_actor_id": root, "p_target_id": users[user], "p_expected_version": 0, "p_role": role, "p_status": "active"})
    return users


def rpc(function: str, args: dict, token: str = SERVICE) -> httpx.Response:
    r = http.post(f"{GW}/rest/v1/rpc/{function}", headers={"apikey": SERVICE if token == SERVICE else ANON,
                                                         "Authorization": f"Bearer {token}"}, json=args)
    if token == SERVICE:
        r.raise_for_status()
    return r


def main() -> int:
    users = seed()
    t = {name: login(f"{name}@homolog.test") for name in users}
    check(all(t.values()), "seeded synthetic accounts sign in through GoTrue")

    # Managerial discovery and separation of authority.
    mine = lambda who: [(o["organization_id"], o["role"]) for o in api("GET", "/api/organizations/mine", t[who]).json().get("organizations", [])]
    check(mine("admin_a") == [(ORG_A, "organization_admin")], "admin A discovers only organization A")
    check(mine("manager_a") == [(ORG_A, "organization_manager")], "general manager A discovers only organization A")
    check(mine("admin_b") == [(ORG_B, "organization_admin")], "admin B discovers only organization B")
    check(mine("unit_a1") == [], "company A1 user has no managerial context")
    check(sorted(mine("mugo_admin")) == sorted([(ORG_A, "platform_admin"), (ORG_B, "platform_admin")]), "Mugô admin sees both pilot organizations")
    ov = api("GET", f"/api/organizations/{ORG_A}/overview", t["manager_a"])
    check(ov.status_code == 200 and {c["client_id"] for c in ov.json()["clients"]} == {"a1", "a2", "a3", "a4"}, "manager A overview lists four companies", ov.text)
    check(api("GET", f"/api/organizations/{ORG_A}/roster", t["manager_a"]).status_code == 403, "manager A cannot read Cadastro roster")
    check(api("GET", f"/api/organizations/{ORG_A}/provisioning-options", t["manager_a"]).status_code == 403, "manager A cannot create users")
    check(client_ids(t["manager_a"]) == set(), "manager A has no operational company", client_ids(t["manager_a"]))
    check(api("GET", "/api/team/me", t["manager_a"], client="a1").status_code in (401, 403, 404), "manager A cannot operate company A1 by header")
    for who in ("admin_b", "unit_a1"):
        check(api("GET", f"/api/organizations/{ORG_A}/overview", t[who]).status_code == 403, f"{who} cannot read organization A overview")
        check(api("GET", f"/api/organizations/{ORG_A}/roster", t[who]).status_code == 403, f"{who} cannot read organization A roster")
    check(api("GET", f"/api/organizations/{ORG_B}/roster", t["admin_a"]).status_code == 403, "admin A cannot read organization B roster")
    check(client_ids(t["unit_a1"]) == {"a1"}, "company A1 user sees only A1", client_ids(t["unit_a1"]))

    # Direct creation: employee authorized for two of the four companies.
    options = api("GET", f"/api/organizations/{ORG_A}/provisioning-options", t["admin_a"]).json()
    eligible = {c["client_id"]: [p["code"] for p in c["editable_permissions"]] for c in options.get("clients", [])}
    check(set(eligible) == {"a1", "a2", "a3", "a4"} and "meta.view" in eligible.get("a1", []), "admin A receives reviewed codes per company", eligible)
    check(not any(c in codes for codes in eligible.values() for c in ("team.edit", "team.view", "social_report.generate")), "options exclude team administration and paid generation")
    request_id = str(uuid.uuid4())
    body = {"request_id": request_id, "name": "Funcionária Duas Unidades", "login": "duas", "password": PASSWORD,
            "password_confirmation": PASSWORD, "companies": [
                {"client_id": "a1", "codes": ["meta.view"], "departments": ["Mídia"]},
                {"client_id": "a2", "codes": ["meta.view", "social_media.view"]}]}
    check(api("POST", f"/api/organizations/{ORG_B}/members", t["admin_a"], body={**body, "request_id": str(uuid.uuid4())}).status_code == 403, "admin A cannot create users in organization B")
    check(api("POST", f"/api/organizations/{ORG_A}/members", t["admin_a"], body={**body, "request_id": str(uuid.uuid4()), "login": "intrusa", "companies": [{"client_id": "b1", "codes": ["meta.view"]}]}).status_code == 403, "planned access to a foreign company is refused")
    check(api("POST", f"/api/organizations/{ORG_A}/members", t["admin_a"], body={**body, "request_id": str(uuid.uuid4()), "login": "teste", "waive_first_access": True}).status_code == 403, "organization admin cannot waive first access")
    users_before = int(sql("select count(*) from auth.users"))
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: httpx.post(f"{API}/api/organizations/{ORG_A}/members", json=body, timeout=60,
                                                     headers={"Authorization": f"Bearer {t['admin_a']}"}), range(2)))
    codes = sorted(r.status_code for r in replies)
    created = next((r.json() for r in replies if r.status_code == 201 and r.json().get("account_created")), None)
    if created is None:
        retry = api("POST", f"/api/organizations/{ORG_A}/members", t["admin_a"], body=body)
        created = retry.json() if retry.status_code == 201 else {}
    check(int(sql("select count(*) from auth.users")) == users_before + 1, "concurrent submissions with one reference create exactly one Auth account", codes)
    replay = api("POST", f"/api/organizations/{ORG_A}/members", t["admin_a"], body=body)
    check(replay.status_code == 201 and replay.json().get("replayed") is True and replay.json().get("login") == created.get("login"), "replay of the same reference is idempotent", replay.text)
    login_name = created.get("login", "")
    employee_email = f"{login_name}@acesso.mugo.ag"
    employee = created.get("user_id")
    check(created.get("status") == "pending_first_access" and "password" not in json.dumps(created).lower(), "created account is pending first access and response has no password", created)
    check(sql(f"select count(*) from public.client_memberships where user_id='{employee}'") == "0", "pending account has no company membership")
    logs = open(os.path.join(os.environ.get("HOMOLOG_STATE", "/tmp/mugo-homolog"), "backend.log")).read()
    check(PASSWORD not in logs, "temporary password absent from backend logs")
    audit = sql("select coalesce(string_agg(after_state::text,' '),'') from public.organization_audit_events")
    check(PASSWORD not in audit and "token" not in audit.lower(), "audit trail contains no password or token")

    # Uncertain Auth result: reservation exists and Auth created the account, but the backend never linked it.
    lost = str(uuid.uuid4())
    reserved = rpc("provision_organization_member", {"p_org": ORG_A, "p_actor_id": users["admin_a"], "p_request_id": lost,
                                                     "p_login": "mgi-perdida-0123456789ab", "p_target_id": None}).json()
    admin_user("mgi-perdida-0123456789ab@acesso.mugo.ag", "Conta Incerta")
    recovered = api("POST", f"/api/organizations/{ORG_A}/members", t["admin_a"], body={**body, "request_id": lost, "login": "perdida", "companies": []})
    check(reserved.get("status") == "reserved" and recovered.status_code == 201 and recovered.json().get("login") == "mgi-perdida-0123456789ab"
          and recovered.json().get("status") == "pending_first_access", "uncertain creation is recovered with the same reference, no second account", recovered.text)
    check(recovered.json().get("replayed") is True and recovered.json().get("account_created") is False, "uncertain retry preserves the existing identity and credentials")
    check(login("mgi-perdida-0123456789ab@acesso.mugo.ag") is not None, "recovered account retains its original password")

    # First access.
    t0 = login(employee_email)
    t0b = login(employee_email)
    check(bool(t0 and t0b), "employee signs in with the temporary password (two sessions)")
    fa = api("GET", "/api/organizations/first-access", t0).json()
    check(fa.get("pending") is True and fa.get("login") == login_name, "first-access state is pending for the employee", fa)
    check(client_ids(t0) == set(), "no operational company before first access")
    check(client_ids(t0b) == set(), "parallel session authenticated before first access (cache regression)")
    check(rest("GET", "/homolog_tenant_notes?select=client_id", t0).json() == [], "no direct database rows before first access")
    check(api("GET", f"/api/organizations/{ORG_A}/overview", t0).status_code == 403, "pending employee has no managerial view")
    check(api("POST", "/api/organizations/first-access", t0, body={"current_password": "errada-123", "new_password": "Nova#Senha-2026", "new_password_confirmation": "Nova#Senha-2026"}).status_code == 403, "wrong temporary password is refused")
    check(api("POST", "/api/organizations/first-access", t0, body={"current_password": PASSWORD, "new_password": PASSWORD, "new_password_confirmation": PASSWORD}).status_code == 400, "reusing the temporary password is refused")
    check(api("POST", "/api/organizations/first-access", t["unit_a1"], body={"current_password": PASSWORD, "new_password": "Nova#Senha-2026", "new_password_confirmation": "Nova#Senha-2026"}).status_code == 409, "an account without pending first access cannot use the flow")
    done = api("POST", "/api/organizations/first-access", t0, body={"current_password": PASSWORD, "new_password": "Nova#Senha-2026", "new_password_confirmation": "Nova#Senha-2026"})
    check(done.status_code == 200 and sorted(done.json().get("applied", [])) == ["a1", "a2"], "first access completes and applies planned access to two companies", done.text)
    time.sleep(1)
    check(http.get(f"{GW}/auth/v1/user", headers={"apikey": ANON, "Authorization": f"Bearer {t0}"}).status_code != 200, "session used for first access is revoked")
    check(http.get(f"{GW}/auth/v1/user", headers={"apikey": ANON, "Authorization": f"Bearer {t0b}"}).status_code != 200, "parallel older session is revoked")
    check(api("GET", "/api/clients", t0b).status_code == 401, "backend rejects the revoked older session")
    check(login(employee_email) is None, "temporary password no longer signs in")
    t1 = login(employee_email, "Nova#Senha-2026")
    check(bool(t1), "new password signs in")
    check(client_ids(t1) == {"a1", "a2"}, "employee operates exactly two of the four companies", client_ids(t1))
    for cid in ("a3", "a4", "b1"):
        check(api("GET", "/api/team/me", t1, client=cid).status_code in (401, 403, 404), f"employee is denied company {cid} via header")
    me_a1 = api("GET", "/api/team/me", t1, client="a1")
    check(me_a1.status_code == 200 and "meta.view" in me_a1.json().get("codes", []) and not me_a1.json().get("access_total"), "employee has only individual codes in A1", me_a1.text)
    check(rest("GET", "/homolog_tenant_notes?select=client_id", t1).json() == [], "organization-owned memberships get no broad Data API rows (reviewed server path only)")
    check(rest("GET", "/organizations?select=id", t1).status_code in (401, 403), "authenticated cannot read organization tables directly")
    check(rpc("complete_organization_first_access", {"p_target": employee, "p_allowed_orgs": [ORG_A], "p_allowed_clients": ["a3"], "p_mode": "password_changed"}, token=t1).status_code in (401, 403, 404), "authenticated cannot call completion RPC directly")
    check(rpc("provision_organization_member", {"p_org": ORG_A, "p_actor_id": employee, "p_request_id": str(uuid.uuid4()), "p_login": "mgi-x-0123456789ab", "p_target_id": None}, token=t1).status_code in (401, 403, 404), "authenticated cannot call provisioning RPC directly")
    check(sql(f"select array_agg(department)::text from public.tenant_member_departments where user_id='{employee}'") == "{Mídia}", "planned department applied only in A1")

    # Existing Cadastro cannot take over the organization account.
    takeover = api("POST", f"/api/client-access/{employee}/password", t["unit_a1_admin" if "unit_a1_admin" in t else "unit_a1"], client="a1",
                   body={"password": "Tomada#2026xx", "password_confirmation": "Tomada#2026xx"})
    check(takeover.status_code in (403, 404), "company A1 admin cannot reset the organization employee password", takeover.text)
    link = api("POST", "/api/client-access", t["unit_b1_admin"], client="b1",
               body={"name": "x", "email": employee_email, "password": "Tomada#2026xx", "password_confirmation": "Tomada#2026xx", "role": "viewer"})
    check(link.status_code in (403, 404, 409) and sql(f"select count(*) from public.client_memberships where user_id='{employee}' and client_id='b1'") == "0", "company B1 admin cannot link the organization account without consent", link.text)
    check(login(employee_email, "Nova#Senha-2026") is not None, "employee password unchanged after takeover attempts")

    # Cross-organization tampering.
    state = api("GET", f"/api/organizations/{ORG_A}/members/{employee}/operational-state", t["admin_a"])
    check(state.status_code == 200, "admin A reads employee operational state", state.text)
    check(api("GET", f"/api/organizations/{ORG_A}/members/{employee}/operational-state", t["admin_b"]).status_code == 403, "admin B cannot read organization A employee")
    check(api("GET", f"/api/organizations/{ORG_B}/members/{employee}/operational-state", t["admin_a"]).status_code == 403, "admin A cannot read via organization B URL")
    tamper = api("PATCH", f"/api/organizations/{ORG_A}/members/{employee}/companies/b1/access", t["admin_a"],
                 body={"action": "grant", "expected_member_version": 2, "expected_association_version": 1, "expected_contract_version": 1, "codes": ["meta.view"]})
    check(tamper.status_code in (403, 409, 422) and "b1" not in client_ids(t1), "admin A cannot grant a foreign company by URL", tamper.text)
    direct_state = next((c for c in state.json().get("clients", []) if c["client_id"] == "a3"), {})
    check(direct_state.get("state") == "unassigned", "unassigned company stays a classification only")

    # Revocation with an already open session.
    a2 = next(c for c in state.json()["clients"] if c["client_id"] == "a2")
    revoke = api("PATCH", f"/api/organizations/{ORG_A}/members/{employee}/companies/a2/access", t["admin_a"],
                 body={"action": "revoke", "expected_link": a2["organization_link_id"]})
    check(revoke.status_code == 200 and client_ids(t1) == {"a1"}, "revoking A2 takes effect on the open session", revoke.text)
    check(api("GET", "/api/team/me", t1, client="a2").status_code in (401, 403, 404), "open session denied A2 after revocation")
    roster = api("GET", f"/api/organizations/{ORG_A}/roster", t["admin_a"]).json()
    member = next(m for m in roster["members"] if m["user_id"] == employee)
    deact = api("PATCH", f"/api/organizations/{ORG_A}/members/{employee}", t["admin_a"],
                body={"expected_version": member["version"], "role": "organization_member", "status": "inactive"})
    check(deact.status_code == 200 and client_ids(t1) == set(), "deactivating the member revokes every organization grant on the open session", deact.text)

    # Direct access of another company is preserved; invitation with authenticated consent.
    inv = api("POST", f"/api/organizations/{ORG_A}/invitations", t["admin_a"], body={"email": "direct_a3@homolog.test"})
    token = inv.json().get("token")
    check(inv.status_code == 201 and token, "admin A issues an optional invitation", inv.text)
    mine_inv = api("GET", "/api/organizations/invitations/mine", t["direct_a3"]).json().get("invitations", [])
    check(len(mine_inv) == 1 and "token" not in json.dumps(mine_inv), "invitee sees the invitation in-app without the secret", mine_inv)
    check(api("GET", "/api/organizations/invitations/mine", t["invitee"]).json().get("invitations") == [], "other accounts do not see it")
    invitation_id = mine_inv[0]["invitation_id"] if mine_inv else str(uuid.uuid4())
    check(api("POST", f"/api/organizations/{ORG_A}/invitations/{invitation_id}/accept", t["invitee"], body={"token": token}).status_code == 403, "another account cannot accept the invitation")
    check(api("POST", f"/api/organizations/{ORG_A}/invitations/{invitation_id}/accept", t["direct_a3"], body={"token": "A" * 43}).status_code == 403, "wrong secret is refused")
    acc = api("POST", f"/api/organizations/{ORG_A}/invitations/{invitation_id}/accept", t["direct_a3"], body={"token": token})
    check(acc.status_code == 200 and acc.json().get("role") == "organization_member", "invitee accepts with authenticated consent", acc.text)
    check(client_ids(t["direct_a3"]) == {"a3"}, "existing direct access preserved after joining the organization")
    st = api("GET", f"/api/organizations/{ORG_A}/members/{users['direct_a3']}/operational-state", t["admin_a"]).json()
    check(next(c for c in st["clients"] if c["client_id"] == "a3")["state"] == "direct_access_protected", "organization cannot take over the direct A3 access")
    check(login("direct_a3@homolog.test") is not None, "existing account credentials untouched")

    # Platform test account with explicit waiver.
    waived = api("POST", f"/api/organizations/{ORG_A}/members", t["mugo_admin"], body={**body, "request_id": str(uuid.uuid4()), "login": "demo", "waive_first_access": True,
                                                                                    "companies": [{"client_id": "a4", "codes": ["meta.view"]}]})
    check(waived.status_code == 201 and waived.json().get("status") == "completed" and waived.json().get("applied") == ["a4"], "Mugô creates a test account with explicit first-access waiver", waived.text)
    demo = login(f"{waived.json().get('login')}@acesso.mugo.ag")
    check(demo is not None and client_ids(demo) == {"a4"}, "waived test account operates only its planned company")
    waived_b = api("POST", f"/api/organizations/{ORG_B}/members", t["mugo_admin"], body={**body, "request_id": str(uuid.uuid4()), "login": "demob", "waive_first_access": True, "companies": []})
    check(waived_b.status_code == 403, "waiver refused where the platform policy does not list the organization", waived_b.text)

    # Cancellation keeps the identity quarantined.
    pending = api("POST", f"/api/organizations/{ORG_A}/members", t["admin_a"], body={**body, "request_id": str(uuid.uuid4()), "login": "cancelar", "companies": []}).json()
    cancel = api("POST", f"/api/organizations/{ORG_A}/provisioning/{pending.get('request_id')}/cancel", t["admin_a"])
    tc = login(f"{pending.get('login')}@acesso.mugo.ag")
    blocked = api("POST", "/api/organizations/first-access", tc, body={"current_password": PASSWORD, "new_password": "Nova#Senha-2026", "new_password_confirmation": "Nova#Senha-2026"})
    check(cancel.status_code == 200 and blocked.status_code == 409 and client_ids(tc) == set(), "cancelled account can never complete first access", blocked.text)

    failed = [label for ok, label in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
