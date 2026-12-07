import copy
import unittest
from unittest.mock import AsyncMock, patch

from services import independent_delegation as ide, team_access as ta
from services.client_access import AccessError

ACTOR="11111111-1111-1111-1111-111111111111"
TARGET="22222222-2222-2222-2222-222222222222"
TEAM={"team.view","team.edit"}
VIEW="social_report.view"
GEN=ta.REPORT_GENERATE


def row(uid,role="viewer",total=False,overrides=None):
    return {"user_id":uid,"role":role,"status":"active","permission_preset":"administrador" if total else "personalizado",
            "view_all":total,"access_total":total,"overrides":overrides or {}}


def state():
    return {"client_id":"a","contract":{"version":1,"operation_mode":"independent","module_keys":["reports","social_media"]},
            "actor":row(ACTOR,"client_admin",True),"target":row(TARGET,overrides={VIEW:True}),
            "actor_internal":False,"target_internal":False}


class IndependentDelegationTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_read_and_atomic_save(self):
        s=state()
        wanted=[VIEW,GEN,"social_media.view","social_media.edit"]
        rpc=AsyncMock(side_effect=[s,s,{"client_id":"a","user_id":TARGET,"codes":sorted(wanted)}])
        with patch.object(ide,"sb_rpc",rpc):
            model=await ide.read("a",ACTOR,TARGET)
            self.assertIn(GEN,model["editable_codes"])
            self.assertNotIn("google.view",model["eligible_codes"])
            self.assertEqual(model["codes"],[VIEW])
            result=await ide.save("a",ACTOR,TARGET,model["revision"],wanted)
        self.assertEqual(set(result["codes"]),set(wanted))
        self.assertEqual(rpc.await_args.args[0],"save_independent_delegation")
        self.assertEqual(rpc.await_args.args[1]["p_expected_state"],s)
        self.assertEqual(rpc.await_args.args[1]["p_codes"],sorted(wanted))

    async def test_stale_form_and_uncontracted_permission_do_not_write(self):
        s=state()
        changed=copy.deepcopy(s)
        changed["contract"]["version"]=2
        for actual,revision,wanted,code in [
            (changed,ide._revision(s),[VIEW],"DELEGATION_CONFLICT"),
            (s,ide._revision(s),["google.view"],"DELEGATION_DENIED"),
            (s,ide._revision(s),["calendar.view"],"DELEGATION_DENIED"),
            (s,ide._revision(s),[GEN],"DELEGATION_DENIED"),
        ]:
            with patch.object(ide,"sb_rpc",AsyncMock(return_value=actual)) as rpc:
                with self.assertRaises(AccessError) as exc:
                    await ide.save("a",ACTOR,TARGET,revision,wanted)
                self.assertEqual(exc.exception.code,code)
                self.assertEqual(rpc.await_count,1)

    async def test_delegated_actor_cannot_grant_or_restore_paid_permission(self):
        s=state()
        s["actor"]=row(ACTOR,overrides={c:True for c in TEAM|{VIEW,GEN}})
        with patch.object(ide,"sb_rpc",AsyncMock(return_value=s)) as rpc:
            model=await ide.read("a",ACTOR,TARGET)
            self.assertNotIn(GEN,model["editable_codes"])
            with self.assertRaises(AccessError):
                await ide.save("a",ACTOR,TARGET,model["revision"],[VIEW,GEN])
            self.assertEqual(rpc.await_count,2)
        s["target"]["overrides"]={GEN:True}
        with patch.object(ide,"sb_rpc",AsyncMock(return_value=s)):
            model=await ide.read("a",ACTOR,TARGET)
            self.assertTrue(model["requires_admin_cleanup"])
            with self.assertRaises(AccessError):
                await ide.save("a",ACTOR,TARGET,model["revision"],[VIEW,GEN])

    async def test_protected_targets_and_inactive_actor(self):
        for transform in [
            lambda s:s.update(target_internal=True),
            lambda s:s.update(actor_internal=True),
            lambda s:s["target"].update(access_total=True,role="client_admin"),
            lambda s:s["actor"].update(status="inactive"),
            lambda s:s["target"].update(status="inactive"),
            lambda s:s["contract"].update(operation_mode="agency_managed"),
            lambda s:s.update(client_id="other"),
            lambda s:s["target"].update(user_id=ACTOR),
        ]:
            s=state();transform(s)
            with patch.object(ide,"sb_rpc",AsyncMock(return_value=s)):
                with self.assertRaises(AccessError):
                    await ide.read("a",ACTOR,TARGET)
        with patch.object(ide,"sb_rpc",AsyncMock()) as rpc:
            with self.assertRaises(AccessError):
                await ide.read("a",ACTOR,ACTOR)
            rpc.assert_not_awaited()


    async def test_routes_require_independent_pilot_and_exact_handler(self):
        from routes import team
        from services import commercial_access as ca
        from fastapi import HTTPException
        from types import SimpleNamespace
        with patch.object(team,"require_client_role",AsyncMock(return_value="a")), patch.object(team,"require_user_id",AsyncMock(return_value=ACTOR)), patch.object(ca,"contract_for",AsyncMock(return_value=None)):
            with self.assertRaises(HTTPException) as exc:
                await team._delegation_actor("a","fixture")
            self.assertEqual(exc.exception.status_code,403)
        for method, handler in [("GET",team.team_delegation_read),("PUT",team.team_delegation_save)]:
            token=ca.REQUEST_SCOPE.set({"method":method,"route":SimpleNamespace(path="/api/team/members/{user_id}/delegation",endpoint=handler)})
            try:
                self.assertEqual(ca.matched_requirement(),((),("team.view","team.edit")))
                with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":"a"}),patch.object(ta,"_member_access",AsyncMock(return_value={"role":"viewer","status":"active","codes":{"team.view"}})),patch.object(ca,"contract_for",AsyncMock(return_value={"enforced":True,"module_keys":[]})):
                    with self.assertRaises(HTTPException):
                        await ca.enforce("a",ACTOR)
            finally:
                ca.REQUEST_SCOPE.reset(token)
