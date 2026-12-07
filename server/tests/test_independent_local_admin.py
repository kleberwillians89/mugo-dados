import copy
import unittest
from unittest.mock import AsyncMock, patch
from services import independent_local_admin as svc
from services.client_access import AccessError
from test_independent_delegation import ACTOR,TARGET,state,row,GEN

class LocalAdminTests(unittest.IsolatedAsyncioTestCase):
    async def test_promote_and_demote_use_exact_snapshot(self):
        for action,role in [("promote","client_admin"),("demote","viewer")]:
            s=state()
            if action=="demote": s["target"]=row(TARGET,"client_admin",True,{GEN:True})
            result={"client_id":"a","user_id":TARGET,"role":role,"access_total":action=="promote","explicit_grants_reset":True}
            rpc=AsyncMock(side_effect=[s,result])
            with patch.object(svc,"sb_rpc",rpc):
                self.assertEqual(await svc.change("a",ACTOR,TARGET,action),result)
            self.assertEqual(rpc.await_args.args[0],"change_independent_local_admin")
            self.assertEqual(rpc.await_args.args[1]["p_expected_state"],s)

    async def test_protected_and_ineligible_actors(self):
        for transform in [
            lambda s:s.update(actor_internal=True),
            lambda s:s.update(target_internal=True),
            lambda s:s.update(actor=row(ACTOR,overrides={"team.view":True,"team.edit":True})),
            lambda s:s["actor"].update(status="inactive"),
            lambda s:s["target"].update(status="inactive"),
            lambda s:s["contract"].update(operation_mode="agency_managed"),
            lambda s:s["contract"].update(module_keys=["unknown"]),
            lambda s:s.update(client_id="b"),
            lambda s:s["target"].update(role="client_admin",access_total=True),
        ]:
            s=state();transform(s)
            with patch.object(svc,"sb_rpc",AsyncMock(return_value=s)) as rpc:
                with self.assertRaises(AccessError): await svc.change("a",ACTOR,TARGET,"promote")
                self.assertEqual(rpc.await_count,1)
        with patch.object(svc,"sb_rpc",AsyncMock()) as rpc:
            with self.assertRaises(AccessError):await svc.change("a",ACTOR,ACTOR,"demote")
            rpc.assert_not_awaited()

    async def test_unconfirmed_response(self):
        with patch.object(svc,"sb_rpc",AsyncMock(side_effect=[state(),{"client_id":"b","user_id":TARGET,"role":"client_admin","access_total":True,"explicit_grants_reset":True}])):
            with self.assertRaises(AccessError) as exc:await svc.change("a",ACTOR,TARGET,"promote")
            self.assertEqual(exc.exception.code,"ADMIN_CHANGE_UNCONFIRMED")

    async def test_route_is_reviewed_and_requires_both_codes(self):
        from routes import team
        from services import commercial_access as ca
        from types import SimpleNamespace
        token=ca.REQUEST_SCOPE.set({"method":"POST","route":SimpleNamespace(path="/api/team/members/{user_id}/local-admin",endpoint=team.team_local_admin)})
        try:
            self.assertEqual(ca.matched_requirement(),((),("team.view","team.edit")))
        finally:
            ca.REQUEST_SCOPE.reset(token)
