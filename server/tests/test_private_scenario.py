import os
import unittest
from datetime import date
from unittest.mock import AsyncMock,patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from routes import organizations as routes
from services import private_scenario as svc
from services.ai_runtime import AiRuntime

ORG=svc.MUGO
ACTOR="11111111-1111-4111-8111-111111111111"
DEMO=svc.DEMO
URL="/api/organizations/"+ORG
H={"Authorization":"Bearer fixture"}
REF={"companies":[],"workers":[],"demands":[],"reviewed":False,"fictional":False}
BODY={"consent":True,"messages":[{"role":"user","text":"salary-secret-fixture 12345"}],"scenarios":[]}
class Routes(unittest.TestCase):
    def setUp(self):
        app=FastAPI();app.include_router(routes.router);self.client=TestClient(app)
        for p in (patch.dict(os.environ,{routes.PILOT_ENV:ORG,"ORGANIZATION_PRIVATE_SCENARIO_IDS":ORG}),patch.object(routes,"get_user_from_bearer",AsyncMock(return_value={"id":ACTOR})),patch.object(routes,"_management_gate",AsyncMock(return_value={"allowed":True,"explicit":True,"role":"organization_admin"})),patch.object(routes,"_scenario_reference",AsyncMock(return_value=REF))):
            p.start();self.addCleanup(p.stop)
    def test_scope_and_consent(self):
        with patch.object(svc,"settings",AsyncMock(return_value={"available":True,"provider":"openai","model":"gpt-4.1-mini"})),patch.object(svc,"converse",AsyncMock(return_value=svc.Answer(reply="Resposta",scenarios=[],premises=[]))) as ai:
            r=self.client.post(URL+"/scenario-chat?month=2026-12-01",json=BODY,headers=H)
            self.assertEqual(r.status_code,200);self.assertEqual(r.headers["Cache-Control"],"no-store")
            self.assertEqual(ai.await_args.args[0],ORG)
            for body in ({**BODY,"consent":False},{**BODY,"local_premises":{"salary":12345}}):
                r=self.client.post(URL+"/scenario-chat?month=2026-12-01",json=body,headers=H)
                self.assertEqual(r.status_code,422);self.assertNotIn("12345",r.text)
            with patch.object(routes,"_management_gate",AsyncMock(return_value={"allowed":True,"explicit":True,"role":"organization_manager"})):
                self.assertEqual(self.client.post(URL+"/scenario-chat?month=2026-12-01",json=BODY,headers=H).status_code,403)
            self.assertEqual(ai.await_count,1)
    def test_no_fallback_or_error_echo(self):
        with patch.object(svc,"settings",AsyncMock(return_value={"available":False})),patch.object(svc,"converse",AsyncMock()) as ai:
            self.assertEqual(self.client.post(URL+"/scenario-chat?month=2026-12-01",json=BODY,headers=H).status_code,409)
            ai.assert_not_awaited()
        with patch.object(svc,"settings",AsyncMock(return_value={"available":True})),patch.object(svc,"converse",AsyncMock(side_effect=ValueError("salary-secret-fixture 12345"))):
            r=self.client.post(URL+"/scenario-chat?month=2026-12-01",json=BODY,headers=H)
            self.assertEqual(r.status_code,503);self.assertNotIn("12345",r.text)
class Provider(unittest.IsolatedAsyncioTestCase):
    async def test_openai_store_false_and_metadata_only(self):
        from unittest.mock import MagicMock
        runtime=AiRuntime(svc.BILLING[ORG],"byok","openai","gpt-4.1-mini","fixture-key")
        response=MagicMock(status_code=200)
        response.json.return_value={"status":"completed","usage":{"input_tokens":10,"output_tokens":5},"output":[{"type":"message","content":[{"type":"output_text","text":'{"reply":"ok","scenarios":[],"premises":[]}'}]}]}
        client=AsyncMock();client.post.return_value=response
        transport=MagicMock();transport.__aenter__=AsyncMock(return_value=client);transport.__aexit__=AsyncMock(return_value=False)
        with patch.object(svc,"settings",AsyncMock(return_value={"available":True})),patch.object(svc,"resolve",AsyncMock(return_value=runtime)),patch.object(svc.httpx,"AsyncClient",return_value=transport),patch.object(svc,"track") as track:
            result=await svc.converse(ORG,REF,svc.Turn.model_validate(BODY))
            self.assertEqual(result.reply,"ok")
            payload=client.post.await_args.kwargs["json"]
            self.assertIs(payload["store"],False);self.assertIn("salary-secret-fixture",payload["input"])
            self.assertEqual(track.call_args.kwargs["body"],{"usage":{"input_tokens":10,"output_tokens":5}})
    async def test_no_platform_fallback_even_if_settings_change(self):
        runtime=AiRuntime(svc.BILLING[ORG],"platform_managed","openai","gpt-4.1-mini","fixture")
        with patch.object(svc,"settings",AsyncMock(return_value={"available":True})),patch.object(svc,"resolve",AsyncMock(return_value=runtime)),patch.object(svc.httpx,"AsyncClient") as transport:
            with self.assertRaises(ValueError):await svc.converse(ORG,REF,svc.Turn.model_validate(BODY))
            transport.assert_not_called()
