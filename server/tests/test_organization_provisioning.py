"""Direct creation and first access: Auth reuse, idempotency and fail-closed paths."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes import organizations as routes
from services import organization_provisioning as prov
from services.client_access import AccessError

ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ACTOR = "11111111-1111-4111-8111-111111111111"
TARGET = "22222222-2222-4222-8222-222222222222"
REQ = "33333333-3333-4333-8333-333333333333"
URL = "/api/organizations/" + ORG
H = {"Authorization": "Bearer fixture"}
SECRET = "Temp#Senha-123"
BODY = {"request_id": REQ, "name": "Funcionária", "login": "func", "password": SECRET,
        "password_confirmation": SECRET, "companies": [{"client_id": "a1", "codes": ["meta.view"], "departments": []}]}


class Rpc:
    """Records RPCs; replies like the reviewed SQL contract."""

    def __init__(self, status="reserved", new=True, first_access="required"):
        self.calls, self.status, self.new, self.first_access = [], status, new, first_access

    async def __call__(self, function, args):
        self.calls.append((function, args))
        if function == "provision_organization_member" and args["p_target_id"] is None:
            return {"request_id": args["p_request_id"], "login": "mgi-func-0123456789ab", "status": self.status,
                    "new_reservation": self.new, "first_access": self.first_access,
                    "user_id": TARGET if self.status != "reserved" else None}
        if function == "provision_organization_member":
            return {"request_id": args["p_request_id"], "login": args["p_login"], "user_id": args["p_target_id"],
                    "status": "pending_first_access", "first_access": self.first_access}
        if function == "complete_organization_first_access":
            return {"user_id": args["p_target"], "status": "completed", "applied": args["p_allowed_clients"], "skipped": []}
        if function == "read_organization_first_access":
            return {"pending": True, "login": "mgi-func-0123456789ab", "first_access": "required", "organization_id": ORG}
        raise AssertionError(function)


class ProvisioningRouteTests(unittest.TestCase):
    def setUp(self):
        gate = patch.object(routes, "_management_gate", AsyncMock(return_value={"allowed": True, "explicit": False, "role": None}))
        gate.start()
        self.addCleanup(gate.stop)
        app = FastAPI()
        app.include_router(routes.router)
        self.client = TestClient(app)
        self.env = patch.dict(os.environ, {routes.PILOT_ENV: ORG, prov.OPERATIONAL_ENV: ORG,
                                           "COMMERCIAL_ENFORCEMENT_TENANTS": "a1", prov.WAIVER_ENV: ""})
        self.env.start()
        self.auth = patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id": ACTOR}))
        self.auth.start()

    def tearDown(self):
        patch.stopall()

    def post(self, rpc, body=BODY, **auth):
        created = AsyncMock(return_value={"id": TARGET, "email": "mgi-func-0123456789ab@acesso.mugo.ag"})
        with patch.object(routes, "sb_rpc", AsyncMock(side_effect=rpc.__call__)), \
             patch.object(prov, "_create_auth_user", created), \
             patch.object(prov, "find_auth_user_by_email", AsyncMock(return_value=auth.get("existing"))), \
             patch.object(prov, "_admin_request", AsyncMock(return_value={})) as admin, \
             patch("services.team_access.invalidate"):
            response = self.client.post(URL + "/members", json=body, headers=H)
        return response, created, admin

    def test_creates_with_existing_auth_service_and_stays_pending(self):
        rpc = Rpc()
        response, created, _ = self.post(rpc)
        self.assertEqual(response.status_code, 201, response.text)
        data = response.json()
        self.assertEqual(data["status"], "pending_first_access")
        self.assertNotIn(SECRET, response.text)
        created.assert_awaited_once()
        self.assertEqual(created.await_args.kwargs["email"], "mgi-func-0123456789ab@acesso.mugo.ag")
        reserve = rpc.calls[0][1]
        self.assertEqual(reserve["p_actor_id"], ACTOR)
        self.assertEqual(reserve["p_planned"], BODY["companies"])
        self.assertFalse(reserve["p_waive_first_access"])
        self.assertNotIn("complete_organization_first_access", [c[0] for c in rpc.calls])
        self.assertTrue(all(SECRET not in str(args) for _, args in rpc.calls))

    def test_replay_never_touches_auth(self):
        for status in ("pending_first_access", "completed"):
            rpc = Rpc(status=status, new=False)
            response, created, admin = self.post(rpc)
            self.assertEqual(response.status_code, 201)
            self.assertTrue(response.json()["replayed"])
            created.assert_not_awaited()
            admin.assert_not_awaited()

    def test_uncertain_retry_resumes_only_unused_reserved_login(self):
        rpc = Rpc(new=False)
        existing = {"id": TARGET, "email": "mgi-func-0123456789ab@acesso.mugo.ag", "last_sign_in_at": None}
        response, created, admin = self.post(rpc, existing=existing)
        self.assertEqual(response.status_code, 201, response.text)
        created.assert_not_awaited()
        admin.assert_not_awaited()
        self.assertTrue(response.json()["replayed"])
        self.assertFalse(response.json()["account_created"])
        used = {**existing, "last_sign_in_at": "2026-12-01T00:00:00Z"}
        response, created, admin = self.post(Rpc(new=False), existing=used)
        self.assertEqual(response.status_code, 502)
        admin.assert_not_awaited()

    def test_auth_or_link_failure_is_unconfirmed_without_deletion(self):
        rpc = Rpc()
        with patch.object(routes, "sb_rpc", AsyncMock(side_effect=rpc.__call__)), \
             patch.object(prov, "_create_auth_user", AsyncMock(side_effect=RuntimeError("boom"))), \
             patch.object(prov, "_admin_request", AsyncMock()) as admin:
            response = self.client.post(URL + "/members", json=BODY, headers=H)
        self.assertEqual(response.status_code, 502)
        self.assertIn(REQ, response.json()["detail"])
        admin.assert_not_awaited()

    def test_waiver_requires_explicit_policy(self):
        response, created, _ = self.post(Rpc(), body={**BODY, "waive_first_access": True})
        self.assertEqual(response.status_code, 403)
        created.assert_not_awaited()
        with patch.dict(os.environ, {prov.WAIVER_ENV: ORG}):
            rpc = Rpc(first_access="waived_for_test")
            response, _, _ = self.post(rpc, body={**BODY, "waive_first_access": True})
        self.assertEqual(response.json()["status"], "completed")
        done = [a for f, a in rpc.calls if f == "complete_organization_first_access"][0]
        self.assertEqual(done["p_mode"], "waived_for_test")
        self.assertEqual(done["p_allowed_clients"], ["a1"])

    def test_payload_is_strict(self):
        for bad in ({**BODY, "actor_id": ACTOR}, {**BODY, "login": "A!"}, {**BODY, "request_id": "x"},
                    {**BODY, "companies": [{"client_id": "a1", "codes": ["meta.view"], "role": "client_admin"}]},
                    {**BODY, "companies": [BODY["companies"][0], BODY["companies"][0]]}):
            response, created, _ = self.post(Rpc(), body=bad)
            self.assertIn(response.status_code, (422,))
            self.assertNotIn(SECRET, response.text)
            created.assert_not_awaited()

    def test_operational_allowlist_controls_applied_clients(self):
        with patch.dict(os.environ, {prov.OPERATIONAL_ENV: ""}):
            self.assertEqual(prov.operational_clients(ORG, ["a1"]), [])
        with patch.dict(os.environ, {"COMMERCIAL_ENFORCEMENT_TENANTS": ""}):
            self.assertEqual(prov.operational_clients(ORG, ["a1"]), [])
        self.assertEqual(prov.operational_clients(ORG, ["a1", "a2"]), ["a1"])


class FirstAccessTests(unittest.IsolatedAsyncioTestCase):
    async def run_flow(self, rpc, *, alive=False, revoke_error=None, current="Temp#Senha-123", new="Nova#Senha-456"):
        order = []

        async def admin(method, path, **kw):
            order.append(("admin", method))
            return {}
        with patch.dict(os.environ, {prov.OPERATIONAL_ENV: ORG, "COMMERCIAL_ENFORCEMENT_TENANTS": "a1"}), \
             patch.object(prov, "_verify_password", AsyncMock(side_effect=lambda *a: order.append(("verify",)) or "proof")), \
             patch.object(prov, "_admin_request", AsyncMock(side_effect=admin)), \
             patch.object(prov, "_revoke_sessions", AsyncMock(side_effect=revoke_error or (lambda *a: order.append(("revoke",))))), \
             patch.object(prov, "_session_alive", AsyncMock(return_value=alive)), \
             patch.object(prov, "_planned_clients", AsyncMock(return_value=["a1", "a2"])), \
             patch("services.team_access.invalidate"):
            try:
                result = await prov.complete_first_access(call=rpc, user={"id": TARGET, "email": "mgi-func-0123456789ab@acesso.mugo.ag"},
                                                          authorization="Bearer old", current_password=current,
                                                          new_password=new, confirmation=new, allowed_orgs=[ORG])
                return result, None, order
            except AccessError as exc:
                return None, exc, order

    async def test_activation_only_after_verify_change_and_revocation(self):
        rpc = Rpc()
        result, error, order = await self.run_flow(rpc)
        self.assertIsNone(error)
        self.assertEqual(order, [("verify",), ("admin", "PUT"), ("revoke",)])
        done = [a for f, a in rpc.calls if f == "complete_organization_first_access"][0]
        self.assertEqual(done["p_mode"], "password_changed")
        self.assertEqual(done["p_allowed_clients"], ["a1"])
        self.assertTrue(result["reauthenticate"])

    async def test_old_session_still_valid_blocks_activation(self):
        rpc = Rpc()
        _, error, _ = await self.run_flow(rpc, alive=True)
        self.assertEqual(error.code, "FIRST_ACCESS_SESSIONS_PENDING")
        self.assertNotIn("complete_organization_first_access", [c[0] for c in rpc.calls])

    async def test_revocation_failure_blocks_activation(self):
        rpc = Rpc()
        _, error, _ = await self.run_flow(rpc, revoke_error=ValueError("logout_rejected"))
        self.assertEqual(error.code, "FIRST_ACCESS_SESSIONS_PENDING")
        self.assertNotIn("complete_organization_first_access", [c[0] for c in rpc.calls])

    async def test_reused_password_refused_before_auth(self):
        rpc = Rpc()
        _, error, order = await self.run_flow(rpc, current="Igual#Senha-1", new="Igual#Senha-1")
        self.assertEqual(error.code, "FIRST_ACCESS_PASSWORD_REUSED")
        self.assertEqual(order, [])

    async def test_other_identity_cannot_complete(self):
        async def rpc(function, args):
            return {"pending": True, "login": "mgi-other-0123456789ab", "first_access": "required"}
        _, error, order = await self.run_flow(rpc)
        self.assertEqual(error.code, "FIRST_ACCESS_NOT_PENDING")
        self.assertEqual(order, [])


class SessionConfirmationTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_explicit_missing_session_confirms_revocation(self):
        import httpx
        from unittest.mock import MagicMock
        for status, payload, alive in [
            (200,{},True),(429,{},True),(500,{},True),(503,{},True),
            (403,{"error_code":"unexpected_failure"},True),(401,{},True),
            (403,{"error_code":"session_not_found"},False),
            (401,{"error_code":"session_not_found"},False),
        ]:
            with self.subTest(status=status,payload=payload):
                client=MagicMock()
                client.__aenter__=AsyncMock(return_value=client)
                client.__aexit__=AsyncMock(return_value=None)
                client.get=AsyncMock(return_value=httpx.Response(status,json=payload))
                with patch.object(prov,"_auth_config",return_value=("https://fixture.invalid","fixture")),patch.object(prov.httpx,"AsyncClient",return_value=client):
                    self.assertEqual(await prov._session_alive("Bearer fixture"),alive)


if __name__ == "__main__":
    unittest.main()
