import os
import unittest
from unittest.mock import AsyncMock, patch
import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from routes import organizations as routes

ORG="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ACTOR="11111111-1111-4111-8111-111111111111"
MONTH="2026-12-01"
SCOPE="a"*32
URL="/api/organizations/"+ORG+"/finance?month="+MONTH
HEADERS={"Authorization":"Bearer fixture","X-Client-Id":"foreign"}
SNAP={"month":MONTH,"roster_reviewed":True,"companies":[{"client_id":"a","fee_cents":100000,"other_direct_cost_cents":0}],"workers":[]}
RESULT={"organization_id":ORG,"month":MONTH,"version":1,"access_level":"write","writable":True,"scope_token":SCOPE,"scope_changed":False,"companies":[{"client_id":"a","name":"A"}],"workers":[],"snapshot":SNAP}
class FinanceRoutes(unittest.TestCase):
    def setUp(self):
        gate = patch.object(routes, "_management_gate", AsyncMock(return_value={"allowed": True, "explicit": False, "role": None}))
        gate.start()
        self.addCleanup(gate.stop)
        app=FastAPI()
        app.include_router(routes.router)
        self.client=TestClient(app)
    def test_read_verified_actor_and_summary(self):
        with patch.dict(os.environ,{routes.PILOT_ENV:ORG,"ORGANIZATION_FINANCE_PILOT_IDS":ORG}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock(return_value=RESULT)) as rpc:
            r=self.client.get(URL+"&p_actor_id=foreign",headers=HEADERS)
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.headers["Cache-Control"],"no-store")
            self.assertEqual(r.json()["calculated"]["external_contribution_cents"],100000)
            rpc.assert_awaited_once_with("read_organization_finance",{"p_organization_id":ORG,"p_actor_id":ACTOR,"p_month":MONTH})
    def test_default_off(self):
        with patch.dict(os.environ,{routes.PILOT_ENV:ORG,"ORGANIZATION_FINANCE_PILOT_IDS":""}),patch.object(routes,"sb_rpc",AsyncMock()) as rpc:
            self.assertEqual(self.client.get(URL,headers=HEADERS).status_code,404)
            rpc.assert_not_awaited()
    def test_invalid_snapshot_never_persisted(self):
        with patch.dict(os.environ,{routes.PILOT_ENV:ORG,"ORGANIZATION_FINANCE_PILOT_IDS":ORG}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock()) as rpc:
            r=self.client.patch(URL,headers=HEADERS,json={"expected_version":0,"scope_token":SCOPE,"snapshot":{**SNAP,"companies":[{"client_id":"a","fee_cents":-1}]}})
            self.assertEqual(r.status_code,422)
            rpc.assert_not_awaited()
    def test_write_and_conflict(self):
        with patch.dict(os.environ,{routes.PILOT_ENV:ORG,"ORGANIZATION_FINANCE_PILOT_IDS":ORG}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock(return_value={"organization_id":ORG,"month":MONTH,"version":1})) as rpc:
            r=self.client.patch(URL,headers=HEADERS,json={"expected_version":0,"scope_token":SCOPE,"snapshot":SNAP})
            self.assertEqual(r.status_code,200)
            self.assertEqual(rpc.await_args.args[1]["p_actor_id"],ACTOR)
            self.assertEqual(rpc.await_args.args[1]["p_expected_version"],0)
            self.assertEqual(rpc.await_args.args[1]["p_scope_token"],SCOPE)
            rpc.side_effect=httpx.HTTPStatusError("private",request=httpx.Request("POST","https://fixture.invalid"),response=httpx.Response(409,json={"code":"40001","message":"salary private"}))
            r=self.client.patch(URL,headers=HEADERS,json={"expected_version":0,"scope_token":SCOPE,"snapshot":SNAP})
            self.assertEqual(r.status_code,409)
            self.assertNotIn("salary",r.text)
    def test_denied_and_foreign_response(self):
        with patch.dict(os.environ,{routes.PILOT_ENV:ORG,"ORGANIZATION_FINANCE_PILOT_IDS":ORG}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock(return_value={**RESULT,"organization_id":"foreign"})) as rpc:
            self.assertEqual(self.client.get(URL,headers=HEADERS).status_code,503)
            rpc.side_effect=httpx.HTTPStatusError("private",request=httpx.Request("POST","https://fixture.invalid"),response=httpx.Response(403,json={"code":"42501","message":"secret"}))
            r=self.client.get(URL,headers=HEADERS)
            self.assertEqual(r.status_code,403)
            self.assertNotIn("secret",r.text)

    def test_unexpected_failure_is_sanitized_and_not_cacheable(self):
        with patch.dict(os.environ,{routes.PILOT_ENV:ORG,"ORGANIZATION_FINANCE_PILOT_IDS":ORG}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch("routes.organizations._call",AsyncMock(side_effect=RuntimeError("confidential fixture amount"))),patch("builtins.print") as log:
            r=self.client.get(URL,headers=HEADERS)
            self.assertEqual(r.status_code,503)
            self.assertEqual(r.headers["Cache-Control"],"no-store")
            self.assertNotIn("confidential",r.text)
            self.assertNotIn("confidential",str(log.call_args_list))


    def test_aggregate_projection_excludes_individual_and_derived_data(self):
        snap = {**SNAP, "roster_reviewed": False, "management_model": "agency",
                "companies": [{"client_id":"a","fee_cents":100000,"media_remuneration":"none",
                               "other_direct_cost_cents":12000,"media_spend_cents":30000}]}
        result = {**RESULT,"access_level":"aggregate","writable":False,"scope_token":"0"*32,
                  "snapshot":snap,"unexpected_private_field":"secret salary"}
        with patch.dict(os.environ,{routes.PILOT_ENV:ORG,"ORGANIZATION_FINANCE_PILOT_IDS":ORG}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock(return_value=result)):
            r=self.client.get(URL,headers=HEADERS)
            self.assertEqual(r.status_code,200)
            data=r.json(); calc=data["calculated"]; row=calc["companies"][0]
            self.assertEqual(data["access_level"],"aggregate")
            self.assertFalse(data["writable"])
            self.assertEqual(data["snapshot"]["companies"],[])
            self.assertEqual(data["workers"],[])
            self.assertEqual(calc["external_revenue_cents"],100000)
            self.assertEqual(row["other_direct_cost_cents"],12000)
            for k in ("team_cost_cents","team_size","fte_bps","direct_cost_cents","margin_bps","contribution_cents"):
                self.assertIsNone(row[k])
            for k in ("external_margin_bps","external_contribution_cents","unallocated_cost_cents","unique_allocated_workers"):
                self.assertIsNone(calc[k])
            self.assertNotIn("secret salary",r.text)
            self.assertNotIn("departments",row)

    def test_missing_or_inconsistent_access_fails_closed(self):
        invalid = [{k:v for k,v in RESULT.items() if k!="access_level"},
                   {**RESULT,"access_level":"aggregate","writable":True},
                   {**RESULT,"access_level":"aggregate","writable":False,"scope_token":"0"*32,
                    "workers":[{"user_id":ACTOR,"name":"secret"}]}]
        with patch.dict(os.environ,{routes.PILOT_ENV:ORG,"ORGANIZATION_FINANCE_PILOT_IDS":ORG}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock(side_effect=invalid)):
            for _ in invalid:
                r=self.client.get(URL,headers=HEADERS)
                self.assertEqual(r.status_code,503)
                self.assertNotIn("secret",r.text)
