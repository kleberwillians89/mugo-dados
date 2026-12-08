import unittest
from unittest.mock import AsyncMock,patch
from fastapi import HTTPException
from services import independent_support_responsibles as svc
from services.independent_delegation import _revision
from services.client_access import AccessError
from routes import team
from test_independent_support_admin import fixture
from test_independent_delegation import ACTOR,TARGET


def state(linked=False,guarded=True):
    s=fixture()
    s.update(target_internal=True,anchored=True,membership_guard_enabled=guarded,
             membership_marker={"updated_at":"2026-12-08T00:00:00Z","username":None} if linked else None)
    if linked:s["target"].update(role="account_manager")
    else:s["target"]=None
    return s


class ResponsiblesTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_filters_before_disclosure(self):
        other="33333333-3333-3333-3333-333333333333"
        users={"users":[{"id":TARGET,"email":"staff@example.test","user_metadata":{"name":"Pessoa"}},
                        {"id":other,"email":"customer@example.test","user_metadata":{"name":"Pessoa"}}]}
        with patch.object(svc,"sb_rpc",AsyncMock(return_value={"client_id":"a","user_ids":[TARGET]})),patch.object(svc,"_admin_request",AsyncMock(return_value=users)):
            out=await svc.search("a",ACTOR,"pessoa")
        self.assertEqual(out,{"client_id":"a","items":[{"user_id":TARGET,"name":"Pessoa","login":"staff@example.test","team":True}]})

    async def test_link_and_unlink(self):
        for guarded in (False,True):
            for linked in (False,True):
                s=state(linked,guarded);action="unlink" if linked else "link"
                result={"client_id":"a","user_id":TARGET,"action":action,"account_preserved":True}
                rpc=AsyncMock(side_effect=[s,s,result])
                with patch.object(svc,"sb_rpc",rpc):
                    model=await svc.read("a",ACTOR,TARGET)
                    self.assertEqual(model["linked"],linked)
                    self.assertEqual(await svc.change("a",ACTOR,TARGET,model["revision"],action),result)
                self.assertEqual(rpc.await_args.args[1]["p_expected_state"],s)

    async def test_denied_target_actor_and_revision(self):
        for mutate in (lambda s:s.update(actor_internal=False),lambda s:s.update(target_internal=False),
                       lambda s:s.update(anchored=False),lambda s:s.update(client_id="b"),
                       lambda s:s["contract"].update(operation_mode="agency_managed")):
            s=state();mutate(s)
            with patch.object(svc,"sb_rpc",AsyncMock(return_value=s)) as rpc:
                with self.assertRaises(AccessError):await svc.change("a",ACTOR,TARGET,_revision(s),"link")
                self.assertEqual(rpc.await_count,1)
        with patch.object(svc,"sb_rpc",AsyncMock(return_value=state())) as rpc:
            with self.assertRaises(AccessError):await svc.change("a",ACTOR,TARGET,"stale","link")
            self.assertEqual(rpc.await_count,1)

    async def test_global_authority_required_for_search(self):
        with patch.object(team,"require_user_id",AsyncMock(return_value=ACTOR)),patch("services.member_departments.global_department_admin",AsyncMock(return_value=False)),patch.object(team,"require_client_read",AsyncMock()) as tenant:
            with self.assertRaises(HTTPException) as exc:
                await team.team_support_responsibles(q="pe",client_id="a",authorization="Bearer fixture")
            self.assertEqual(exc.exception.status_code,403)
            tenant.assert_not_awaited()
