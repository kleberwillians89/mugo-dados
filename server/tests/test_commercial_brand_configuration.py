"""Exact existing config endpoints; no paid AI, no new module grant."""
import unittest
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app import _RouteContextMiddleware
from routes import studio, intelligence
from services import commercial_access as ca, team_access as ta, tenant, studio_calendar, business_context

CID = "fictional-a"
UID = "fixture-user"
ADMIN = {"role":"client_admin","status":"active","preset":"administrador",
         "access_total":True,"view_all":True,"codes":set(ta.TOTAL_CODES)}
CONTRACT = {"client_id":CID,"configured":True,"membership_guard_enabled":True,
            "operation_mode":"independent","module_keys":[]}
PROFILE = "/api/clients/" + CID + "/studio/brand-profile"
CONTEXT = "/api/intelligence/business-context?client_id=" + CID

class ConfigurationRoutes(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":CID}))
        self.stack.enter_context(patch.object(tenant,"get_user_id_from_bearer",AsyncMock(return_value=UID)))
        self.stack.enter_context(patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant,"_has_agency_admin_membership",AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant,"sb_get_client_memberships",AsyncMock(return_value=[{"client_id":CID,"role":"client_admin"}])))
        async def resolve(uid,requested_client_id=None):
            if requested_client_id!=CID:raise PermissionError("other tenant")
            return CID
        self.stack.enter_context(patch.object(tenant,"sb_get_client_id_for_user",AsyncMock(side_effect=resolve)))
        self.member=self.stack.enter_context(patch.object(ta,"_member_access",AsyncMock(return_value=ADMIN)))
        self.contract=self.stack.enter_context(patch("services.tenant_commercial_config.get_configuration",AsyncMock(return_value=CONTRACT)))
        self.profile_read=self.stack.enter_context(patch.object(studio_calendar,"sb_select",AsyncMock(return_value=[{"client_id":CID,"profile":{"tone_of_voice":"simples","unknown":"excluded"}}])))
        self.context_read=self.stack.enter_context(patch.object(business_context,"sb_select",AsyncMock(return_value=[{"client_id":CID,"segment":"salão","unknown":"excluded"}])))
        self.profile_write=self.stack.enter_context(patch.object(studio_calendar,"sb_upsert",AsyncMock()))
        self.context_write=self.stack.enter_context(patch.object(business_context,"sb_upsert",AsyncMock()))
        self.stack.enter_context(patch("services.brand_knowledge._invalidate_brand"))
        app=FastAPI();app.include_router(studio.router);app.include_router(intelligence.router)
        app.add_middleware(_RouteContextMiddleware)
        self.client=self.stack.enter_context(TestClient(app))

    def test_admin_can_use_existing_configuration_without_optional_modules(self):
        r=self.client.get(PROFILE);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["profile"]["tone_of_voice"],"simples")
        self.assertNotIn("unknown",r.json()["profile"])
        r=self.client.get(CONTEXT);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["context"]["segment"],"salão")
        self.assertNotIn("unknown",r.json()["context"])
        r=self.client.put(PROFILE,json={"tone_of_voice":"acolhedor"});self.assertEqual(r.status_code,200,r.text)
        r=self.client.put(CONTEXT,json={"segment":"beleza","client_id":"fictional-b","updated_by":"other"});self.assertEqual(r.status_code,200,r.text)
        for m in (self.profile_read,self.context_read):
            self.assertEqual(m.await_args.kwargs["filters"],{"client_id":"eq."+CID})
        for m in (self.profile_write,self.context_write):
            row=m.await_args.args[1][0]
            self.assertEqual((row["client_id"],row["updated_by"]),(CID,UID))

    def test_inactive_and_delegated_managers_cannot_access_full_configuration(self):
        for member in (None,{**ADMIN,"status":"inactive"},{**ADMIN,"role":"viewer"},
                       {**ADMIN,"access_total":False},{**ADMIN,"view_all":False},
                       {**ADMIN,"preset":"personalizado"},{**ADMIN,"codes":{"team.view"}}):
            self.member.return_value=member
            for method,url in (("GET",PROFILE),("GET",CONTEXT),("PUT",PROFILE),("PUT",CONTEXT)):
                r=self.client.request(method,url,**({"json":{}} if method=="PUT" else {}))
                self.assertEqual(r.status_code,403,r.text)
        for m in (self.profile_read,self.context_read,self.profile_write,self.context_write):m.assert_not_awaited()

    def test_wrong_tenant_and_unreviewed_siblings_deny_before_data(self):
        for url in (PROFILE.replace(CID,"fictional-b"),CONTEXT.replace(CID,"fictional-b")):
            self.assertEqual(self.client.get(url).status_code,403)
        self.assertEqual(self.client.post(PROFILE+"/suggest",json={}).status_code,403)
        self.assertEqual(self.client.post("/api/intelligence/business-context/suggest?client_id="+CID).status_code,403)
        for m in (self.profile_read,self.context_read,self.profile_write,self.context_write):m.assert_not_awaited()

    def test_contract_failure_denies(self):
        self.contract.side_effect=RuntimeError("unavailable")
        self.assertEqual(self.client.get(PROFILE).status_code,503)
        self.assertEqual(self.client.put(CONTEXT,json={}).status_code,503)
        self.profile_read.assert_not_awaited();self.context_write.assert_not_awaited()

    def test_legacy_preserves_existing_guard_and_configuration(self):
        with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":""}):
            self.assertEqual(self.client.get(PROFILE).status_code,200)
            self.assertEqual(self.client.put(CONTEXT,json={"segment":"beleza"}).status_code,200)
        self.contract.assert_not_awaited()

    def test_no_brand_ai_group_is_granted(self):
        from services.commercial_delegation import project_codes
        self.assertNotIn("brand_ai.edit",project_codes([],ADMIN["codes"]))
        self.assertNotIn("brand_ai.view",project_codes([],ADMIN["codes"]))
        self.assertEqual(len(ca.LOCAL_ADMIN_CONFIGURATION_ROUTES),4)
