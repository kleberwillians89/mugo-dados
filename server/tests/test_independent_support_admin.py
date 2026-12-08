import unittest
from unittest.mock import AsyncMock,patch
from fastapi import HTTPException
from services import independent_support_admin as svc
from services.independent_delegation import _revision
from services.client_access import AccessError
from routes import team
from test_independent_delegation import ACTOR,TARGET,state,row

def fixture():
    s=state()
    s["actor_internal"]=True
    s["actor"]=None
    s["membership_guard_enabled"]=False
    return s

class SupportTests(unittest.IsolatedAsyncioTestCase):
    async def test_preparation_and_guarded_support(self):
        for guarded in (False,True):
            s=fixture();s["membership_guard_enabled"]=guarded
            rpc=AsyncMock(side_effect=[s,s,{"client_id":"a","user_id":TARGET,"role":"client_admin","access_total":True,"explicit_grants_reset":True}])
            with patch.object(svc,"sb_rpc",rpc):
                model=await svc.read("a",ACTOR,TARGET)
                self.assertEqual(model["role"],"viewer")
                self.assertFalse(model["canonical_admin"])
                await svc.change("a",ACTOR,TARGET,model["revision"],"promote")
            self.assertEqual(rpc.await_args.args[1]["p_expected_state"],s)

    async def test_fails_closed(self):
        for change in [lambda s:s.update(actor_internal=False),lambda s:s.update(target_internal=True),
                       lambda s:s.update(client_id="b"),lambda s:s["target"].update(status="inactive"),
                       lambda s:s["contract"].update(operation_mode="agency_managed")]:
            s=fixture();change(s)
            with patch.object(svc,"sb_rpc",AsyncMock(return_value=s)) as rpc:
                with self.assertRaises(AccessError): await svc.change("a",ACTOR,TARGET,_revision(s),"promote")
                self.assertEqual(rpc.await_count,1)
        with patch.object(svc,"sb_rpc",AsyncMock(return_value=fixture())) as rpc:
            with self.assertRaises(AccessError):await svc.change("a",ACTOR,TARGET,"stale","promote")
            self.assertEqual(rpc.await_count,1)

    async def test_global_authority_before_tenant_access(self):
        with patch.object(team,"require_user_id",AsyncMock(return_value=ACTOR)),patch("services.member_departments.global_department_admin",AsyncMock(return_value=False)),patch.object(team,"require_client_read",AsyncMock()) as tenant:
            with self.assertRaises(HTTPException) as exc:
                await team.team_support_admin_read(TARGET,client_id="a",authorization="Bearer fixture")
            self.assertEqual(exc.exception.status_code,403)
            tenant.assert_not_awaited()

    async def test_explicit_tenant_required(self):
        with patch.object(team,"require_user_id",AsyncMock()) as auth:
            with self.assertRaises(HTTPException) as exc:await team._support_actor(None,"Bearer fixture")
            self.assertEqual(exc.exception.status_code,400)
            auth.assert_not_awaited()

    async def test_config_never_gives_scoped_manager_global_rights(self):
        with patch.object(team,"require_client_read",AsyncMock(return_value="a")),patch.object(team,"require_user_id",AsyncMock(return_value=ACTOR)),patch.object(team,"is_agency_user",AsyncMock(return_value=True)),patch("services.member_departments.global_department_admin",AsyncMock(return_value=False)),patch("services.tenant_commercial_config.get_configuration",AsyncMock(return_value={"client_id":"a","operation_mode":"independent","membership_guard_enabled":True})):
            result=await team.team_support_config(client_id="a",authorization="Bearer fixture")
        self.assertEqual(result,{"client_id":"a","independent":True,"guarded":True,"can_support":False})
