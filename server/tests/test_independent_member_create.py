import unittest
from unittest.mock import AsyncMock,patch
from services import independent_member_create as svc
from services.client_access import AccessError
from test_independent_delegation import ACTOR,TARGET,state

def preflight():
    s=state()
    return {k:v for k,v in s.items() if k not in ("target","target_internal")}

class CreateIndependentTests(unittest.IsolatedAsyncioTestCase):
    async def test_creates_only_new_internal_identity_and_empty_local_link(self):
        s=preflight()
        login="mgi-ana-123456789abc"
        email=login+"@acesso.mugo.ag"
        rpc=AsyncMock(side_effect=[s,{"client_id":"a","user_id":TARGET,"login":login,"codes":[]}])
        with patch.object(svc,"sb_rpc",rpc),patch.object(svc.secrets,"token_hex",return_value="123456789abc"),patch.object(svc,"_create_auth_user",AsyncMock(return_value={"id":TARGET,"email":email})) as auth:
            result=await svc.create("a",ACTOR,"Ana","ana","fixture-password")
        self.assertEqual(result["login"],login)
        self.assertNotIn("password",result)
        auth.assert_awaited_once_with(email=email,password="fixture-password",name="Ana")
        self.assertIsNone(rpc.await_args_list[0].args[1]["p_target_id"])
        self.assertEqual(rpc.await_args.args[1]["p_expected_state"],s)
        self.assertEqual(rpc.await_args.args[1]["p_target_id"],TARGET)
        self.assertNotIn("password",rpc.await_args.args[1])

    async def test_denied_before_auth(self):
        for change in [lambda s:s.update(actor_internal=True),lambda s:s["actor"].update(status="inactive"),lambda s:s["actor"].update(access_total=False),lambda s:s["contract"].update(operation_mode="agency_managed")]:
            s=preflight();change(s)
            with patch.object(svc,"sb_rpc",AsyncMock(return_value=s)),patch.object(svc,"_create_auth_user",AsyncMock()) as auth:
                with self.assertRaises(AccessError):await svc.create("a",ACTOR,"Ana","ana","fixture-password")
                auth.assert_not_awaited()
        with patch.object(svc,"sb_rpc",AsyncMock()) as rpc:
            with self.assertRaises(AccessError):await svc.create("a",ACTOR,"Ana","ana@example.com","fixture-password")
            rpc.assert_not_awaited()

    async def test_failed_or_unconfirmed_link_does_not_retry_auth(self):
        s=preflight();login="mgi-ana-123456789abc"
        with patch.object(svc,"sb_rpc",AsyncMock(side_effect=[s,RuntimeError("lost response")])),patch.object(svc.secrets,"token_hex",return_value="123456789abc"),patch.object(svc,"_create_auth_user",AsyncMock(return_value={"id":TARGET,"email":login+"@acesso.mugo.ag"})) as auth:
            with self.assertRaises(AccessError) as exc:await svc.create("a",ACTOR,"Ana","ana","fixture-password")
            self.assertEqual(exc.exception.code,"MEMBER_CREATE_UNCONFIRMED")
            auth.assert_awaited_once()

class GlobalSupportCreateTests(unittest.IsolatedAsyncioTestCase):
    async def test_support_uses_only_global_rpc_and_exact_snapshot(self):
        for guarded in (True,False):
            s=preflight();s.update(actor_internal=True,actor=None,actor_id=ACTOR,membership_guard_enabled=guarded)
            login="mgi-ana-123456789abc"
            rpc=AsyncMock(side_effect=[s,{"client_id":"a","login":login,"status":"pending"},{"client_id":"a","login":login,"status":"identified"},{"client_id":"a","user_id":TARGET,"login":login,"codes":[]}])
            with patch.object(svc,"sb_rpc",rpc),patch.object(svc.secrets,"token_hex",return_value="123456789abc"),patch.object(svc,"_create_auth_user",AsyncMock(return_value={"id":TARGET,"email":login+"@acesso.mugo.ag"})) as auth:
                result=await svc.create("a",ACTOR,"Ana","ana","fixture-password",support=True)
            self.assertEqual(result["login"],login)
            self.assertNotIn("password",result)
            self.assertEqual([c.args[0] for c in rpc.await_args_list],[svc.SUPPORT_RPC,svc.ATTEMPT_RPC,svc.ATTEMPT_RPC,svc.ATTEMPT_RPC])
            self.assertEqual(rpc.await_args.args[1]["p_expected_state"],s)
            self.assertEqual([c.args[1]["p_action"] for c in rpc.await_args_list[1:]],["start","identify","finish"])
            auth.assert_awaited_once()

    async def test_support_fails_closed_before_auth(self):
        for change in (lambda s:s.update(actor_internal=False),lambda s:s.update(actor_id=TARGET),lambda s:s.update(client_id="b"),lambda s:s.update(membership_guard_enabled=None),lambda s:s["contract"].update(operation_mode="agency_managed")):
            s=preflight();s.update(actor_internal=True,actor=None,actor_id=ACTOR,membership_guard_enabled=True);change(s)
            with patch.object(svc,"sb_rpc",AsyncMock(return_value=s)),patch.object(svc,"_create_auth_user",AsyncMock()) as auth:
                with self.assertRaises(AccessError):await svc.create("a",ACTOR,"Ana","ana","fixture-password",support=True)
                auth.assert_not_awaited()

    async def test_support_route_denies_scoped_manager_before_auth_creation(self):
        from fastapi import HTTPException
        from routes import team
        with patch.object(team,"require_user_id",AsyncMock(return_value=ACTOR)),patch("services.member_departments.global_department_admin",AsyncMock(return_value=False)),patch.object(svc,"create",AsyncMock()) as create:
            with self.assertRaises(HTTPException) as err:
                await team.team_support_create(team.IndependentNewMember(name="Ana",alias="ana",password="fixture-password"),client_id="a",authorization="Bearer fixture")
            self.assertEqual(err.exception.status_code,403)
            create.assert_not_awaited()

class GlobalSupportRecoveryTests(unittest.IsolatedAsyncioTestCase):
    login="mgi-ana-123456789abc"

    def snapshot(self):
        s=preflight();s.update(actor_internal=True,actor=None,actor_id=ACTOR,membership_guard_enabled=True)
        return s

    def attempt(self,status):
        return {"client_id":"a","login":self.login,"status":status,"target_id":None if status=="pending" else TARGET}

    async def test_pending_and_completed_do_not_touch_identity(self):
        for status in ("pending","completed"):
            with patch.object(svc,"sb_rpc",AsyncMock(side_effect=[self.snapshot(),self.attempt(status)])) as rpc:
                result=await svc.recover("a",ACTOR,self.login,confirm=True)
                self.assertEqual(result,{"client_id":"a","login":self.login,"status":status})
                self.assertEqual(rpc.await_count,2)

    async def test_recovery_only_confirmed_identity(self):
        identity={"id":TARGET,"email":self.login+"@acesso.mugo.ag","last_sign_in_at":None}
        with patch.object(svc,"sb_rpc",AsyncMock(side_effect=[self.snapshot(),self.attempt("identified"),{"client_id":"a","login":self.login,"user_id":TARGET,"codes":[]}])) as rpc,patch("services.client_access._admin_request",AsyncMock(return_value=identity)) as auth:
            result=await svc.recover("a",ACTOR,self.login,confirm=True)
            self.assertEqual(result["status"],"recovered")
            auth.assert_awaited_once_with("GET",f"/users/{TARGET}")
            self.assertEqual(rpc.await_args.args[1]["p_action"],"recover")

    async def test_rejects_used_or_mismatched_identity(self):
        for identity in ({"id":TARGET,"email":"other@example.test","last_sign_in_at":None},{"id":TARGET,"email":self.login+"@acesso.mugo.ag","last_sign_in_at":"2026-01-01"}):
            with patch.object(svc,"sb_rpc",AsyncMock(side_effect=[self.snapshot(),self.attempt("identified")])) as rpc,patch("services.client_access._admin_request",AsyncMock(return_value=identity)):
                with self.assertRaises(AccessError):await svc.recover("a",ACTOR,self.login,confirm=True)
                self.assertEqual(rpc.await_count,2)

    def test_support_create_validation_redacts_input(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from routes import team
        app=FastAPI();app.include_router(team.router)
        marker="xQ7Z!"
        response=TestClient(app).post("/api/team/members/support-independent?client_id=a",json={"name":"Ana","alias":"a","password":marker})
        self.assertEqual(response.status_code,422)
        self.assertNotIn(marker,response.text)
        self.assertEqual(response.json()["detail"],"Confira os dados de acesso e o tamanho da senha.")
