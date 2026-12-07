"""Report-only output budget and diagnostics, without any external AI call."""
import json
import unittest
from unittest.mock import AsyncMock, patch
from copy import deepcopy
import httpx
from services import ai_providers, ai_runtime, intelligence, strategic_synthesis

class StrategicProviderBudget(unittest.IsolatedAsyncioTestCase):
    async def invoke(self, provider, strategic, truncated=False, invalid=False):
        runtime = ai_runtime.AiRuntime("tenant", "byok", provider,
            {"anthropic":"claude-sonnet-5-5","google":"gemini-3.6-flash","openai":"gpt-4.1-mini"}[provider], "fixture")
        output = {"executive": {k:"Leitura" for k in ("overall","main_change","opportunity","attention","priority_action")}, "insights":[], "actions":[]}
        schema = strategic_synthesis.schema_for(intelligence.ANALYSIS_SCHEMA) if strategic else intelligence.ANALYSIS_SCHEMA
        if strategic:
            output["strategic_findings"] = [] if not invalid else "secret fixture text"
        if provider == "anthropic":
            body = {"stop_reason":"max_tokens" if truncated else "tool_use","content":[{"type":"tool_use","name":"submit_result","input":output}],"usage":{"input_tokens":12,"output_tokens":3992}}
        elif provider == "google":
            body = {"candidates":[{"finishReason":"MAX_TOKENS" if truncated else "STOP","content":{"parts":[{"text":json.dumps(output)}]}}],"usageMetadata":{"promptTokenCount":12,"candidatesTokenCount":3992}}
        else:
            body = {"status":"incomplete" if truncated else "completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(output)}]}],"usage":{"input_tokens":12,"output_tokens":3992}}
        requests=[]
        def handler(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200,json=body)
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
        ai_providers._AUTO_TOOL_MODELS.clear()
        with patch.object(ai_runtime,"resolve",AsyncMock(return_value=runtime)),patch.object(httpx,"AsyncClient",return_value=client),patch.object(ai_providers,"track") as track,patch("services.ai_usage.track_response"),patch("builtins.print") as logs:
            try:
                return await intelligence._call_provider(client_id="tenant",payload={},schema=schema,instructions="fixture")
            finally:
                self.requests=requests
                self.tracked=track.call_args
                self.logs=str(logs.call_args_list)
    async def test_report_only_budget_all_providers(self):
        for provider in ("anthropic","google","openai"):
            for strategic in (False,True):
                with self.subTest(provider=provider,strategic=strategic):
                    result=await self.invoke(provider,strategic)
                    self.assertEqual(len(self.requests),1)
                    payload=self.requests[0]
                    limit=payload["max_tokens"] if provider=="anthropic" else payload["generationConfig"]["maxOutputTokens"] if provider=="google" else payload["max_output_tokens"]
                    self.assertEqual(limit,8192 if strategic else 4096)
                    self.assertEqual("strategic_findings" in result,strategic)
    async def test_truncation_is_rejected_without_extra_call(self):
        for provider in ("anthropic","google","openai"):
            with self.subTest(provider=provider),self.assertRaisesRegex(RuntimeError,"AI_PROVIDER_INCOMPLETE"):
                await self.invoke(provider,True,truncated=True)
            self.assertEqual(len(self.requests),1)
            if provider!="openai":
                self.assertEqual(self.tracked.kwargs["error_code"],"incomplete_output")
    async def test_invalid_schema_still_rejected_without_logging_response(self):
        with self.assertRaisesRegex(RuntimeError,"AI_INVALID_OUTPUT"):
            await self.invoke("anthropic",True,invalid=True)
        self.assertIn("schema_mismatch",self.logs)
        self.assertNotIn("secret fixture text",self.logs)
        self.assertEqual(len(self.requests),1)
