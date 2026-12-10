"""Portfolio isolation: no global catalogue or suspended membership bypass."""
import unittest
from unittest.mock import AsyncMock, patch
import httpx
from services import ig_supabase as sb, tenant, clients, team_admin
from services.client_access import AccessError
from services import request_performance as perf
from routes import studio
from uuid import UUID

UID="fixture-user"
A={"user_id":UID,"client_id":"agency-a1","role":"client_admin","status":"active"}
B={"user_id":UID,"client_id":"agency-a2","role":"viewer","status":"active"}
SUSPENDED={"user_id":UID,"client_id":"mugo","role":"agency_admin","status":"inactive"}
FOREIGN={"user_id":"other-user","client_id":"agency-b1","role":"agency_admin","status":"active"}

class PortfolioTests(unittest.IsolatedAsyncioTestCase):
    async def test_portfolio_filters_suspended_and_foreign_memberships(self):
        with patch.object(sb,"sb_select",AsyncMock(return_value=[A,B,SUSPENDED,FOREIGN])) as select:
            rows=await sb.sb_get_client_membership_roles(UID)
        self.assertEqual(rows,[A,B])
        self.assertEqual(select.await_args.kwargs["filters"],{"user_id":"eq."+UID,"status":"eq.active"})
        with patch.object(clients,"sb_get_client_memberships",AsyncMock(return_value=[A,B,SUSPENDED,FOREIGN])),patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)),patch.object(clients,"sb_select",AsyncMock(return_value=[{"id":cid,"name":cid,"status":"active"} for cid in ("agency-a1","agency-a2","mugo","agency-b1")])):
            result=await clients.list_clients_for_user(UID)
        self.assertEqual([c["client_id"] for c in result["clients"]],["agency-a1","agency-a2"])

    async def test_suspended_global_and_linked_roles_are_not_authority(self):
        with patch.object(tenant,"sb_get_client_memberships",AsyncMock(return_value=[SUSPENDED,{**A,"role":"account_manager","status":"inactive"}])):
            self.assertFalse(await tenant._has_agency_admin_membership(UID))
            self.assertEqual(await tenant._client_role(UID,A["client_id"]),"")

    async def test_exact_lookup_denies_inactive_or_foreign_tenant(self):
        for row in (SUSPENDED,B,None):
            with patch.object(sb,"sb_get_one_by",AsyncMock(return_value=row)) as read:
                with self.assertRaises(PermissionError):
                    await sb.sb_get_client_id_for_user(UID,"mugo")
            self.assertEqual(read.await_args.kwargs["filters"]["status"],"eq.active")
        with patch.object(sb,"sb_get_one_by",AsyncMock(return_value=A)):
            self.assertEqual(await sb.sb_get_client_id_for_user(UID,A["client_id"]),A["client_id"])

    async def test_active_request_fact_does_not_grant_suspended_membership(self):
        _, token=perf.begin("portfolio-fixture")
        try:
            perf.request_value(("memberships",UID),[A,SUSPENDED],store=True)
            with patch.object(sb,"sb_get_one_by",AsyncMock(return_value=None)) as read:
                self.assertEqual(await sb.sb_get_client_id_for_user(UID,A["client_id"]),A["client_id"])
                read.assert_not_awaited()
                with self.assertRaises(PermissionError):
                    await sb.sb_get_client_id_for_user(UID,"mugo")
        finally:
            perf.end(token)

    async def test_schema_cache_error_is_not_legacy_authorization(self):
        request=httpx.Request("GET","https://example.invalid")
        response=httpx.Response(404,json={"code":"PGRST204","message":"status column schema cache"},request=request)
        error=httpx.HTTPStatusError("schema",request=request,response=response)
        with patch.object(sb,"sb_get_one_by",AsyncMock(side_effect=error)) as read:
            with self.assertRaises(httpx.HTTPStatusError):
                await sb.sb_get_client_id_for_user(UID,"mugo")
        self.assertTrue(all(c.args[0]=="client_memberships" for c in read.await_args_list))

    async def test_account_manager_cannot_search_or_link_global_directory(self):
        actor={"user_id":UID,"team":True,"access_total":True,"codes":set()}
        for failure in (None,RuntimeError("unavailable")):
            with patch("services.member_departments.global_department_admin",AsyncMock(return_value=False,side_effect=failure)),patch.object(team_admin,"_admin_request",AsyncMock()) as auth,patch.object(team_admin,"sb_insert",AsyncMock()) as insert,patch.object(team_admin,"_members",AsyncMock()) as members:
                for operation in (team_admin.search_linkable(client_id=A["client_id"],actor=actor,query="fixture"),team_admin.link_existing(client_id=A["client_id"],actor=actor,user_id="11111111-1111-4111-8111-111111111111")):
                    with self.assertRaises(AccessError) as exc:
                        await operation
                    self.assertEqual(exc.exception.status_code,503 if failure else 403)
                auth.assert_not_awaited();insert.assert_not_awaited();members.assert_not_awaited()

    async def test_attachment_write_checks_supported_role_before_staging(self):
        with patch.object(studio,"require_client_role",AsyncMock(return_value=A["client_id"])) as guard,patch.object(studio,"require_user_id",AsyncMock(return_value=UID)),patch("services.mugo_ia.stage_attachment_part",AsyncMock()) as stage:
            await studio.upload_mugo_ia_attachment_part(A["client_id"],UUID("11111111-1111-4111-8111-111111111111"),studio.MugoIAAttachmentPart(data="YQ=="),0,"Bearer fixture")
        self.assertIn("viewer",guard.await_args.kwargs["allowed_roles"])
        self.assertEqual(stage.await_args.args[:2],(A["client_id"],UID))

    async def test_organization_owned_membership_requires_commercial_pilot(self):
        managed={**B,"organization_origin":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}
        for env,expected in (("",[A]),("agency-a1",[A]),("agency-a2",[A,managed])):
            with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":env}),patch.object(sb,"sb_select",AsyncMock(return_value=[A,managed])) as select:
                self.assertEqual(await sb.sb_get_client_membership_roles(UID),expected)
                self.assertIn("organization_origin",select.await_args.kwargs["select"])
            with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":env}),patch.object(sb,"sb_get_one_by",AsyncMock(return_value=managed)) as read:
                if env=="agency-a2":
                    self.assertEqual(await sb.sb_get_client_id_for_user(UID,B["client_id"]),B["client_id"])
                else:
                    with self.assertRaises(PermissionError):
                        await sb.sb_get_client_id_for_user(UID,B["client_id"])
                self.assertIn("organization_origin",read.await_args.kwargs["select"])
        # Request facts cannot keep a managed grant alive when the pilot switch
        # changes, even though normal request-local reuse is preserved.
        _, token=perf.begin("managed-fixture")
        try:
            perf.request_value(("memberships",UID),[A,managed],store=True)
            with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":""}),patch.object(sb,"sb_get_one_by",AsyncMock(return_value=managed)):
                self.assertEqual(await sb.sb_get_client_id_for_user(UID,A["client_id"]),A["client_id"])
                with self.assertRaises(PermissionError):
                    await sb.sb_get_client_id_for_user(UID,B["client_id"])
        finally:
            perf.end(token)

    async def test_organization_provenance_never_grants_global_role(self):
        managed={**B,"organization_origin":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","role":"agency_admin"}
        with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":B["client_id"]}),patch.object(sb,"sb_select",AsyncMock(return_value=[managed])):
            self.assertEqual(await sb.sb_get_client_membership_roles(UID),[])

    async def test_missing_provenance_column_fails_closed_without_legacy_lookup(self):
        request=httpx.Request("GET","https://example.invalid")
        response=httpx.Response(400,json={"code":"42703","message":"column client_memberships.organization_origin does not exist"},request=request)
        error=httpx.HTTPStatusError("schema",request=request,response=response)
        with patch.object(sb,"sb_get_one_by",AsyncMock(side_effect=error)) as read:
            with self.assertRaises(httpx.HTTPStatusError):
                await sb.sb_get_client_id_for_user(UID,B["client_id"])
            self.assertTrue(all(c.args[0]=="client_memberships" and "organization_origin" in c.kwargs["select"] for c in read.await_args_list))
        with patch.object(sb,"sb_select",AsyncMock(side_effect=error)) as read:
            with self.assertRaises(httpx.HTTPStatusError):
                await sb.sb_get_client_membership_roles(UID)
            self.assertTrue(all(c.args[0]=="client_memberships" and "organization_origin" in c.kwargs["select"] for c in read.await_args_list))
