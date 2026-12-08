import unittest
from unittest.mock import AsyncMock,patch
from fastapi import HTTPException
from services import independent_support_lifecycle as svc
from services.independent_delegation import _revision
from services.client_access import AccessError
from routes import team
from test_independent_support_admin import fixture
from test_independent_delegation import ACTOR,TARGET


def state(status="active",guarded=True):
    s=fixture()
    s["target"].update(status=status)
    s["membership_guard_enabled"]=guarded
    s["membership_marker"]={"updated_at":"2026-12-08T00:00:00Z","username":None}
    return s


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_supported_changes(self):
        for guarded in (False,True):
            for action,before,after in (("deactivate","active","inactive"),("reactivate","inactive","active"),("remove","inactive",None)):
                s=state(before,guarded)
                output={"client_id":"a","user_id":TARGET,"action":action,"status":after,"account_preserved":True,"explicit_grants_reset":action=="reactivate"}
                rpc=AsyncMock(side_effect=[s,s,output])
                with patch.object(svc,"sb_rpc",rpc):
                    model=await svc.read("a",ACTOR,TARGET)
                    self.assertEqual(model["status"],before)
                    self.assertEqual(await svc.change("a",ACTOR,TARGET,model["revision"],action),output)
                self.assertEqual(rpc.await_args.args[1]["p_expected_state"],s)

    async def test_fail_closed(self):
        for mutate in (lambda s:s.update(actor_internal=False),lambda s:s.update(target_internal=True),
                       lambda s:s.update(client_id="b"),lambda s:s["target"].update(role="client_admin"),
                       lambda s:s["target"].update(access_total=True),lambda s:s["contract"].update(operation_mode="agency_managed")):
            s=state();mutate(s)
            with patch.object(svc,"sb_rpc",AsyncMock(return_value=s)) as rpc:
                with self.assertRaises(AccessError):await svc.change("a",ACTOR,TARGET,_revision(s),"remove")
                self.assertEqual(rpc.await_count,1)
        for revision,action in (("stale","remove"),(_revision(state()),"reactivate")):
            with patch.object(svc,"sb_rpc",AsyncMock(return_value=state())) as rpc:
                with self.assertRaises(AccessError):await svc.change("a",ACTOR,TARGET,revision,action)
                self.assertEqual(rpc.await_count,1)

    async def test_unconfirmed_mutation(self):
        s=state()
        with patch.object(svc,"sb_rpc",AsyncMock(side_effect=[s,{"client_id":"b"}])):
            with self.assertRaises(AccessError) as e:await svc.change("a",ACTOR,TARGET,_revision(s),"remove")
            self.assertEqual(e.exception.code,"SUPPORT_LIFECYCLE_UNCONFIRMED")

    async def test_global_actor_and_explicit_tenant_required(self):
        with patch.object(team,"require_user_id",AsyncMock(return_value=ACTOR)),patch("services.member_departments.global_department_admin",AsyncMock(return_value=False)),patch.object(team,"require_client_read",AsyncMock()) as tenant:
            with self.assertRaises(HTTPException) as exc:
                await team.team_support_lifecycle_read(TARGET,client_id="a",authorization="Bearer fixture")
            self.assertEqual(exc.exception.status_code,403)
            tenant.assert_not_awaited()
            with self.assertRaises(HTTPException) as exc:
                await team.team_support_lifecycle_read(TARGET,client_id=None,authorization="Bearer fixture")
            self.assertEqual(exc.exception.status_code,400)
