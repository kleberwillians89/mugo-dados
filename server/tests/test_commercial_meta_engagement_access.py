"""Existing Meta/Comments read endpoints; real HTTP guards, synthetic loaders."""
import unittest
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
import app as backend
from services import tenant, team_access as ta, ig_engagement as engagement

CID="fictional-a"
UID="fixture-user"
STATE={"client_id":CID,"configured":True,"membership_guard_enabled":True,
       "operation_mode":"independent","module_keys":["meta","engagement"]}
MEMBER={"role":"viewer","status":"active","codes":{"meta.view","engagement.view"}}
META={
    "/api/months":"get_months",
    "/api/dashboard":"get_dashboard",
    "/api/dashboard/organic":"get_dashboard",
    "/api/dashboard/paid":"get_paid_dashboard",
    "/api/campaigns":"list_campaigns",
    "/api/ads":"list_ads",
    "/api/media":"get_media",
    "/api/media/monthly":"get_media_monthly",
}
COMMENTS=("/api/comments",f"/api/clients/{CID}/studio/engagement/comments",
          f"/api/clients/{CID}/studio/engagement/replies")
SUMMARY="/api/dashboard/summary"
ALL=(*META,*COMMENTS,SUMMARY)

class MetaEngagementAccess(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":CID}))
        self.stack.enter_context(patch.object(tenant,"get_user_id_from_bearer",AsyncMock(return_value=UID)))
        self.stack.enter_context(patch("api_support.get_user_id_from_bearer",AsyncMock(return_value=UID)))
        self.stack.enter_context(patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant,"_has_agency_admin_membership",AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant,"sb_get_client_memberships",AsyncMock(return_value=[{"client_id":CID,"role":"viewer"}])))
        async def resolve(uid,requested_client_id=None):
            if requested_client_id!=CID:raise PermissionError("other tenant")
            return CID
        self.stack.enter_context(patch.object(tenant,"sb_get_client_id_for_user",AsyncMock(side_effect=resolve)))
        self.member=self.stack.enter_context(patch.object(ta,"_member_access",AsyncMock(return_value=MEMBER)))
        self.contract=self.stack.enter_context(patch("services.tenant_commercial_config.get_configuration",AsyncMock(return_value=STATE)))
        self.conn=self.stack.enter_context(patch.object(tenant,"sb_get_connection_for_client",AsyncMock(return_value=None)))
        async def cache(**kwargs):return await kwargs["loader"](),False
        self.cache=self.stack.enter_context(patch.object(backend,"get_cached_or_load",AsyncMock(side_effect=cache)))
        self.loaders={}
        for name in sorted(set(META.values())|{"get_comments","get_summary_dashboard"}):
            self.loaders[name]=self.stack.enter_context(patch.object(backend,name,AsyncMock(return_value={"ok":True})))
        for name in ("inbox","get_settings","last_ai_run","replies_by_post","suggest_reply","manual_reply","save_settings"):
            self.loaders[name]=self.stack.enter_context(patch.object(engagement,name,AsyncMock(return_value={})))
        self.client=self.stack.enter_context(TestClient(backend.app))

    def get(self,path,cid=CID,**kwargs):
        return self.client.get(path.replace(CID,cid),params={"client_id":cid,**kwargs},headers={"Authorization":"Bearer fixture"})

    def test_all_twelve_exact_reads_with_both_contracts(self):
        for path in ALL:
            r=self.get(path);self.assertEqual(r.status_code,200,(path,r.text))
        for name,m in self.loaders.items():
            if name in ("suggest_reply","manual_reply","save_settings"):m.assert_not_awaited();continue
            self.assertTrue(m.await_count,name)
            for call in m.await_args_list:self.assertEqual(call.kwargs.get("client_id") or call.args[0],CID,name)

    def test_meta_only_does_not_authorize_comments_or_mixed_summary(self):
        self.contract.return_value={**STATE,"module_keys":["meta"]}
        for path in META:self.assertEqual(self.get(path).status_code,200,path)
        for path in (*COMMENTS,SUMMARY):self.assertEqual(self.get(path).status_code,403,path)
        for name in ("get_comments","inbox","replies_by_post","get_summary_dashboard"):self.loaders[name].assert_not_awaited()

    def test_comments_only_does_not_authorize_meta_or_summary(self):
        self.contract.return_value={**STATE,"module_keys":["engagement"]}
        for path in COMMENTS:self.assertEqual(self.get(path).status_code,200,path)
        for path in (*META,SUMMARY):self.assertEqual(self.get(path).status_code,403,path)
        for name in set(META.values())|{"get_summary_dashboard"}:self.loaders[name].assert_not_awaited()

    def test_permissions_distinct_even_with_both_contracts(self):
        for code,allowed in (("meta.view",set(META)),("engagement.view",set(COMMENTS))):
            self.member.return_value={**MEMBER,"codes":{code}}
            for path in ALL:self.assertEqual(self.get(path).status_code,200 if path in allowed else 403,path)
        self.loaders["get_summary_dashboard"].assert_not_awaited()

    def test_denied_before_cache_or_loaders(self):
        for member in (None,{**MEMBER,"status":"inactive"},{**MEMBER,"codes":set()}):
            self.member.return_value=member
            for path in ALL:self.assertEqual(self.get(path).status_code,403,path)
        self.member.return_value=MEMBER
        for path in ALL:self.assertEqual(self.get(path,"fictional-b").status_code,403,path)
        self.contract.side_effect=RuntimeError("unavailable")
        for path in ALL:self.assertEqual(self.get(path).status_code,503,path)
        self.cache.assert_not_awaited()
        for loader in self.loaders.values():loader.assert_not_awaited()

    def test_other_tenant_connection_stops_before_read(self):
        for path in (*META,"/api/comments",SUMMARY):
            self.assertEqual(self.get(path,connection_id="foreign-connection").status_code,403,path)
        self.conn.assert_awaited_with(CID,"foreign-connection")
        self.cache.assert_not_awaited()
        for loader in self.loaders.values():loader.assert_not_awaited()

    def test_unreviewed_siblings_and_mutations_stay_denied(self):
        base=f"/api/clients/{CID}/studio/engagement"
        for path in (base+"/rules",base+"/direct",f"/api/clients/{CID}/meta/live",
                     "/api/dashboard/executive","/api/notes"):
            self.assertEqual(self.get(path).status_code,403,path)
        for method,path,body in (("PUT",base+"/settings",{}),
             ("POST",base+"/comments/123/suggest",None),
             ("POST",base+"/comments/123/reply",{"text":"fixture"}),
             ("POST",base+"/refresh",None)):
            r=self.client.request(method,path,headers={"Authorization":"Bearer fixture"},**({"json":body} if body is not None else {}))
            self.assertEqual(r.status_code,403,(path,r.text))
        self.cache.assert_not_awaited()
        for loader in self.loaders.values():loader.assert_not_awaited()

    def test_legacy_unchanged(self):
        with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":""}):
            for path in ALL:self.assertEqual(self.get(path).status_code,200,path)
        self.contract.assert_not_awaited()
