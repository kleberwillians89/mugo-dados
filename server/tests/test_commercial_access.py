"""Dormant commercial pilot: membership first, no new individual rights."""
import unittest
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException
from types import SimpleNamespace
from services import commercial_access as ca, tenant, team_access as ta
from routes import team

STATE={"client_id":"a","configured":True,"membership_guard_enabled":True,"operation_mode":"independent","module_keys":["reports","crm"]}
MEMBER={"role":"client_admin","status":"active","access_total":True,"codes":{"social_report.view","social_report.generate","team.view","google.view"}}

class CommercialRouteTests(unittest.TestCase):
    def test_separate_shared_permission_modules(self):
        for path,required in [
            ("/api/customers","crm"),("/api/email/campaigns","email_marketing"),
            ("/api/clients/a/sales-by-origin","crm"),("/api/clients/a/whatsapp/inbox","whatsapp"),
            ("/api/clients/a/benchmark/overview","benchmark"),("/api/clients/a/studio/clipping","clipping"),
            ("/api/clients/a/studio/social-report/strategic/prepare","reports"),
            ("/api/clients/a/studio/monthly-report/2026-11","reports"),
            ("/api/clients/a/studio/matrix","social_media"),
            ("/api/clients/a/studio/ads","media"),
            ("/api/google/ga4/report","google"),("/api/shopify/report","ecommerce")]:
            self.assertEqual(ca.route_requirement("POST",path),(required,),path)
    def test_basic_and_cross_product_and_unknown(self):
        for path in ["/api/team/me","/api/team/members","/api/clients/a/studio/briefs","/api/clients/a/crm/tasks"]:
            self.assertEqual(ca.route_requirement("GET",path),())
        self.assertEqual(ca.route_requirement("POST","/api/clients/a/studio/documents/d/email"),("social_media","email_marketing"))
        self.assertEqual(ca.route_requirement("POST","/api/relationship/contacts/sync-whatsapp"),("crm","whatsapp"))
        self.assertIsNone(ca.route_requirement("GET","/api/clients/a/intel/digest/crm"))
        self.assertIsNone(ca.route_requirement("GET","/api/dashboard/executive"))
        self.assertIsNone(ca.route_requirement("GET","/api/new-product"))

class CommercialGuardTests(unittest.IsolatedAsyncioTestCase):
    async def check(self,path,*,client="a",state=STATE,member=MEMBER,allowed=True,status=403,env="a"):
        token=ta.REQUEST_ROUTE.set(("GET",path))
        # Supply only actual reviewed endpoint identity, not a URL-based guess.
        endpoints={"/api/team/me":team.team_me,"/api/team/members":team.team_members}
        from routes import google
        endpoints["/api/google/ga4/hourly"]=google.ga4_hourly
        route=SimpleNamespace(path=path, endpoint=endpoints.get(path))
        scope_token=ca.REQUEST_SCOPE.set({"method":"GET","route":route})
        try:
            with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":env}),patch.object(ta,"_member_access",AsyncMock(return_value=member)) as membership,patch("services.tenant_commercial_config.get_configuration",AsyncMock(return_value=state)) as read:
                if allowed:
                    await ca.enforce(client,"user")
                else:
                    with self.assertRaises(HTTPException) as exc:
                        await ca.enforce(client,"user")
                    self.assertEqual(exc.exception.status_code,status)
                if client not in env.split(","):
                    membership.assert_not_awaited()
                    read.assert_not_awaited()
        finally:
            ca.REQUEST_SCOPE.reset(scope_token)
            ta.REQUEST_ROUTE.reset(token)
    async def test_legacy_does_not_read_or_restrict(self):
        await self.check("/api/unmapped",env="")
        await self.check("/api/unmapped",client="b")
    async def test_pilot_does_not_expand_access(self):
        await self.check("/api/clients/a/studio/social-report/strategic/prepare",allowed=False)
        await self.check("/api/google/ga4/hourly",state={**STATE,"module_keys":["google"]})
        await self.check("/api/google/ga4/hourly",state={**STATE,"module_keys":["google"]},member={**MEMBER,"codes":set()},allowed=False)
        await self.check("/api/email/campaigns",allowed=False)
        await self.check("/api/clients/a/whatsapp",allowed=False)
        await self.check("/api/relationship/contacts/sync-whatsapp",allowed=False)
        await self.check("/api/clients/a/studio/mugo-ia",allowed=False)
        await self.check("/api/unmapped",allowed=False)
    async def test_empty_contract_allows_basic_only(self):
        state={**STATE,"module_keys":[]}
        await self.check("/api/team/me",state=state)
        await self.check("/api/clients/a/crm/tasks",state=state,allowed=False)
        await self.check("/api/customers",state=state,allowed=False)
    async def test_explicit_managed_preserves_legacy(self):
        await self.check("/api/unmapped",state={**STATE,"operation_mode":"agency_managed"})
    async def test_inactive_missing_or_unavailable_denies(self):
        await self.check("/api/team/me",member=None,allowed=False)
        await self.check("/api/team/me",member={**MEMBER,"status":"inactive"},allowed=False)
        await self.check("/api/team/me",state={**STATE,"membership_guard_enabled":False},allowed=False,status=503)
        await self.check("/api/team/me",state={**STATE,"configured":False},allowed=False,status=503)
        await self.check("/api/team/me",state={**STATE,"client_id":"b"},allowed=False,status=503)
        await self.check("/api/team/me",state={**STATE,"module_keys":["unknown"]},allowed=False,status=503)
        with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":"a"}),patch("services.tenant_commercial_config.get_configuration",AsyncMock(side_effect=RuntimeError("unavailable"))):
            with self.assertRaises(HTTPException) as exc:
                await ca.contract_for("a")
            self.assertEqual(exc.exception.status_code,503)
    async def test_linked_mugo_manager_only_when_active(self):
        await self.check("/api/unmapped",member={**MEMBER,"role":"account_manager"})
        await self.check("/api/unmapped",member={**MEMBER,"role":"account_manager","status":"inactive"},allowed=False)
    async def test_resolve_membership_before_commercial_gate(self):
        with patch.object(tenant,"require_user_id",AsyncMock(return_value="user")),patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)),patch.object(tenant,"_has_agency_admin_membership",AsyncMock(return_value=False)),patch.object(tenant,"sb_get_client_id_for_user",AsyncMock(side_effect=PermissionError("other tenant"))),patch.object(ca,"enforce",AsyncMock()) as guard:
            with self.assertRaises(HTTPException) as exc:
                await tenant.resolve_client_id("b","Bearer fixture")
            self.assertEqual(exc.exception.status_code,403)
            guard.assert_not_awaited()
        with patch.object(tenant,"require_user_id",AsyncMock(return_value="user")),patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)),patch.object(tenant,"_has_agency_admin_membership",AsyncMock(return_value=False)),patch.object(tenant,"sb_get_client_id_for_user",AsyncMock(return_value="a")),patch.object(ca,"enforce",AsyncMock(side_effect=HTTPException(403,"commercial denied"))) as guard:
            with self.assertRaises(HTTPException) as exc:
                await tenant.resolve_client_id("a","Bearer fixture")
            self.assertEqual(exc.exception.status_code,403)
            guard.assert_awaited_once_with("a","user")
    async def test_global_admin_bypasses_commercial_gate(self):
        with patch.object(tenant,"require_user_id",AsyncMock(return_value="admin")),patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=True)),patch.object(tenant,"_client_known",return_value=True),patch.object(ca,"enforce",AsyncMock()) as guard:
            self.assertEqual(await tenant.resolve_client_id("a","Bearer fixture"),"a")
            guard.assert_not_awaited()
    async def test_team_me_contract_is_additional_not_new_rights(self):
        with patch.object(team,"require_client_read",AsyncMock(return_value="a")),patch.object(team,"require_user_id",AsyncMock(return_value="user")),patch.object(team,"is_agency_user",AsyncMock(return_value=False)),patch.object(ta,"_member_access",AsyncMock(return_value=MEMBER)),patch.object(ca,"contract_for",AsyncMock(return_value={"enforced":True,"module_keys":["reports"]})):
            result=await team.team_me(client_id="a",x_client_id=None,authorization="Bearer fixture")
            self.assertEqual(result["commercial"]["module_keys"],["reports"])
            self.assertEqual(set(result["codes"]),MEMBER["codes"]-{"google.view"})


    async def test_new_sibling_and_changed_handler_not_inherited(self):
        for method,path,endpoint in [
            ("POST","/api/team/me",team.team_me),
            ("GET","/api/team/new",team.team_me),
            ("GET","/api/team/me",team.team_members),
        ]:
            token=ca.REQUEST_SCOPE.set({"method":method,"route":SimpleNamespace(path=path,endpoint=endpoint)})
            try:
                self.assertIsNone(ca.matched_requirement())
            finally:
                ca.REQUEST_SCOPE.reset(token)

    async def test_personal_aggregates_exclude_only_pilot_local_accounts(self):
        with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":"a"}),patch("services.tenant_commercial_config.get_configuration",AsyncMock(return_value=STATE)):
            self.assertTrue(await ca.exclude_unreviewed_aggregate("a","client_admin"))
            self.assertFalse(await ca.exclude_unreviewed_aggregate("b","client_admin"))
            self.assertFalse(await ca.exclude_unreviewed_aggregate("a","platform_admin"))
        with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":"a"}),patch("services.tenant_commercial_config.get_configuration",AsyncMock(side_effect=RuntimeError("unavailable"))):
            self.assertTrue(await ca.exclude_unreviewed_aggregate("a","viewer"))


class MatchedRouteIntegrationTests(unittest.TestCase):
    def test_actual_fastapi_route_identity_inside_handler(self):
        from fastapi import FastAPI, APIRouter
        from fastapi.testclient import TestClient
        from app import _RouteContextMiddleware
        fixture=FastAPI()
        router=APIRouter(prefix="/fixture")
        @router.get("/{item}")
        async def endpoint(item: str):
            return {"allowed":ca.matched_requirement() is not None}
        fixture.include_router(router)
        fixture.add_middleware(_RouteContextMiddleware)
        key=("GET","/fixture/{item}",endpoint.__module__,endpoint.__name__)
        with patch.dict(ca.REVIEWED_ROUTES,{key:((),())},clear=True),TestClient(fixture) as client:
            self.assertEqual(client.get("/fixture/a").json(),{"allowed":True})
        self.assertIsNone(ca.REQUEST_SCOPE.get())
