"""Exact, dormant editorial read permissions; preserve existing visibility."""
import unittest
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app import _RouteContextMiddleware
from routes import studio
from services import tenant, team_access as ta, studio_calendar as cal, studio_client as client
from services import studio_library as lib, studio_references as refs, studio_comments as comments
from services import studio_approvals as approvals, private_library as private

CID = "fictional-a"
UID = "fixture-user"
ID = "11111111-1111-4111-8111-111111111111"
BASE = "https://fixture.supabase.co"
URL = BASE + "/storage/v1/object/authenticated/studio-assets/studio-library/" + CID + "/a.pdf"
SIGNED = BASE + "/storage/v1/object/sign/studio-assets/studio-library/" + CID + "/a.pdf?token=fixture"
ART = BASE + "/storage/v1/object/public/ig-media/studio-art/" + CID + "/nova/a.jpg"
REF = BASE + "/storage/v1/object/public/ig-media/studio-refs/" + CID + "/a.jpg"
STATE = {"client_id": CID, "configured": True, "operation_mode": "independent",
         "membership_guard_enabled": True, "module_keys": ["social_media"]}
MEMBER = {"role": "viewer", "status": "active", "codes": {"calendar.view", "final_approval.view", "final_approval.edit"}}
PATHS = ("/calendar?month=2027-02", "/library", "/references", f"/calendar/items/{ID}/references",
         f"/calendar/items/{ID}/comments", "/approvals")


class EditorialReadAccess(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict("os.environ", {"COMMERCIAL_ENFORCEMENT_TENANTS": CID,
                                                            "SUPABASE_URL": BASE, "IG_MEDIA_BUCKET": "ig-media"}))
        self.stack.enter_context(patch.object(tenant, "get_user_id_from_bearer", AsyncMock(return_value=UID)))
        self.stack.enter_context(patch("services.platform_admin.is_platform_admin", AsyncMock(return_value=False)))
        self.stack.enter_context(patch("services.member_departments.global_department_admin", AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant, "_has_agency_admin_membership", AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant, "sb_get_client_memberships", AsyncMock(return_value=[{"client_id": CID, "role": "viewer"}])))
        async def resolve(uid, requested_client_id=None):
            if requested_client_id != CID:
                raise PermissionError("other tenant")
            return CID
        self.stack.enter_context(patch.object(tenant, "sb_get_client_id_for_user", AsyncMock(side_effect=resolve)))
        self.member = self.stack.enter_context(patch.object(ta, "_member_access", AsyncMock(return_value=MEMBER)))
        self.contract = self.stack.enter_context(patch("services.tenant_commercial_config.get_configuration", AsyncMock(return_value=STATE)))
        self.item = {"id": ID, "client_id": CID, "status": "aprovado", "art_url": ART, "title": "Pauta",
                     "ai_suggestion": "internal", "creative_direction": "internal"}
        self.cal = self.stack.enter_context(patch.object(cal, "sb_select", AsyncMock(return_value=[self.item, {**self.item, "status": "rascunho", "id": "hidden"}])))
        self.open = self.stack.enter_context(patch.object(client, "sb_select", AsyncMock(return_value=[])))
        self.library_row = {"id": ID, "client_id": CID, "kind": "arquivo", "mime_type": "application/pdf", "url": URL, "created_by": UID}
        self.lib = self.stack.enter_context(patch.object(lib, "sb_select", AsyncMock(return_value=[self.library_row])))
        self.sign = self.stack.enter_context(patch.object(private, "sign_many", AsyncMock(return_value={URL: SIGNED})))
        self.refs = self.stack.enter_context(patch.object(refs, "sb_select", AsyncMock(return_value=[{"id": ID, "kind": "arte", "url": REF, "author_id": UID}])))
        async def comment_read(table, **kwargs):
            return [self.item] if table == cal.ITEMS_TABLE else [{"id": ID, "body": "OK"}]
        self.comments = self.stack.enter_context(patch.object(comments, "sb_select", AsyncMock(side_effect=comment_read)))
        self.requests = self.stack.enter_context(patch.object(approvals, "sb_select", AsyncMock(side_effect=lambda *a,**k: [
            {"id": ID, "item_ids": [ID], "status": "aberto", "expires_at": (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()}])))
        app = FastAPI()
        app.include_router(studio.router)
        app.add_middleware(_RouteContextMiddleware)
        self.client = self.stack.enter_context(TestClient(app))

    def get(self, path, cid=CID):
        return self.client.get(f"/api/clients/{cid}/studio"+path, headers={"Authorization":"Bearer fixture"})

    def assert_no_reads(self):
        for m in (self.cal,self.open,self.lib,self.sign,self.refs,self.comments,self.requests):
            m.assert_not_awaited()

    def test_existing_visibility_and_private_library(self):
        for path in PATHS:
            r=self.get(path)
            self.assertEqual(r.status_code,200,r.text)
        r=self.get(PATHS[0]).json()["items"]
        self.assertEqual(len(r),1)
        self.assertNotIn("ai_suggestion",r[0])
        self.assertNotIn("creative_direction",r[0])
        r=self.get("/library")
        self.assertEqual(r.json()["items"][0]["url"],SIGNED)
        self.assertEqual(r.headers["Cache-Control"],"private, no-store")
        self.assertTrue(r.json()["items"][0]["can_delete"])
        self.assertEqual(self.library_row["url"],URL)
        self.assertNotIn("author_id",self.get("/references").json()["references"][0])
        for m in (self.cal,self.lib,self.refs,self.comments,self.requests):
            for call in m.await_args_list:
                self.assertEqual(call.kwargs["filters"]["client_id"],"eq."+CID)

    def test_uncontracted_or_inactive_or_other_tenant_denies_before_read(self):
        for path in PATHS:
            self.assertEqual(self.get(path,"fictional-b").status_code,403)
        for member, modules in (({**MEMBER,"status":"inactive"},["social_media"]),(MEMBER,["planning"]),({**MEMBER,"codes":set()},["social_media"])):
            self.member.return_value=member
            self.contract.return_value={**STATE,"module_keys":modules}
            for path in PATHS:
                self.assertEqual(self.get(path).status_code,403,path)
        self.assert_no_reads()

    def test_final_approval_only_does_not_grant_calendar_or_library(self):
        self.member.return_value={**MEMBER,"codes":{"final_approval.view","final_approval.edit"}}
        for path in PATHS:
            self.assertEqual(self.get(path).status_code,200 if path.endswith("/comments") else 403,path)
        self.lib.assert_not_awaited()
        self.sign.assert_not_awaited()

    def test_hidden_post_and_inconsistent_media_fail_closed(self):
        self.item["status"]="rascunho"
        for path in (f"/calendar/items/{ID}/references",f"/calendar/items/{ID}/comments"):
            self.assertEqual(self.get(path).status_code,404)
        self.refs.assert_not_awaited()
        self.item["status"]="aprovado"
        self.item["art_url"]=ART.replace(CID,"fictional-b")
        self.assertEqual(self.get(PATHS[0]).status_code,503)
        self.lib.return_value=[{**self.library_row,"url":URL.replace(CID,"fictional-b")}]
        self.assertEqual(self.get("/library").status_code,503)
        self.sign.assert_not_awaited()
        self.refs.return_value=[{"id":ID,"kind":"arte","url":REF.replace(CID,"fictional-b")}]
        self.assertEqual(self.get("/references").status_code,503)

    def test_unreviewed_writes_pipeline_and_ai_not_granted(self):
        self.assertEqual(self.get("/approvals/pipeline?month=2027-02").status_code,403)
        for path, body in (("/library/upload-url",{"content_type":"application/pdf"}),("/library/learn",{}),
                           ("/calendar/generate",{"month":"2027-02"}),("/references/upload",{"content_type":"image/png"})):
            r=self.client.post(f"/api/clients/{CID}/studio"+path,json=body,headers={"Authorization":"Bearer fixture"})
            self.assertEqual(r.status_code,403,r.text)
        self.assert_no_reads()

    def test_fresh_contract_failure_before_private_signing(self):
        self.contract.side_effect=[STATE, {**STATE,"module_keys":[]}]
        self.assertEqual(self.get("/library").status_code,403)
        self.sign.assert_not_awaited()

    def test_legacy_reads_still_use_existing_gate(self):
        with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":""}):
            for path in PATHS:
                self.assertEqual(self.get(path).status_code,200,path)
        self.contract.assert_not_awaited()
