import copy
import unittest
from unittest.mock import AsyncMock,patch
from services import independent_admin_permissions as svc
from services import independent_delegation as ide
from services.commercial_delegation import project_codes
from services.client_access import AccessError
from test_independent_delegation import ACTOR,TARGET,state,row,GEN

def fixture():
    s=state()
    s["target"]=row(TARGET,"client_admin",True,{GEN:True,"social_media.view":True,"google.view":True})
    return s

class AdminPermissionTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_grants_only_and_revision(self):
        s=fixture()
        wanted=["social_media.view","social_media.edit"]
        rpc=AsyncMock(side_effect=[s,s,{"client_id":"a","user_id":TARGET,"codes":sorted(wanted)}])
        with patch.object(svc,"sb_rpc",rpc):
            model=await svc.read("a",ACTOR,TARGET)
            self.assertEqual(set(model["codes"]),{GEN,"social_media.view"})
            self.assertTrue(model["admin_special"])
            self.assertNotIn("google.view",model["eligible_codes"])
            self.assertNotIn("team.edit",model["editable_codes"])
            result=await svc.save("a",ACTOR,TARGET,model["revision"],wanted)
        self.assertEqual(set(result["codes"]),set(wanted))
        self.assertEqual(rpc.await_args.args[0],"save_independent_admin_permissions")
        self.assertEqual(rpc.await_args.args[1]["p_expected_state"],s)

    async def test_self_explicit_paid_grant(self):
        s=fixture();s["target"]=copy.deepcopy(s["actor"])
        rpc=AsyncMock(side_effect=[s,{"client_id":"a","user_id":ACTOR,"codes":[GEN]}])
        with patch.object(svc,"sb_rpc",rpc):
            result=await svc.save("a",ACTOR,ACTOR,ide._revision(s),[GEN])
        self.assertEqual(result["codes"],[GEN])

    async def test_protect_target_and_actor(self):
        for change in [lambda s:s.update(target_internal=True),lambda s:s.update(actor_internal=True),
                       lambda s:s.update(actor=row(ACTOR,overrides={"team.view":True,"team.edit":True})),
                       lambda s:s.update(target=row(TARGET)),lambda s:s["target"].update(status="inactive"),
                       lambda s:s["target"].update(permission_preset=None),
                       lambda s:s["contract"].update(operation_mode="agency_managed")]:
            s=fixture();change(s)
            with patch.object(svc,"sb_rpc",AsyncMock(return_value=s)) as rpc:
                with self.assertRaises(AccessError): await svc.save("a",ACTOR,TARGET,ide._revision(s),[GEN])
                self.assertEqual(rpc.await_count,1)

    async def test_no_implicit_or_uncontracted_grants(self):
        s=fixture();s["contract"]["module_keys"]=["social_media"]
        for wanted in [[GEN],["social_media.edit"],["team.edit"],["social_media.view","social_media.view"]]:
            with patch.object(svc,"sb_rpc",AsyncMock(return_value=s)) as rpc:
                with self.assertRaises(AccessError): await svc.save("a",ACTOR,TARGET,ide._revision(s),wanted)
                self.assertEqual(rpc.await_count,1)
        with patch.object(svc,"sb_rpc",AsyncMock(return_value=s)):
            with self.assertRaises(AccessError) as exc: await svc.save("a",ACTOR,TARGET,"stale",[])
            self.assertEqual(exc.exception.code,"DELEGATION_CONFLICT")

    def test_projection_only_removes_codes(self):
        self.assertEqual(project_codes(["reports"],["social_report.view",GEN,"google.view","team.edit","team.view","central.view"]),{"social_report.view",GEN,"team.edit","team.view"})
        self.assertEqual(project_codes(["reports"],[GEN,"team.edit"]),set())
        self.assertEqual(project_codes(["social_media"],["calendar.view","calendar.edit","social_media.edit"]),set())
        self.assertEqual(project_codes(["social_media"],["calendar.view","final_approval.view","final_approval.edit"]),{"calendar.view","final_approval.view","final_approval.edit"})
