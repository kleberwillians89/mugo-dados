import os
import unittest
from datetime import date
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from routes import organizations as routes
from services.rede_shopping_executive import ORGANIZATION_ID, SHOP1, SHOP2, scenario
from services.organization_scenario_advice import Advice, AdviceRequest, prepare, advise

ACTOR="11111111-1111-4111-8111-111111111111"
OTHER="22222222-2222-4222-8222-222222222222"
MONTH=date(2026,12,1)
URL=f"/api/organizations/{ORGANIZATION_ID}/scenario-advice?month=2026-12-01"
HEADERS={"Authorization":"Bearer fixture","X-Client-Id":"foreign"}
SCOPE={"organization_id":ORGANIZATION_ID,"month":"2026-12","clients":[{"client_id":c,"name":"private-not-used","status":"active","metrics":{}} for c in (SHOP1,SHOP2)]}
BODY={"consent":True,"months":3,"a":[{"kind":"hire","company":SHOP1,"amount":50000}],"b":[{"kind":"transfer","company":SHOP2,"target":SHOP1,"amount":40000},{"kind":"extra","company":SHOP2,"amount":10000}]}
ANSWER=Advice(leitura="Comparação fictícia",riscos="Verifique a capacidade",premissas="Custos declarados",proximos_passos="Revisar com a equipe")

class AdviceTests(unittest.TestCase):
    def setUp(self):
        gate = patch.object(routes, "_management_gate", AsyncMock(return_value={"allowed": True, "explicit": False, "role": None}))
        gate.start()
        self.addCleanup(gate.stop)
        app=FastAPI()
        app.include_router(routes.router)
        self.client=TestClient(app)

    def test_compute_independent_and_minimize_payload(self):
        finance=scenario(SCOPE,MONTH)["demo_finance"]
        p=prepare(finance,AdviceRequest.model_validate(BODY))
        self.assertEqual(p["reference"]["portfolio"]["period_direct"],9300000)
        self.assertEqual(p["A"]["portfolio"]["period_direct"],9450000)
        self.assertEqual(p["B"]["portfolio"]["period_direct"],9310000)
        self.assertEqual(p["B"]["units"]["Unidade 1"]["team"],1040000)
        self.assertEqual(p["B"]["portfolio"]["period_media"],27000000)
        for private in (SHOP1,SHOP2,"Mariana","private-not-used",ACTOR,"user_id"):
            self.assertNotIn(private,str(p))
        for extra in ({"consent":False},{"consent":1},{"months":13},{"baseline":{}},{"a":[{"kind":"hire","company":"real","amount":100}]}):
            with self.assertRaises(ValidationError):
                AdviceRequest.model_validate({**BODY,**extra})
        invalid=AdviceRequest.model_validate({**BODY,"b":[{"kind":"dismiss","company":SHOP1,"amount":2000000}]})
        with self.assertRaises(ValueError):
            prepare(finance,invalid)

    def test_default_off_non_allowlisted_and_foreign_org(self):
        for ids in ("",OTHER,"*"):
            with patch.dict(os.environ,{routes.PILOT_ENV:ORGANIZATION_ID,"ORGANIZATION_SCENARIO_AI_DEMO_ACTOR_IDS":ids}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock()) as rpc:
                self.assertEqual(self.client.post(URL,json=BODY,headers=HEADERS).status_code,404)
                rpc.assert_not_awaited()
        with patch.dict(os.environ,{routes.PILOT_ENV:OTHER,"ORGANIZATION_SCENARIO_AI_DEMO_ACTOR_IDS":ACTOR}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock()) as rpc:
            self.assertEqual(self.client.post(URL.replace(ORGANIZATION_ID,OTHER),json=BODY,headers=HEADERS).status_code,404)
            rpc.assert_not_awaited()

    def test_authorized_only_synthetic_scope_and_explicit_consent(self):
        with patch.dict(os.environ,{routes.PILOT_ENV:ORGANIZATION_ID,"ORGANIZATION_SCENARIO_AI_DEMO_ACTOR_IDS":ACTOR}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock(return_value=dict(SCOPE))) as rpc,patch("services.organization_scenario_advice.advise",AsyncMock(return_value=ANSWER)) as ai:
            self.assertEqual(self.client.post(URL,json={**BODY,"consent":False},headers=HEADERS).status_code,422)
            self.assertEqual(self.client.post(URL,json={**BODY,"a":[{"kind":"dismiss","company":SHOP1,"amount":2000000}]},headers=HEADERS).status_code,422)
            ai.assert_not_awaited()
            r=self.client.post(URL+"&p_actor_id="+OTHER,json=BODY,headers=HEADERS)
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.headers["Cache-Control"],"no-store")
            self.assertEqual(r.json()["advice"],ANSWER.model_dump())
            rpc.assert_awaited_with("read_organization_executive",{"p_organization_id":ORGANIZATION_ID,"p_actor_id":ACTOR,"p_month":"2026-12-01","p_include_media":False})
            ai.assert_awaited_once()
            self.assertNotIn(ACTOR,str(ai.await_args))
            rpc.return_value={**SCOPE,"clients":[SCOPE["clients"][0]],"demo_finance":{}}
            self.assertEqual(self.client.post(URL,json=BODY,headers=HEADERS).status_code,403)
            self.assertEqual(ai.await_count,1)
            rpc.return_value=dict(SCOPE)
            ai.side_effect=RuntimeError("secret provider detail")
            r=self.client.post(URL,json=BODY,headers=HEADERS)
            self.assertEqual(r.status_code,503)
            self.assertNotIn("secret provider detail",r.text)

    def test_executive_availability_flag_only_for_allowlisted_actor(self):
        path=URL.replace("/scenario-advice","/executive")
        with patch.dict(os.environ,{routes.PILOT_ENV:ORGANIZATION_ID,"ORGANIZATION_SCENARIO_AI_DEMO_ACTOR_IDS":ACTOR}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"sb_rpc",AsyncMock(return_value=dict(SCOPE))):
            self.assertIs(self.client.get(path,headers=HEADERS).json()["scenario_advice_available"],True)
            with patch.dict(os.environ,{"ORGANIZATION_SCENARIO_AI_DEMO_ACTOR_IDS":""}):
                self.assertIs(self.client.get(path,headers=HEADERS).json()["scenario_advice_available"],False)

class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_provider_call_no_tenant_context_or_actions(self):
        payload=prepare(scenario(SCOPE,MONTH)["demo_finance"],AdviceRequest.model_validate(BODY))
        with patch("services.studio_engines.throttle") as throttle,patch("services.studio_llm.llm_json",AsyncMock(return_value=ANSWER.model_dump())) as llm:
            self.assertEqual(await advise(payload),ANSWER)
            throttle.assert_called_once_with(SHOP1)
            llm.assert_awaited_once()
            kw=llm.await_args.kwargs
            self.assertEqual(kw["client_id"],SHOP1)
            self.assertFalse(kw["guidance"])
            self.assertFalse(kw["leak_check"])
            self.assertEqual(kw["max_output_tokens"],1800)
            self.assertNotIn("private-not-used",kw["prompt"])
            self.assertNotIn("Mariana",kw["prompt"])
            self.assertNotIn("actions",kw["schema"]["properties"])
