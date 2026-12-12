import os
import unittest
from unittest.mock import AsyncMock, patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from routes import organizations as routes

ORG="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ACTOR="11111111-1111-4111-8111-111111111111"
URL="/api/organizations/"+ORG
HEADERS={"Authorization":"Bearer fixture","X-Client-Id":"foreign"}

class ExplicitManagementTests(unittest.TestCase):
    def setUp(self):
        app=FastAPI()
        app.include_router(routes.router)
        self.client=TestClient(app)
        self.env=patch.dict(os.environ,{routes.PILOT_ENV:ORG,"ORGANIZATION_FINANCE_PILOT_IDS":ORG})
        self.env.start(); self.addCleanup(self.env.stop)
        self.auth=patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR}))
        self.auth.start(); self.addCleanup(self.auth.stop)

    def test_denies_unlisted_global_actor_before_any_data_rpc(self):
        with patch.object(routes,"sb_rpc",AsyncMock(return_value={"allowed":False,"explicit":True,"role":None})) as rpc:
            for path in ("/overview","/executive?month=2026-12-01","/operation-config?month=2026-12-01","/roster"):
                self.assertEqual(self.client.get(URL+path,headers=HEADERS).status_code,403)
            self.assertEqual(rpc.await_count,4)
            for call in rpc.await_args_list:
                self.assertEqual(call.args,("organization_pilot_gate",{"p_org":ORG,"p_actor":ACTOR}))

    def test_explicit_manager_can_read_but_not_administer_legacy_members(self):
        with patch.object(routes,"sb_rpc",AsyncMock(side_effect=[{"allowed":True,"explicit":True,"role":"organization_manager"},{"organization_id":ORG,"clients":[]}])) as rpc:
            self.assertEqual(self.client.get(URL+"/overview",headers=HEADERS).status_code,200)
            self.assertEqual(rpc.await_args_list[1].args[0],"read_organization_overview_scope")
        with patch.object(routes,"sb_rpc",AsyncMock(return_value={"allowed":True,"explicit":True,"role":"organization_manager"})) as rpc:
            self.assertEqual(self.client.get(URL+"/roster",headers=HEADERS).status_code,403)
            self.assertEqual(self.client.patch(URL+"/members/"+ACTOR,headers=HEADERS,json={"expected_version":1,"role":"organization_admin","status":"active"}).status_code,403)
            self.assertEqual(rpc.await_count,2)

    def test_invalid_gate_fails_closed(self):
        with patch.object(routes,"sb_rpc",AsyncMock(return_value={"allowed":True})) as rpc:
            self.assertEqual(self.client.get(URL+"/overview",headers=HEADERS).status_code,403)
            rpc.assert_awaited_once()

    def test_admin_only_grant_and_revoke_call_canonical_writer(self):
        gate={"allowed":True,"explicit":True,"role":"organization_admin"}
        with patch.object(routes,"sb_rpc",AsyncMock(side_effect=[gate,{"status":"active"},gate,{"status":"inactive"}])) as rpc:
            r=self.client.post(URL+"/management-access",json={"email":"staff@example.test"},headers=HEADERS)
            self.assertEqual(r.status_code,200)
            self.assertEqual(rpc.await_args_list[1].args,("set_organization_management_view",{"p_org":ORG,"p_actor":ACTOR,"p_email":"staff@example.test","p_target":None,"p_version":None,"p_grant":True}))
            target="22222222-2222-4222-8222-222222222222"
            r=self.client.patch(URL+"/management-access",json={"user_id":target,"expected_version":3},headers=HEADERS)
            self.assertEqual(r.status_code,200)
            self.assertEqual(rpc.await_args_list[3].args,("set_organization_management_view",{"p_org":ORG,"p_actor":ACTOR,"p_email":None,"p_target":target,"p_version":3,"p_grant":False}))
        with patch.object(routes,"sb_rpc",AsyncMock(return_value={**gate,"role":"organization_manager"})) as rpc:
            self.assertEqual(self.client.post(URL+"/management-access",json={"email":"staff@example.test"},headers=HEADERS).status_code,403)
            rpc.assert_awaited_once()
