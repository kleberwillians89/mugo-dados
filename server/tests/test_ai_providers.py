"""Contratos HTTP dos provedores: somente MockTransport, sem chamadas externas."""
import os
import sys
import json
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import ai_providers as adapters, ai_runtime, studio_llm
from services.studio_calendar import StudioError

SCHEMA = {"type": "object", "properties": {"caption": {"type": "string", "maxLength": 10}},
          "required": ["caption"], "additionalProperties": False}
MODELS = {"anthropic": "claude-haiku-5-5", "google": "gemini-3.5-flash-lite"}
BODIES = {
    "anthropic": {"stop_reason": "tool_use", "content": [{"type": "tool_use", "name": "submit_result", "input": {"caption": "ok"}}],
                  "usage": {"input_tokens": 10, "cache_read_input_tokens": 2, "output_tokens": 4}},
    "google": {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": '{"caption":"ok"}'}]}}],
               "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 4, "totalTokenCount": 16}},
}


class ProviderContracts(unittest.IsolatedAsyncioTestCase):
    async def invoke(self, provider, body=None, *, status=200, images=()):
        requests = []
        def handle(request):
            requests.append(request)
            return httpx.Response(status, json=BODIES[provider] if body is None else body)
        client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        runtime = ai_runtime.AiRuntime("tenant-a", "byok", provider, MODELS[provider], "fixture-key")
        with patch.object(ai_runtime, "resolve", AsyncMock(return_value=runtime)), \
             patch.object(adapters.httpx, "AsyncClient", return_value=client), patch.object(adapters, "track") as track:
            try:
                value = await studio_llm._llm_json_once(client_id="tenant-a", instructions="brand", prompt="brief",
                    schema_name="matrix_fixture", schema=SCHEMA, images=images, guidance=False)
            finally:
                self.requests = requests
                self.recorded = track.call_args
        return value

    async def test_each_provider_executes_through_central_motor_and_records_usage(self):
        import json
        for provider in MODELS:
            with self.subTest(provider=provider):
                self.assertEqual(await self.invoke(provider), {"caption": "ok"})
                self.assertEqual(len(self.requests), 1)
                request = self.requests[0]
                self.assertNotIn("fixture-key", str(request.url))
                payload = json.loads(request.content)
                if provider == "anthropic":
                    self.assertEqual(request.url.host, "api.anthropic.com")
                    self.assertEqual(request.headers["x-api-key"], "fixture-key")
                    self.assertEqual(payload["tool_choice"]["name"], "submit_result")
                    self.assertEqual(payload["tools"][0]["input_schema"], SCHEMA)
                    self.assertLessEqual(payload["max_tokens"], 16384)
                else:
                    self.assertEqual(request.url.host, "generativelanguage.googleapis.com")
                    self.assertEqual(request.headers["x-goog-api-key"], "fixture-key")
                    self.assertEqual(payload["generationConfig"]["responseJsonSchema"], SCHEMA)
                    self.assertLessEqual(payload["generationConfig"]["maxOutputTokens"], 16384)
                self.assertEqual(self.recorded.kwargs["client_id"], "tenant-a")
                self.assertEqual(self.recorded.kwargs["credential_mode"], "byok")
                self.assertEqual(self.recorded.kwargs["body"]["usage"]["total_tokens"], 16)

    async def test_images_use_inline_data_without_fetching_external_urls(self):
        import json
        for provider in MODELS:
            await self.invoke(provider, images=["data:image/png;base64,eA=="])
            payload = json.loads(self.requests[0].content)
            image = payload["messages"][0]["content"][1] if provider == "anthropic" else payload["contents"][0]["parts"][1]
            self.assertIn("eA==", str(image))
            with self.assertRaises(StudioError):
                await self.invoke(provider, images=["https://untrusted.invalid/image"])
            self.assertEqual(self.requests, [])

    async def test_provider_errors_never_fallback_or_echo_secrets(self):
        for provider in MODELS:
            for status, code in [(401, "AI_PROVIDER_AUTH"), (403, "AI_PROVIDER_PERMISSION"),
                                 (404, "AI_MODEL_UNAVAILABLE"), (429, "AI_PROVIDER_RATE")]:
                with self.subTest(provider=provider, status=status), self.assertRaises(StudioError) as raised:
                    await self.invoke(provider, {"error": {"message": "fixture-key secret response"}}, status=status)
                self.assertEqual(raised.exception.code, code)
                self.assertNotIn("fixture-key", str(raised.exception))
                self.assertEqual(len(self.requests), 1)

    async def test_quota_failure_and_malformed_response_never_release_content(self):
        for provider in MODELS:
            with self.assertRaises(StudioError) as raised:
                await self.invoke(provider, {"error": {"message": "credit balance too low fixture-key"}}, status=400)
            self.assertEqual(raised.exception.code, "AI_PROVIDER_QUOTA")
            self.assertNotIn("fixture-key", str(raised.exception))
            with self.assertRaises(StudioError) as raised:
                await self.invoke(provider, [])
            self.assertEqual(raised.exception.code, "AI_INVALID_OUTPUT")

    async def test_incomplete_and_schema_invalid_outputs_are_rejected(self):
        import copy
        for provider in MODELS:
            body = copy.deepcopy(BODIES[provider])
            if provider == "anthropic":
                body["content"][0]["input"] = {"caption": 123}
            else:
                body["candidates"][0]["content"]["parts"][0]["text"] = '{"caption":123}'
            with self.assertRaises(StudioError) as raised:
                await self.invoke(provider, body)
            self.assertEqual(raised.exception.code, "AI_INVALID_OUTPUT")
            self.assertEqual(self.recorded.kwargs["error_code"], "invalid_output")
            body = copy.deepcopy(BODIES[provider])
            if provider == "anthropic":
                body["stop_reason"] = "max_tokens"
            else:
                body["candidates"][0]["finishReason"] = "MAX_TOKENS"
            with self.assertRaises(StudioError):
                await self.invoke(provider, body)


class ProviderSettings(unittest.IsolatedAsyncioTestCase):
    async def test_provider_change_requires_corresponding_new_key(self):
        row = {"mode": "byok", "provider": "openai", "model": "gpt-4.1-mini", "encrypted_api_key": "old-cipher"}
        with patch.object(ai_runtime, "_row", AsyncMock(return_value=row)), patch.object(ai_runtime, "sb_update", AsyncMock()) as update:
            with self.assertRaises(ai_runtime.AiRuntimeError):
                await ai_runtime.save_settings(client_id="a", user_id="u", mode="byok", provider="google",
                    model=MODELS["google"], api_key=None)
        update.assert_not_awaited()

    async def test_save_uses_selected_provider_encrypts_key_and_returns_only_public_state(self):
        for provider in MODELS:
            saved = {}
            async def insert(table, payload, returning):
                saved.update(payload)
            with patch.object(ai_runtime, "_row", AsyncMock(side_effect=lambda cid: saved or None)), \
                 patch.object(ai_runtime, "validate_credential", AsyncMock()) as check, \
                 patch.object(ai_runtime, "encrypt_secret", return_value="ciphertext-fixture"), \
                 patch.object(ai_runtime, "sb_insert", AsyncMock(side_effect=insert)):
                result = await ai_runtime.save_settings(client_id="a", user_id="u", mode="byok", provider=provider,
                    model=MODELS[provider], api_key="fixture-private-key")
            check.assert_awaited_once_with(provider, "fixture-private-key", MODELS[provider])
            self.assertEqual(saved["provider"], provider)
            self.assertEqual(saved["updated_by"], "u")
            self.assertEqual(saved["encrypted_api_key"], "ciphertext-fixture")
            self.assertEqual(result["provider"], provider)
            self.assertTrue(result["has_credential"])
            self.assertNotIn("fixture-private-key", str(result))
            self.assertNotIn("ciphertext-fixture", str(result))

    async def test_provider_model_mismatch_and_managed_non_openai_rejected(self):
        for mode, model in [("byok", "gpt-4.1-mini"), ("platform_managed", MODELS["google"])]:
            with self.assertRaises(ai_runtime.AiRuntimeError):
                await ai_runtime.save_settings(client_id="a", user_id="u", mode=mode, provider="google", model=model, api_key="fixture")

    async def test_provider_tenant_and_model_are_resolved_without_global_key(self):
        for provider in MODELS:
            row = {"mode": "byok", "provider": provider, "model": MODELS[provider], "encrypted_api_key": "cipher"}
            with patch.object(ai_runtime, "_row", AsyncMock(return_value=row)), \
                 patch.object(ai_runtime, "decrypt_secret", return_value="tenant-key"), \
                 patch.dict(os.environ, {"OPENAI_API_KEY": "global-never-used"}):
                runtime = await ai_runtime.resolve("tenant-a", requested_model="gpt-4.1")
            self.assertEqual((runtime.provider, runtime.model, runtime.api_key), (provider, MODELS[provider], "tenant-key"))

    async def test_each_direct_text_engine_executes_with_selected_provider(self):
        from services import ai_summary, intelligence
        for provider in MODELS:
            runtime = ai_runtime.AiRuntime("a", "byok", provider, MODELS[provider], "fixture")
            with patch.object(ai_runtime, "resolve", AsyncMock(return_value=runtime)), \
                 patch("services.brand_brain.brand_block", AsyncMock(return_value="")), \
                 patch.object(adapters, "structured_json", AsyncMock(return_value={"caption": "ok"})) as generate, \
                 patch.object(httpx, "AsyncClient") as openai_client:
                self.assertEqual(await ai_summary._call_openai_json("brief", "a"), {"caption": "ok"})
                self.assertEqual(generate.await_args.args[0].provider, provider)
                self.assertEqual(await intelligence._call_provider(client_id="a", payload={}, schema={"name":"fixture", "schema":SCHEMA}, instructions="brand"), {"caption":"ok"})
                self.assertEqual(generate.await_args.args[0].provider, provider)
                self.assertEqual(generate.await_count, 2)
            openai_client.assert_not_called()

    async def test_revocation_retains_provider_without_platform_fallback(self):
        for provider in MODELS:
            row = {"mode":"byok", "provider":provider, "model":MODELS[provider], "encrypted_api_key":"old"}
            async def update(table, *, filters, patch, returning):
                self.assertEqual(filters, {"client_id":"eq.a"})
                row.update(patch)
            with patch.object(ai_runtime, "_row", AsyncMock(return_value=row)), \
                 patch.object(ai_runtime, "sb_update", AsyncMock(side_effect=update)):
                settings = await ai_runtime.revoke_credential(client_id="a", user_id="admin")
                self.assertEqual(settings["provider"], provider)
                self.assertFalse(settings["has_credential"])
                with self.assertRaises(ai_runtime.AiRuntimeError):
                    await ai_runtime.resolve("a")

    async def test_validation_only_gets_selected_provider_model_without_generation(self):
        for provider in MODELS:
            client = AsyncMock()
            client.__aenter__.return_value = client
            client.get.return_value = httpx.Response(200, json={"id": MODELS[provider]})
            with patch.object(ai_runtime.httpx, "AsyncClient", return_value=client):
                await ai_runtime.validate_credential(provider, "fixture-key", MODELS[provider])
            client.post.assert_not_awaited()
            self.assertNotIn("fixture-key", client.get.await_args.args[0])

    async def test_other_providers_search_with_their_own_tool_never_openai(self):
        # Gemini/Claude com chave própria pesquisam pela ferramenta do próprio provedor (tenant_ai), nunca pela OpenAI.
        from services import web_research
        from services.external_intel import tenant_ai
        web_research._CACHE.clear()
        runtime = ai_runtime.AiRuntime("a", "byok", "google", MODELS["google"], "fixture")
        own = AsyncMock(return_value=("resposta", [{"title": "A", "url": "https://a.com/x"}]))
        with patch.object(ai_runtime, "resolve", AsyncMock(return_value=runtime)), \
             patch.object(web_research, "enabled", return_value=True), \
             patch.object(tenant_ai, "_call", own), \
             patch.object(web_research.httpx, "AsyncClient") as openai_factory:
            text = await web_research.research("a", "question", feature="fixture")
        self.assertIn("https://a.com/x", text)
        own.assert_awaited_once()
        self.assertIs(own.await_args.args[0], runtime)
        openai_factory.assert_not_called()
        web_research._CACHE.clear()


class ProviderErrorDetailTests(unittest.TestCase):
    def test_detail_keeps_reason_and_hides_secrets(self):
        from services.ai_providers import provider_error_detail
        response = httpx.Response(400, json={"type": "error", "error": {
            "type": "invalid_request_error",
            "message": "max_tokens: 40000 > 32000, which is the maximum allowed. key sk-ant-api03-abcdefghijklmnop"}})
        detail = provider_error_detail(response)
        self.assertIn("invalid_request_error", detail)
        self.assertIn("max_tokens: 40000 > 32000", detail)
        self.assertNotIn("sk-ant", detail)
        self.assertEqual(provider_error_detail(httpx.Response(400, text="not json")), "-")


class ClaudeForcedToolFallbackTests(unittest.IsolatedAsyncioTestCase):
    SCHEMA = {"type": "object", "additionalProperties": False, "required": ["answer"],
              "properties": {"answer": {"type": "string"}}}

    def setUp(self):
        from services import ai_providers
        ai_providers._AUTO_TOOL_MODELS.clear()

    async def _run(self, responses):
        from services import ai_providers
        sent = []

        def handler(request):
            sent.append(json.loads(request.content))
            return responses.pop(0)
        transport = httpx.MockTransport(handler)
        real = httpx.AsyncClient
        runtime = ai_runtime.AiRuntime("roove", "byok", "anthropic", "claude-sonnet-5-5", "sk-ant-x")
        with patch.object(ai_providers.httpx, "AsyncClient", lambda **kw: real(transport=transport)), \
             patch.object(ai_providers, "track"):
            result = await ai_providers.structured_json(runtime, instructions="sys", prompt="p", schema=self.SCHEMA,
                                                        feature="mugo_ia")
        return result, sent

    async def test_retries_with_auto_when_model_rejects_forced_tool(self):
        refused = httpx.Response(400, json={"type": "error", "error": {"type": "invalid_request_error",
                                 "message": 'tool_choice: type "tool" and "any" are not supported for this model.'}})
        ok = httpx.Response(200, json={"stop_reason": "tool_use", "usage": {"input_tokens": 5, "output_tokens": 3},
                                       "content": [{"type": "tool_use", "name": "submit_result", "input": {"answer": "oi"}}]})
        result, sent = await self._run([refused, ok])
        self.assertEqual(result, {"answer": "oi"})
        self.assertEqual(sent[0]["tool_choice"]["type"], "tool")
        self.assertEqual(sent[1]["tool_choice"]["type"], "auto")
        self.assertIn("submit_result", sent[1]["system"])
        # Próxima chamada já vai direto em "auto" (sem a recusa de novo).
        ok2 = httpx.Response(200, json={"stop_reason": "tool_use", "usage": {},
                                        "content": [{"type": "tool_use", "name": "submit_result", "input": {"answer": "b"}}]})
        _, sent2 = await self._run([ok2])
        self.assertEqual(len(sent2), 1)
        self.assertEqual(sent2[0]["tool_choice"]["type"], "auto")

    async def test_auto_text_json_accepted_only_if_valid(self):
        from services import ai_providers
        ai_providers._AUTO_TOOL_MODELS.add("claude-sonnet-5-5")
        text = httpx.Response(200, json={"stop_reason": "end_turn", "usage": {},
                                         "content": [{"type": "text", "text": '```json\n{"answer": "texto"}\n```'}]})
        result, _ = await self._run([text])
        self.assertEqual(result, {"answer": "texto"})
        bad = httpx.Response(200, json={"stop_reason": "end_turn", "usage": {},
                                        "content": [{"type": "text", "text": "não sei"}]})
        with self.assertRaises(ai_runtime.AiRuntimeError) as ctx:
            await self._run([bad])
        self.assertEqual(ctx.exception.code, "AI_INVALID_OUTPUT")

    async def test_other_400_is_not_retried(self):
        bad = httpx.Response(400, json={"type": "error", "error": {"type": "invalid_request_error", "message": "prompt is too long"}})
        with self.assertRaises(ai_runtime.AiRuntimeError):
            await self._run([bad])
