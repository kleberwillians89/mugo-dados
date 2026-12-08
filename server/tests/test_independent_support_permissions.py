import unittest
from unittest.mock import AsyncMock,patch
from fastapi import HTTPException
from services import independent_support_permissions as svc
from services.independent_delegation import _revision
from services.client_access import AccessError
from routes import team
from test_independent_support_admin import fixture
from test_independent_delegation import ACTOR,TARGET


def state(admin=False,guarded=True):
    s=fixture();s["membership_guard_enabled"]=guarded
    s["membership_marker"]={"updated_at":"2026-12-08T00:00:00Z","username":None}
    s["contract"]["module_keys"]=["reports"]
    s["target"].update(role="client_admin" if admin else "viewer",access_total=admin,view_all=admin,
                       permission_preset="administrador" if admin else "personalizado",overrides={})
    return s


class SupportPermissionsTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_paid_right_for_reviewed_contract(self):
        for guarded in (False,True):
            for admin in (False,True):
                s=state(admin,guarded)
                wanted=["social_report.generate"] if admin else ["social_report.generate","social_report.view"]
                rpc=AsyncMock(side_effect=[s,s,{"client_id":"a","user_id":TARGET,"admin_special":admin,"codes":wanted}])
                with patch.object(svc,"sb_rpc",rpc):
                    model=await svc.read("a",ACTOR,TARGET)
                    self.assertEqual(model["admin_special"],admin)
                    self.assertNotIn("brand_ai.view",model["eligible_codes"])
                    self.assertNotIn("social_report.generate",model["codes"])
                    self.assertEqual((await svc.save("a",ACTOR,TARGET,model["revision"],wanted))["codes"],wanted)
                self.assertEqual(rpc.await_args.args[1]["p_expected_state"],s)

    async def test_denied_selections(self):
        for admin,codes in ((False,["social_report.generate"]),(False,["google.view"]),
                            (False,["team.edit"]),(False,["team.view","team.view"]),
                            (True,["team.view"]),(True,["social_media.view"])):
            s=state(admin)
            with patch.object(svc,"sb_rpc",AsyncMock(return_value=s)) as rpc:
                with self.assertRaises(AccessError):await svc.save("a",ACTOR,TARGET,_revision(s),codes)
                self.assertEqual(rpc.await_count,1)

    async def test_denied_target_actor_or_stale_revision(self):
        for mutate in (lambda s:s.update(actor_internal=False),lambda s:s.update(target_internal=True),
                       lambda s:s.update(client_id="b"),lambda s:s["target"].update(status="inactive"),
                       lambda s:s["target"].update(role="viewer",access_total=True),lambda s:s["contract"].update(operation_mode="agency_managed")):
            s=state();mutate(s)
            with patch.object(svc,"sb_rpc",AsyncMock(return_value=s)) as rpc:
                with self.assertRaises(AccessError):await svc.save("a",ACTOR,TARGET,_revision(s),[])
                self.assertEqual(rpc.await_count,1)
        with patch.object(svc,"sb_rpc",AsyncMock(return_value=state())) as rpc:
            with self.assertRaises(AccessError):await svc.save("a",ACTOR,TARGET,"stale",[])
            self.assertEqual(rpc.await_count,1)

    async def test_route_requires_global_authority_and_explicit_tenant(self):
        with patch.object(team,"require_user_id",AsyncMock(return_value=ACTOR)),patch("services.member_departments.global_department_admin",AsyncMock(return_value=False)),patch.object(team,"require_client_read",AsyncMock()) as tenant:
            with self.assertRaises(HTTPException) as exc:
                await team.team_support_permissions_read(TARGET,client_id="a",authorization="Bearer fixture")
            self.assertEqual(exc.exception.status_code,403)
            tenant.assert_not_awaited()
            with self.assertRaises(HTTPException) as exc:
                await team.team_support_permissions_read(TARGET,client_id=None,authorization="Bearer fixture")
            self.assertEqual(exc.exception.status_code,400)
