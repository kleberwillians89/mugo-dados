"""Explicit report generation permission: no paid operation from read/edit alone."""
import unittest
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException
from services import team_access as ta, team_admin, tenant
from services.client_access import AccessError

GEN = ta.REPORT_GENERATE
VIEW = "social_report.view"
EDIT = "social_report.edit"


class ReportGenerationPermissionTests(unittest.IsolatedAsyncioTestCase):
    def test_presets_never_authorize_generation_implicitly(self):
        for preset in ta.PRESETS:
            self.assertNotIn(GEN, ta.base_codes(preset))
        for total in (False, True):
            args = dict(status="active", preset="administrador" if total else "gestor", view_all=True, access_total=total)
            self.assertNotIn(GEN, ta.resolve_codes(**args))
            self.assertIn(GEN, ta.resolve_codes(**args, overrides=[(GEN, True)]))
        self.assertNotIn(GEN, ta.resolve_codes(status="active", preset="personalizado", view_all=False, access_total=False, overrides=[(GEN, True)]))
        self.assertIn(GEN, ta.resolve_codes(status="active", preset="personalizado", view_all=False, access_total=False, overrides=[(VIEW, True), (GEN, True)]))
        self.assertNotIn(GEN, ta.resolve_codes(status="inactive", preset="administrador", view_all=True, access_total=True, overrides=[(GEN, True)]))

    def test_only_mugo_or_full_admin_can_grant_or_revoke(self):
        actor = {"team":False,"access_total":False,"codes":{GEN,VIEW,"team.edit"}}
        self.assertEqual(team_admin._opt_in_guard(actor,{VIEW,GEN},set()),{VIEW})
        self.assertEqual(team_admin._opt_in_guard(actor,{VIEW},{GEN}),{VIEW,GEN})
        admin = {**actor,"access_total":True}
        self.assertEqual(team_admin._opt_in_guard(admin,{VIEW,GEN},set()),{VIEW,GEN})
        self.assertEqual(team_admin._opt_in_guard(admin,{VIEW},{GEN}),{VIEW})
        self.assertNotIn(GEN, ta.OPT_IN_CODES)

    async def test_generation_gate_fresh_independent_and_fail_closed(self):
        for codes,status,allowed in [({VIEW,EDIT},"active",False),({VIEW,GEN},"active",True),({GEN},"active",False),({VIEW,GEN},"inactive",False)]:
            with self.subTest(codes=codes,status=status), patch.object(tenant,"require_user_id",AsyncMock(return_value="user")), patch.object(tenant,"resolve_client_id",AsyncMock(return_value="tenant")), patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)), patch.object(tenant,"_has_agency_admin_membership",AsyncMock(return_value=False)), patch.object(ta,"_member_access",AsyncMock(return_value={"role":"viewer","status":status,"codes":codes})) as read:
                if allowed:
                    self.assertEqual(await tenant.require_report_generation("tenant","Bearer fake"),"tenant")
                else:
                    with self.assertRaises(HTTPException) as exc:
                        await tenant.require_report_generation("tenant","Bearer fake")
                    self.assertEqual(exc.exception.status_code,403)
                read.assert_awaited_once_with("tenant","user",fresh=True)

    async def test_generation_permission_revoked_or_database_unavailable(self):
        for failure in (None, RuntimeError("db unavailable")):
            with patch.object(tenant,"require_user_id",AsyncMock(return_value="user")),patch.object(tenant,"resolve_client_id",AsyncMock(return_value="tenant")),patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)),patch.object(tenant,"_has_agency_admin_membership",AsyncMock(return_value=False)),patch.object(ta,"_member_access",AsyncMock(return_value=None,side_effect=failure)):
                with self.assertRaises(HTTPException) as exc:
                    await tenant.require_report_generation("tenant","Bearer fake")
                self.assertEqual(exc.exception.status_code,503 if failure else 403)

    async def test_full_admin_can_only_change_own_generation_grant(self):
        actor={"user_id":"admin","team":False,"access_total":True,"codes":set(ta.TOTAL_CODES)}
        access={"status":"active","role":"client_admin","access_total":True,"view_all":True,"preset":"administrador","codes":set(ta.TOTAL_CODES)}
        args={"client_id":"tenant","actor":actor,"user_id":"admin","preset":"administrador","view_all":True,"access_total":True}
        with patch.object(ta,"_member_access",AsyncMock(return_value=access)),patch.object(team_admin,"sb_upsert",AsyncMock()) as write,patch.object(team_admin,"sb_update",AsyncMock()) as update,patch.object(team_admin,"sb_delete",AsyncMock()) as delete:
            result=await team_admin.update_permissions(**args,codes=ta.TOTAL_CODES|{GEN})
            self.assertIn(GEN,result["codes"])
            self.assertEqual(write.await_args.args[1],[{"client_id":"tenant","user_id":"admin","permission_code":GEN,"granted":True}])
            update.assert_not_awaited()
            await team_admin.update_permissions(**args,codes=ta.TOTAL_CODES)
            self.assertEqual(delete.await_args.kwargs["filters"]["permission_code"],f"eq.{GEN}")
            with self.assertRaises(AccessError):
                await team_admin.update_permissions(**args,codes=ta.TOTAL_CODES-{"team.edit"}|{GEN})
            with self.assertRaises(AccessError):
                await team_admin.update_permissions(**{**args,"access_total":False},codes=ta.TOTAL_CODES)
            self.assertEqual(write.await_count,1)
            update.assert_not_awaited()

    def test_catalog_and_route(self):
        rows=[p for p in ta.CATALOG if p["module"]=="social_report"]
        self.assertEqual({p["code"] for p in rows},{VIEW,EDIT,GEN})
        self.assertEqual(ta.route_module("POST","/api/clients/tenant/studio/social-report/strategic/prepare"),("social_report",GEN))
        self.assertEqual(ta.route_module("PUT","/api/clients/tenant/studio/social-report/strategic/123/note"),("social_report",EDIT))

    async def test_delegated_write_preserves_existing_generation_row(self):
        with patch.object(team_admin,"sb_delete",AsyncMock()) as delete,patch.object(team_admin,"sb_upsert",AsyncMock()) as write:
            await team_admin._save_overrides("tenant","user",[(GEN,True),(VIEW,True)],preserve_report_generation=True)
        self.assertEqual(delete.await_args.kwargs["filters"],{"client_id":"eq.tenant","user_id":"eq.user","permission_code":f"neq.{GEN}"})
        self.assertEqual(write.await_args.args[1],[{"client_id":"tenant","user_id":"user","permission_code":VIEW,"granted":True}])
