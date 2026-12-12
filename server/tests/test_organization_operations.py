import os
import unittest
from unittest.mock import AsyncMock,patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from routes import organizations as routes

ORG="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ACTOR="11111111-1111-4111-8111-111111111111"
URL="/api/organizations/"+ORG+"/operation-config?month=2026-12-01"
HEADERS={"Authorization":"Bearer fixture"}
SNAP={"model":"agency","reviewed":True,"workers":[{"user_id":ACTOR,"department":"Redação","weekly_minutes":2400,"allocations":[{"client_id":"a","basis_points":5000}]}],"companies":[{"client_id":"a","kind":"external","planned_work_count":20}]}
RESULT={"organization_id":ORG,"month":"2026-12-01","version":0,"scope_token":"a"*32,"scope_changed":False,"workers":[{"user_id":ACTOR,"name":"Pessoa"}],"companies":[{"client_id":"a","name":"Cliente"}],"snapshot":SNAP}
BODY={"expected_version":0,"scope_token":"a"*32,"snapshot":SNAP}
class OperationRoutes(unittest.TestCase):
    def setUp(self):
        app=FastAPI();app.include_router(routes.router);self.client=TestClient(app)
        for p in (patch.dict(os.environ,{routes.PILOT_ENV:ORG}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"_management_gate",AsyncMock(return_value={"allowed":True,"explicit":True,"role":"organization_admin"}))):
            p.start();self.addCleanup(p.stop)
    def test_read_and_save(self):
        with patch.object(routes,"sb_rpc",AsyncMock(side_effect=[RESULT,{"organization_id":ORG,"month":"2026-12-01","version":1}])) as rpc:
            read=self.client.get(URL,headers=HEADERS)
            self.assertEqual(read.status_code,200)
            self.assertEqual(read.json()["snapshot"],SNAP)
            saved=self.client.patch(URL,headers=HEADERS,json=BODY)
            self.assertEqual(saved.status_code,200)
            self.assertEqual(rpc.await_args.args[0],"save_organization_operation_config")
            self.assertEqual(rpc.await_args.args[1]["p_snapshot"],SNAP)
    def test_rejects_monetary_unknown_fields_and_overallocation(self):
        with patch.object(routes,"sb_rpc",AsyncMock()) as rpc:
            for snap in ({**SNAP,"fee_cents":100},{**SNAP,"workers":[{**SNAP["workers"][0],"remuneration_cents":100}]},{**SNAP,"companies":[{**SNAP["companies"][0],"fee_cents":100}]},{**SNAP,"workers":[{**SNAP["workers"][0],"allocations":[{"client_id":"a","basis_points":6000},{"client_id":"b","basis_points":6000}]}]}):
                r=self.client.patch(URL,headers=HEADERS,json={**BODY,"snapshot":snap})
                self.assertEqual(r.status_code,422)
                self.assertNotIn("fee_cents",r.text)
            rpc.assert_not_awaited()
    def test_explicit_manager_denied(self):
        with patch.object(routes,"_management_gate",AsyncMock(return_value={"allowed":True,"explicit":True,"role":"organization_manager"})),patch.object(routes,"sb_rpc",AsyncMock()) as rpc:
            self.assertEqual(self.client.get(URL,headers=HEADERS).status_code,403)
            self.assertEqual(self.client.patch(URL,headers=HEADERS,json=BODY).status_code,403)
            rpc.assert_not_awaited()
