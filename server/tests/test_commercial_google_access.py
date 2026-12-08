"""Existing Google endpoints and scoped cross-source investment, no live calls."""
import unittest
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app import _RouteContextMiddleware
from routes import google
from services import commercial_access as ca, team_access as ta, tenant, ga4_reporting as gr, ga4_attribution as attr
from services.ga4_connections import GA4ConnectionContext
from services.google_ads import GoogleAdsContext

CID="fictional-a"
UID="fixture-user"
STATE={"client_id":CID,"configured":True,"membership_guard_enabled":True,"operation_mode":"independent","module_keys":["google"]}
MEMBER={"role":"viewer","status":"active","codes":{"google.view","meta.view"}}
PATHS=("ga4/report","ga4/campaigns","ga4/channels","ga4/events","ads/report")

class GoogleRouteAccess(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":CID}))
        self.stack.enter_context(patch.object(tenant,"get_user_id_from_bearer",AsyncMock(return_value=UID)))
        self.stack.enter_context(patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant,"_has_agency_admin_membership",AsyncMock(return_value=False)))
        self.stack.enter_context(patch("services.member_departments.global_department_admin",AsyncMock(return_value=False)))
        async def resolve(uid,requested_client_id=None):
            if requested_client_id!=CID:raise PermissionError("other tenant")
            return CID
        self.stack.enter_context(patch.object(tenant,"sb_get_client_id_for_user",AsyncMock(side_effect=resolve)))
        self.member=self.stack.enter_context(patch.object(ta,"_member_access",AsyncMock(return_value=MEMBER)))
        self.contract=self.stack.enter_context(patch("services.tenant_commercial_config.get_configuration",AsyncMock(return_value=STATE)))
        self.ga4=self.stack.enter_context(patch.object(google,"resolve_ga4_connection_context",AsyncMock(return_value=GA4ConnectionContext(CID,"123","ga4-fixture","oauth"))))
        self.ads=self.stack.enter_context(patch.object(google,"resolve_google_ads_context",AsyncMock(return_value=GoogleAdsContext(CID,"ads-fixture","321",None))))
        self.loaders={}
        for path,name in zip(PATHS,("build_ga4_report","build_ga4_campaigns_report","build_ga4_channels_report","build_ga4_events_report","build_google_ads_report")):
            self.loaders[path]=self.stack.enter_context(patch.object(google,name,AsyncMock(return_value={"ok":True})))
        self.sync=self.stack.enter_context(patch.object(google,"sync_google_ads",AsyncMock()))
        app=FastAPI();app.include_router(google.router);app.add_middleware(_RouteContextMiddleware)
        self.client=self.stack.enter_context(TestClient(app))

    def get(self,path,cid=CID):
        return self.client.get("/api/google/"+path,params={"client_id":cid,"start":"2026-11-01","end":"2026-11-30"})

    def test_all_five_routes_authorize_google_and_only_google_source(self):
        for path in PATHS:
            r=self.get(path);self.assertEqual(r.status_code,200,r.text)
            kwargs=self.loaders[path].await_args.kwargs
            self.assertEqual(kwargs["client_id"],CID)
            if path in ("ga4/report","ga4/campaigns"):
                self.assertIs(kwargs["include_meta"],False)
            else:
                self.assertNotIn("include_meta",kwargs)

    def test_meta_requires_both_contract_and_view(self):
        self.contract.return_value={**STATE,"module_keys":["google","meta"]}
        for path in ("ga4/report","ga4/campaigns"):
            self.assertEqual(self.get(path).status_code,200)
            self.assertNotIn("include_meta",self.loaders[path].await_args.kwargs)
        self.member.return_value={**MEMBER,"codes":{"google.view"}}
        for path in ("ga4/report","ga4/campaigns"):
            self.assertEqual(self.get(path).status_code,200)
            self.assertIs(self.loaders[path].await_args.kwargs["include_meta"],False)

    def test_missing_permissions_contract_membership_or_other_tenant_denies_before_source(self):
        for member,state in ((None,STATE),({**MEMBER,"status":"inactive"},STATE),
                             ({**MEMBER,"codes":{"meta.view"}},STATE),(MEMBER,{**STATE,"module_keys":["meta"]})):
            self.member.return_value=member;self.contract.return_value=state
            for path in PATHS:self.assertEqual(self.get(path).status_code,403)
        self.member.return_value=MEMBER;self.contract.return_value=STATE
        for path in PATHS:self.assertEqual(self.get(path,"fictional-b").status_code,403)
        self.ga4.assert_not_awaited();self.ads.assert_not_awaited()
        for loader in self.loaders.values():loader.assert_not_awaited()

    def test_no_sync_and_unavailable_configuration_denies(self):
        r=self.client.post("/api/google/ads/sync",params={"client_id":CID})
        self.assertEqual(r.status_code,403);self.sync.assert_not_awaited()
        self.contract.side_effect=RuntimeError("unavailable")
        for path in PATHS:self.assertEqual(self.get(path).status_code,503)
        self.ga4.assert_not_awaited();self.ads.assert_not_awaited()

    def test_fresh_source_recheck_denies_revocation(self):
        self.member.side_effect=[MEMBER,{**MEMBER,"status":"inactive"}]
        r=self.get("ga4/report")
        self.assertEqual(r.status_code,403,r.text)
        self.loaders["ga4/report"].assert_not_awaited()

    def test_legacy_unchanged(self):
        with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":""}):
            for path in PATHS:
                self.assertEqual(self.get(path).status_code,200)
                self.assertNotIn("include_meta",self.loaders[path].await_args.kwargs)
        self.contract.assert_not_awaited()

class SourceScopeTests(unittest.IsolatedAsyncioTestCase):
    async def test_restricted_reports_skip_meta_read_and_keep_existing_nulls(self):
        rows=[{"campaign_name":"Google fixture","source":"google","medium":"cpc","source_medium":"google / cpc","sessions":10,"purchase_revenue":100},
              {"campaign_name":"Meta fixture","source":"facebook","medium":"paid","source_medium":"facebook / paid","sessions":20,"purchase_revenue":200}]
        period=gr.resolve_ga4_report_period(start="2026-11-01",end="2026-11-30",days=30)
        with patch.object(gr,"_ga4_period_rows",AsyncMock(return_value={"campaigns":rows,"channels":[],"events":[]})),patch.object(gr,"_select_ga4_daily_rows",AsyncMock(return_value=[])),patch.object(attr,"_google_ads_spend",AsyncMock(return_value={"Google fixture":25})) as g,patch.object(attr,"_meta_spend",AsyncMock(return_value={"Meta fixture":75})) as m:
            for loader,key in ((gr.build_ga4_report,"campaigns"),(gr.build_ga4_campaigns_report,"items")):
                result=await loader(client_id=CID,property_id="123",period=period,include_meta=False)
                byname={i["campaign_name"]:i for i in result[key]}
                self.assertEqual(byname["Google fixture"]["investment"],25)
                self.assertEqual(byname["Google fixture"]["roas"],4)
                self.assertEqual(byname["Meta fixture"]["purchase_revenue"],200)
                for field in ("investment","investment_source","roas"):self.assertIsNone(byname["Meta fixture"][field])
            self.assertEqual(g.await_count,2);m.assert_not_awaited()
            result=await gr.build_ga4_campaigns_report(client_id=CID,property_id="123",period=period)
            self.assertEqual(next(i for i in result["items"] if i["campaign_name"]=="Meta fixture")["investment"],75)
            m.assert_awaited_once()
