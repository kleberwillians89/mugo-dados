"""The new pilot cannot widen legacy tenant authorization or trust browser identity."""
import os
import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes import organizations as routes

ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
FOREIGN = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
ACTOR = "11111111-1111-4111-8111-111111111111"
TARGET = "22222222-2222-4222-8222-222222222222"
URL = "/api/organizations/" + ORG
BODY = {"expected_version": 2, "role": "organization_manager", "status": "active"}
HEADERS = {"Authorization": "Bearer fixture", "X-Client-Id": "foreign-company"}


class OrganizationRouteTests(unittest.TestCase):
    def setUp(self):
        gate = patch.object(routes, "_management_gate", AsyncMock(return_value={"allowed": True, "explicit": False, "role": None}))
        gate.start()
        self.addCleanup(gate.stop)
        app = FastAPI()
        app.include_router(routes.router)
        self.client = TestClient(app)

    def test_dashboard_is_read_only_and_bound_to_session(self):
        path = URL + "/dashboard"
        result = {"organization_id": ORG, "month": "2026-12", "clients": [], "history": []}
        with patch.dict(os.environ, {routes.PILOT_ENV: ORG}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id":ACTOR})), patch.object(routes, "sb_rpc", AsyncMock(return_value=result)) as rpc:
            response = self.client.get(path, params={"month":"2026-12-01","p_actor_id":TARGET,"client_id":"foreign"}, headers=HEADERS)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.headers["Cache-Control"],"no-store")
            rpc.assert_awaited_once_with("read_organization_dashboard",{"p_organization_id":ORG,"p_actor_id":ACTOR,"p_month":"2026-12-01"})
            rpc.reset_mock()
            self.assertEqual(self.client.get(path,params={"month":"2026-12-02"},headers=HEADERS).status_code,422)
            self.assertEqual(self.client.get("/api/organizations/"+FOREIGN+"/dashboard",params={"month":"2026-12-01"},headers=HEADERS).status_code,404)
            self.assertEqual(self.client.post(path,headers=HEADERS).status_code,405)
            rpc.assert_not_awaited()
            rpc.return_value={**result,"organization_id":FOREIGN}
            self.assertEqual(self.client.get(path,params={"month":"2026-12-01"},headers=HEADERS).status_code,503)

    def test_executive_read_is_scoped_and_separate_from_finance(self):
        result={"organization_id":ORG,"month":"2026-12","clients":[]}
        with patch.dict(os.environ,{routes.PILOT_ENV:ORG,"ORGANIZATION_FINANCE_PILOT_IDS":""}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock(return_value=result)) as rpc:
            r=self.client.get(URL+"/executive?month=2026-12-01&p_actor_id="+TARGET,headers=HEADERS)
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.headers["Cache-Control"],"no-store")
            rpc.assert_awaited_once_with("read_organization_executive",{"p_organization_id":ORG,"p_actor_id":ACTOR,"p_month":"2026-12-01","p_include_media":False})
            rpc.reset_mock()
            self.assertEqual(self.client.get("/api/organizations/"+FOREIGN+"/executive?month=2026-12-01",headers=HEADERS).status_code,404)
            self.assertEqual(self.client.get(URL+"/executive?month=2026-12-02",headers=HEADERS).status_code,422)
            rpc.assert_not_awaited()

    def test_demo_data_is_returned_only_after_authorized_rpc(self):
        from services.rede_shopping_executive import ORGANIZATION_ID, SHOP1, SHOP2
        result={"organization_id":ORGANIZATION_ID,"month":"2026-12","clients":[{"client_id":cid,"name":cid,"status":"active","metrics":{}} for cid in (SHOP1,SHOP2)]}
        url="/api/organizations/"+ORGANIZATION_ID+"/executive?month=2026-12-01"
        with patch.dict(os.environ,{routes.PILOT_ENV:ORGANIZATION_ID,"ORGANIZATION_FINANCE_PILOT_IDS":""}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock(return_value=result)) as rpc:
            r=self.client.get(url,headers=HEADERS)
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()["demo_finance"]["portfolio_direct_cost_cents"],3100000)
            self.assertIsNone(r.json()["demo_finance"]["external_revenue_cents"])
            rpc.assert_awaited_once_with("read_organization_executive",{"p_organization_id":ORGANIZATION_ID,"p_actor_id":ACTOR,"p_month":"2026-12-01","p_include_media":False})
            rpc.side_effect=httpx.HTTPStatusError("denied",request=httpx.Request("POST","https://fixture.invalid"),response=httpx.Response(403,json={"code":"42501"}))
            denied=self.client.get(url,headers=HEADERS)
            self.assertEqual(denied.status_code,403)
            self.assertNotIn("demo_finance",denied.json())

    def test_default_off_and_exact_allowlist(self):
        for allow in ("", "*", FOREIGN, ORG + "x"):
            with patch.dict(os.environ, {routes.PILOT_ENV: allow}), patch.object(routes, "get_user_from_bearer", AsyncMock()) as auth, patch.object(routes, "sb_rpc", AsyncMock()) as rpc:
                self.assertEqual(self.client.get(URL + "/overview", headers=HEADERS).status_code, 404)
                auth.assert_not_awaited()
                rpc.assert_not_awaited()

    def test_strict_verified_identity_and_auth_failure(self):
        for result, error, status in ((None, None, 401), ({"id": "bad"}, None, 401), (None, RuntimeError("private data"), 503)):
            with patch.dict(os.environ, {routes.PILOT_ENV: ORG, "ALLOW_NO_AUTH": "1", "ALLOW_UNVERIFIED_JWT_DEV": "1"}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value=result, side_effect=error)), patch.object(routes, "sb_rpc", AsyncMock()) as rpc:
                response = self.client.get(URL + "/roster", headers=HEADERS)
                self.assertEqual(response.status_code, status)
                self.assertNotIn("private data", response.text)
                rpc.assert_not_awaited()

    def test_rpc_actor_bound_to_verified_identity(self):
        with patch.dict(os.environ, {routes.PILOT_ENV: ORG}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id": ACTOR})), patch.object(routes, "sb_rpc", AsyncMock(return_value={"ok": True})) as rpc:
            self.assertEqual(self.client.get(URL + "/overview", headers=HEADERS).status_code, 200)
            rpc.assert_awaited_once_with("read_organization_overview_scope", {"p_organization_id": ORG, "p_actor_id": ACTOR})
            rpc.reset_mock()
            self.assertEqual(self.client.get(URL + "/roster", headers=HEADERS).status_code, 200)
            rpc.assert_awaited_once_with("read_organization_roster", {"p_org": ORG, "p_actor_id": ACTOR})
            rpc.reset_mock()
            self.assertEqual(self.client.patch(URL + "/members/" + TARGET, json=BODY, headers=HEADERS).status_code, 200)
            rpc.assert_awaited_once_with("change_organization_member", {"p_org": ORG, "p_actor_id": ACTOR, "p_target_id": TARGET, "p_expected_version": 2, "p_role": "organization_manager", "p_status": "active"})
            rpc.reset_mock()
            self.assertEqual(self.client.patch(URL + "/clients/shop1", json={"expected_version": 1, "status": "inactive"}, headers=HEADERS).status_code, 200)
            rpc.assert_awaited_once_with("change_organization_client", {"p_org": ORG, "p_actor_id": ACTOR, "p_client_id": "shop1", "p_expected_version": 1, "p_status": "inactive"})

    def test_spoofing_and_invalid_roles_denied_before_rpc(self):
        with patch.dict(os.environ, {routes.PILOT_ENV: ORG}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id": ACTOR})), patch.object(routes, "sb_rpc", AsyncMock()) as rpc:
            for body in ({**BODY, "p_actor_id": TARGET}, {**BODY, "organization_id": FOREIGN}, {**BODY, "role": "agency_admin"}, {**BODY, "expected_version": "2"}, {**BODY, "expected_version": True}, {**BODY, "expected_version": -1}):
                self.assertEqual(self.client.patch(URL + "/members/" + TARGET, headers=HEADERS, json=body).status_code, 422)
            self.assertEqual(self.client.patch("/api/organizations/" + FOREIGN + "/members/" + TARGET, headers=HEADERS, json=BODY).status_code, 404)
            rpc.assert_not_awaited()

    def test_rpc_errors_fail_closed_and_do_not_leak_details(self):
        request = httpx.Request("POST", "https://example.invalid")
        for code, status in (("42501",403), ("40001",409), ("55P03",409), ("23505",409), ("23503",409), ("22023",422), ("PGRST202",503)):
            error = httpx.HTTPStatusError("internal error", request=request, response=httpx.Response(400, request=request, json={"code":code,"message":"private table detail"}))
            with patch.dict(os.environ, {routes.PILOT_ENV: ORG}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id": ACTOR})), patch.object(routes, "sb_rpc", AsyncMock(side_effect=error)) as rpc:
                response = self.client.patch(URL + "/members/" + TARGET, headers=HEADERS, json=BODY)
                self.assertEqual(response.status_code, status)
                self.assertNotIn("private table detail", response.text)
                rpc.assert_awaited_once()
        for result in (None, [], "unexpected"):
            with patch.dict(os.environ, {routes.PILOT_ENV: ORG}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id": ACTOR})), patch.object(routes, "sb_rpc", AsyncMock(return_value=result)):
                self.assertEqual(self.client.get(URL + "/roster", headers=HEADERS).status_code,503)

    def test_invitation_secret_is_hashed_and_not_returned_in_roster(self):
        import hashlib
        secret = "a" * 43
        invitation = "33333333-3333-4333-8333-333333333333"
        expected_hash = hashlib.sha256(secret.encode("ascii")).hexdigest()
        with patch.dict(os.environ, {routes.PILOT_ENV: ORG}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id": ACTOR})), patch.object(routes.secrets, "token_urlsafe", return_value=secret), patch.object(routes, "sb_rpc", AsyncMock(return_value={"invitation_id": invitation, "status": "pending"})) as rpc:
            response = self.client.post(URL + "/invitations", json={"email": "Person@Example.test"}, headers=HEADERS)
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(response.json()["token"], secret)
            rpc.assert_awaited_once_with("create_organization_invitation", {"p_org": ORG, "p_actor_id": ACTOR, "p_email": "person@example.test", "p_token_hash": expected_hash})
            self.assertNotIn(secret, str(rpc.await_args))
            rpc.reset_mock()
            rpc.return_value = {"role":"organization_member", "user_id":ACTOR}
            response = self.client.post(URL + "/invitations/" + invitation + "/accept", json={"token": secret}, headers=HEADERS)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(secret, response.text)
            rpc.assert_awaited_once_with("accept_organization_invitation", {"p_org": ORG, "p_actor_id": ACTOR, "p_invitation_id": invitation, "p_token_hash": expected_hash})
            rpc.reset_mock()
            self.assertEqual(self.client.delete(URL + "/invitations/" + invitation, headers=HEADERS).status_code, 200)
            rpc.assert_awaited_once_with("revoke_organization_invitation", {"p_org": ORG, "p_actor_id": ACTOR, "p_invitation_id": invitation})

    def test_invalid_invitation_fields_never_echo_secret(self):
        invitation = "33333333-3333-4333-8333-333333333333"
        secret = "private-fixture-secret"
        with patch.dict(os.environ, {routes.PILOT_ENV: ORG}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id": ACTOR})), patch.object(routes, "sb_rpc", AsyncMock()) as rpc:
            for path, body in (
                ("/invitations", {"email":"person@example.test", "role":"organization_admin"}),
                ("/invitations", {"email":"invalid"}),
                ("/invitations", {"email":"person@example.test", "actor_id":TARGET}),
                ("/invitations/" + invitation + "/accept", {"token":secret}),
                ("/invitations/" + invitation + "/accept", {"token":"a"*43, "email":"someone@example.test"}),
            ):
                response = self.client.post(URL + path, json=body, headers=HEADERS)
                self.assertEqual(response.status_code, 422)
                self.assertNotIn(secret, response.text)
                self.assertNotIn("someone@example.test", response.text)
            rpc.assert_not_awaited()

    def test_rpc_transport_suppresses_sensitive_error_body(self):
        async def check_privacy(*args):
            self.assertTrue(routes.mcp_safe_errors.get())
            raise RuntimeError("private fixture")

        with patch.dict(os.environ, {routes.PILOT_ENV: ORG}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id": ACTOR})), patch.object(routes, "sb_rpc", AsyncMock(side_effect=check_privacy)):
            response = self.client.post(URL + "/invitations", json={"email":"person@example.test"}, headers=HEADERS)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("private fixture", response.text)
        self.assertFalse(routes.mcp_safe_errors.get())

    def test_operational_state_is_read_only_scoped_and_actor_verified(self):
        result = {"organization_id": ORG, "user_id": TARGET, "clients": []}
        with patch.dict(os.environ, {routes.PILOT_ENV: ORG}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id": ACTOR})), patch.object(routes, "sb_rpc", AsyncMock(return_value=result)) as rpc:
            path = URL + "/members/" + TARGET + "/operational-state"
            response = self.client.get(path, headers=HEADERS, params={"p_actor_id": TARGET, "client_id":"foreign-company"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), result)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            rpc.assert_awaited_once_with("read_organization_operational_state", {"p_org": ORG, "p_actor_id": ACTOR, "p_target_id": TARGET})
            rpc.reset_mock()
            self.assertEqual(self.client.patch(path, headers=HEADERS, json={"access_total":True}).status_code, 405)
            rpc.assert_not_awaited()

    def test_operational_writer_requires_separate_pilot_and_commercial_scope(self):
        path = URL + "/members/" + TARGET + "/companies/shop1/access"
        body = {"action":"grant", "expected_member_version":1,
                "expected_association_version":2, "expected_contract_version":3,
                "codes":["meta.view"]}
        base = {routes.PILOT_ENV: ORG, "ORGANIZATION_OPERATIONAL_PILOT_IDS":"",
                "COMMERCIAL_ENFORCEMENT_TENANTS":""}
        with patch.dict(os.environ, base), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id":ACTOR})), patch.object(routes, "sb_rpc", AsyncMock()) as rpc:
            self.assertEqual(self.client.patch(path, json=body, headers=HEADERS).status_code,404)
            rpc.assert_not_awaited()
        with patch.dict(os.environ, {**base,"ORGANIZATION_OPERATIONAL_PILOT_IDS":ORG}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id":ACTOR})), patch.object(routes, "sb_rpc", AsyncMock()) as rpc:
            self.assertEqual(self.client.patch(path, json=body, headers=HEADERS).status_code,403)
            rpc.assert_not_awaited()
        with patch.dict(os.environ, {**base,"ORGANIZATION_OPERATIONAL_PILOT_IDS":ORG,"COMMERCIAL_ENFORCEMENT_TENANTS":"shop1"}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id":ACTOR})), patch.object(routes, "sb_rpc", AsyncMock(return_value={"status":"active"})) as rpc:
            self.assertEqual(self.client.patch(path,json=body,headers=HEADERS).status_code,200)
            rpc.assert_awaited_once_with("change_organization_operational_access",{
                "p_org":ORG,"p_actor":ACTOR,"p_target":TARGET,"p_client":"shop1",
                "p_member_version":1,"p_client_version":2,"p_contract_version":3,
                "p_expected_link":None,"p_codes":["meta.view"],"p_expected_codes":None})
            rpc.reset_mock()
            self.assertEqual(self.client.patch(path,json={**body,"actor_id":TARGET},headers=HEADERS).status_code,422)
            self.assertEqual(self.client.patch(path,json={**body,"action":"edit","expected_link":TARGET},headers=HEADERS).status_code,422)
            rpc.assert_not_awaited()
            edited={**body,"action":"edit","expected_link":TARGET,"expected_codes":["google.view"]}
            self.assertEqual(self.client.patch(path,json=edited,headers=HEADERS).status_code,200)
            self.assertEqual(rpc.await_args.args[1]["p_expected_codes"],["google.view"])
        # Withdrawal must not depend on the commercial grant switch.
        with patch.dict(os.environ, {**base,"ORGANIZATION_OPERATIONAL_PILOT_IDS":ORG}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id":ACTOR})), patch.object(routes, "sb_rpc", AsyncMock(return_value={"status":"revoked"})) as rpc:
            self.assertEqual(self.client.patch(path,json={"action":"revoke","expected_link":TARGET},headers=HEADERS).status_code,200)
            self.assertIsNone(rpc.await_args.args[1]["p_codes"])

    def test_management_discovery_uses_verified_actor_and_server_allowlist(self):
        with patch.dict(os.environ, {routes.PILOT_ENV: "*"}), patch.object(routes, "get_user_from_bearer", AsyncMock()) as auth, patch.object(routes, "sb_rpc", AsyncMock()) as rpc:
            self.assertEqual(self.client.get("/api/organizations/mine").json(), {"organizations":[]})
            auth.assert_not_awaited()
            rpc.assert_not_awaited()
        row = {"organization_id":ORG,"name":"Rede","role":"organization_manager"}
        with patch.dict(os.environ, {routes.PILOT_ENV: ORG+",*"}), patch.object(routes, "get_user_from_bearer", AsyncMock(return_value={"id":ACTOR})), patch.object(routes, "sb_rpc", AsyncMock(return_value={"organizations":[row]})) as rpc:
            response=self.client.get("/api/organizations/mine",headers=HEADERS,params={"actor_id":TARGET,"organization_id":FOREIGN})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json(),{"organizations":[row]})
            self.assertEqual(response.headers["Cache-Control"],"no-store")
            rpc.assert_awaited_once_with("list_organization_management_contexts",{"p_actor_id":ACTOR,"p_allowed_ids":[ORG]})
            rpc.return_value={"organizations":[{**row,"organization_id":FOREIGN}]}
            self.assertEqual(self.client.get("/api/organizations/mine",headers=HEADERS).status_code,503)

    def test_operational_editor_projects_contract_and_protects_direct_links(self):
        row = {"client_id":"shop1","state":"unassigned","access_origin":"none",
               "operation_mode":"independent","membership_guard_enabled":True,
               "contract_modules":["meta","reports"],"association_version":1,"contract_version":2}
        direct = {**row,"client_id":"shop2","state":"direct_access_protected","access_origin":"existing_direct"}
        owned = {**row,"client_id":"shop3","state":"organization_managed","access_origin":"organization","organization_link_id":TARGET}
        payload = {"organization_id":ORG,"user_id":TARGET,"clients":[row,direct,owned]}
        path = URL+"/members/"+TARGET+"/operational-state"
        env={routes.PILOT_ENV:ORG,"ORGANIZATION_OPERATIONAL_PILOT_IDS":ORG,"COMMERCIAL_ENFORCEMENT_TENANTS":"shop1,shop2"}
        with patch.dict(os.environ,env),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock(return_value=payload)):
            response=self.client.get(path,headers=HEADERS)
            self.assertEqual(response.status_code,200)
            first,second,third=response.json()["clients"]
            codes={p["code"] for p in first["editable_permissions"]}
            self.assertIn("meta.view",codes)
            self.assertIn("social_report.view",codes)
            self.assertNotIn("social_report.generate",codes)
            self.assertNotIn("team.view",codes)
            self.assertNotIn("google.view",codes)
            self.assertNotIn("contract_modules",first)
            self.assertEqual(second["editable_permissions"],[])
            self.assertFalse(second["can_revoke"])
            self.assertEqual(third["editable_permissions"],[])
            self.assertTrue(third["can_revoke"])
        with patch.dict(os.environ,{**env,"ORGANIZATION_OPERATIONAL_PILOT_IDS":""}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock(return_value=payload)):
            self.assertTrue(all(not row["editable_permissions"] and not row["can_revoke"] for row in self.client.get(path,headers=HEADERS).json()["clients"]))

    def test_departments_are_optional_explicit_and_versioned(self):
        path = URL+"/members/"+TARGET+"/companies/shop1/access"
        body = {"action":"edit","expected_member_version":1,"expected_association_version":1,
                "expected_contract_version":2,"expected_link":TARGET,"codes":["meta.view"],"expected_codes":["meta.view"],
                "departments":["Mídia"],"expected_departments":["Social Media"]}
        env={routes.PILOT_ENV:ORG,"ORGANIZATION_OPERATIONAL_PILOT_IDS":ORG,"COMMERCIAL_ENFORCEMENT_TENANTS":"shop1"}
        with patch.dict(os.environ,env),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock(return_value={"status":"active"})) as rpc:
            self.assertEqual(self.client.patch(path,json=body,headers=HEADERS).status_code,200)
            self.assertEqual(rpc.await_args.args[1]["p_departments"],["Mídia"])
            self.assertEqual(rpc.await_args.args[1]["p_expected_departments"],["Social Media"])
            rpc.reset_mock()
            self.assertEqual(self.client.patch(path,json={**body,"expected_departments":None},headers=HEADERS).status_code,422)
            rpc.assert_not_awaited()
