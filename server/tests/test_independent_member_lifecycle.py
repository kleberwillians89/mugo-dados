import unittest
from unittest.mock import AsyncMock,patch
from services import independent_member_lifecycle as life
from services.client_access import AccessError
from test_independent_delegation import ACTOR,TARGET,state,row,VIEW,GEN

class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_valid_lifecycle(self):
        for action,status,next_status in [("deactivate","active","inactive"),("reactivate","inactive","active"),("remove","inactive",None)]:
            s=state();s["target"]["status"]=status
            result={"client_id":"a","user_id":TARGET,"action":action,**({"status":next_status} if next_status else {"account_preserved":True})}
            rpc=AsyncMock(side_effect=[s,result])
            with patch.object(life,"sb_rpc",rpc):
                self.assertEqual(await life.change("a",ACTOR,TARGET,action,status),result)
            self.assertEqual(rpc.await_args.args[0],"change_independent_member_lifecycle")
            self.assertEqual(rpc.await_args.args[1]["p_expected_state"],s)
    async def test_protected_and_stale(self):
        for modify in [
            lambda s:s.update(target_internal=True),
            lambda s:s.update(actor_internal=True),
            lambda s:s["actor"].update(status="inactive"),
            lambda s:s.update(actor=row(ACTOR,overrides={"team.view":True,"team.edit":True})),
            lambda s:s["target"].update(role="client_admin",access_total=True),
            lambda s:s["target"].update(status="inactive"),
            lambda s:s["contract"].update(operation_mode="agency_managed"),
            lambda s:s.update(client_id="b"),
        ]:
            s=state();modify(s)
            with patch.object(life,"sb_rpc",AsyncMock(return_value=s)) as rpc:
                with self.assertRaises(AccessError):await life.change("a",ACTOR,TARGET,"deactivate","active")
                self.assertEqual(rpc.await_count,1)
        with patch.object(life,"sb_rpc",AsyncMock()) as rpc:
            with self.assertRaises(AccessError):await life.change("a",ACTOR,ACTOR,"remove","active")
            rpc.assert_not_awaited()
    async def test_reactivation_requires_current_explicit_rights(self):
        for changes in [{"view_all":True},{"permission_preset":"visualizacao"},{"overrides":{"google.view":True}},{"overrides":{GEN:True}},{"overrides":{VIEW:False}},{"overrides":{"calendar.view":True}}]:
            s=state();s["target"].update(status="inactive",**changes)
            with patch.object(life,"sb_rpc",AsyncMock(return_value=s)) as rpc:
                with self.assertRaises(AccessError) as exc:await life.change("a",ACTOR,TARGET,"reactivate","inactive")
                self.assertEqual(exc.exception.code,"MEMBER_REVIEW_REQUIRED")
                self.assertEqual(rpc.await_count,1)
    async def test_unconfirmed_write(self):
        with patch.object(life,"sb_rpc",AsyncMock(side_effect=[state(),{"client_id":"b","user_id":TARGET,"action":"remove","account_preserved":True}])):
            with self.assertRaises(AccessError) as exc:await life.change("a",ACTOR,TARGET,"remove","active")
            self.assertEqual(exc.exception.code,"MEMBER_CHANGE_UNCONFIRMED")
