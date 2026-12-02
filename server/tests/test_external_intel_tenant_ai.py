"""Busca pela IA da própria empresa (Claude/OpenAI com chave própria), sem rede real."""
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from services import ai_runtime, web_research
from services.external_intel import budget, engine, providers, tenant_ai
from services.external_intel.models import NEED_NEWS
from services.external_intel.providers.base import ProviderError, UPSTREAM, FetchResult, Provider

CLAUDE_BODY = {
    "content": [
        {"type": "server_tool_use", "name": "web_search", "input": {"query": "Roove"}},
        {"type": "web_search_tool_result", "content": [
            {"type": "web_search_result", "title": "Roove lança coleção", "url": "https://moda.com/roove", "page_age": "2 days ago"},
            {"type": "web_search_result", "title": "Interno", "url": "https://10.0.0.1/x"},
        ]},
        {"type": "text", "text": "A Roove lançou coleção nova.", "citations": [
            {"type": "web_search_result_location", "title": "Roove lança coleção", "url": "https://moda.com/roove",
             "cited_text": "coleção nova"}]},
    ],
    "usage": {"input_tokens": 1200, "output_tokens": 90, "server_tool_use": {"web_search_requests": 1}},
}


def claude_runtime(mode="byok"):
    return ai_runtime.AiRuntime("roove", mode, "anthropic", "claude-sonnet-5-5", "sk-ant-secret")


class ParseTests(unittest.TestCase):
    def test_anthropic_sources_and_text(self):
        text, sources = tenant_ai.parse_anthropic(CLAUDE_BODY)
        self.assertEqual(text, "A Roove lançou coleção nova.")
        self.assertIn("https://moda.com/roove", [s["url"] for s in sources])
        footer = tenant_ai.sources_footer(sources)
        self.assertIn("https://moda.com/roove", footer)
        self.assertNotIn("10.0.0.1", footer)  # URL interna nunca vira fonte
        self.assertEqual(footer.count("https://moda.com/roove"), 1)

    def test_openai_annotations(self):
        body = {"output": [{"type": "message", "content": [{"type": "output_text", "text": "ok", "annotations": [
            {"type": "url_citation", "url": "https://a.com", "title": "A"}]}]}]}
        self.assertEqual(tenant_ai.parse_openai(body), ("ok", [{"title": "A", "url": "https://a.com"}]))


class CallTests(unittest.IsolatedAsyncioTestCase):
    async def test_claude_request_uses_tenant_key_and_search_tool(self):
        seen = {}

        def handler(request):
            seen["headers"] = dict(request.headers)
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json=CLAUDE_BODY)
        with patch("services.ai_usage.track") as track:
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
                items = await tenant_ai.search_items(claude_runtime(), query="Roove skinwear", need="market",
                                                     feature="mugo_ia", client=http)
        self.assertEqual(seen["headers"]["x-api-key"], "sk-ant-secret")
        self.assertEqual(seen["body"]["tools"][0]["type"], tenant_ai.ANTHROPIC_TOOL)
        self.assertEqual(seen["body"]["tools"][0]["max_uses"], 1)
        self.assertEqual([i["url"] for i in items], ["https://moda.com/roove", "https://moda.com/roove"])
        self.assertIsNone(items[0]["published_at"])  # "2 days ago" não vira data
        self.assertEqual(track.call_args.kwargs["credential_mode"], "byok")  # aparece no Consumo de IA da empresa

    async def test_provider_error_is_silent_and_key_never_leaks(self):
        with patch("services.ai_usage.track"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda r: httpx.Response(400, json={"error": {"message": "web search disabled sk-ant-secret"}}))) as http:
                with self.assertRaises(tenant_ai.TenantSearchUnavailable) as ctx:
                    await tenant_ai.search_items(claude_runtime(), query="x", need="market", feature="f", client=http)
        self.assertNotIn("sk-ant", str(ctx.exception))

    async def test_web_research_now_works_with_claude(self):
        web_research._CACHE.clear()
        with patch.object(ai_runtime, "resolve", AsyncMock(return_value=claude_runtime())), \
                patch.object(tenant_ai, "_call", AsyncMock(return_value=tenant_ai.parse_anthropic(CLAUDE_BODY))), \
                patch.dict(os.environ, {"AI_WEB_SEARCH": "on"}):
            text = await web_research.research("roove", "concorrentes da Roove", feature="mugo_ia_mercado")
        self.assertIn("A Roove lançou coleção nova.", text)
        self.assertIn("Fontes:", text)
        web_research._CACHE.clear()


GEMINI_BODY = {
    "candidates": [{"content": {"parts": [{"text": "Mercado de skinwear cresce."}]}, "finishReason": "STOP",
                    "groundingMetadata": {
                        "groundingChunks": [
                            {"web": {"uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AAA", "title": "moda.com"}},
                            {"web": {"uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/BBB", "title": "quebrado.com"}}],
                        "groundingSupports": [{"segment": {"text": "skinwear cresce"}, "groundingChunkIndices": [0]}]}}],
    "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 20},
}


class GeminiTests(unittest.IsolatedAsyncioTestCase):
    async def test_grounding_redirects_resolved_to_original(self):
        def handler(request):
            if request.url.host == "generativelanguage.googleapis.com":
                assert request.headers["x-goog-api-key"] == "g-key"
                assert json.loads(request.content)["tools"] == [{"google_search": {}}]
                return httpx.Response(200, json=GEMINI_BODY)
            if request.url.path.endswith("/AAA"):
                return httpx.Response(302, headers={"location": "https://moda.com/skinwear"})
            return httpx.Response(404)
        runtime = ai_runtime.AiRuntime("x", "byok", "google", "gemini-2.5-flash", "g-key")
        with patch("services.ai_usage.track"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
                items = await tenant_ai.search_items(runtime, query="skinwear", need="market", feature="f", client=http)
        self.assertEqual([i["url"] for i in items], ["https://moda.com/skinwear"])  # quebrado é descartado
        self.assertEqual(items[0]["provider"], "gemini_empresa")
        self.assertEqual(items[0]["snippet"], "skinwear cresce")


class Failing(Provider):
    name = "brave"
    needs = frozenset({NEED_NEWS})

    def __init__(self):
        super().__init__("k")

    async def fetch(self, query, client):
        raise ProviderError("brave", UPSTREAM, status=503)


class EngineFallbackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        engine.reset_state()
        engine._listeners.clear()
        self.env = patch.dict(os.environ, {"EXTERNAL_INTEL_ENGINE": "on", "EXTERNAL_INTEL_BUDGET": "memory",
                                           "INTEL_BRAVE_MONTHLY_UNITS": "10", "EXTERNAL_INTEL_TENANT_AI_FALLBACK": ""})
        self.env.start()
        budget.set_gate(budget.MemoryBudget())
        providers.set_override({"brave": Failing()})

    def tearDown(self):
        self.env.stop()
        providers.set_override(None)
        budget.set_gate(None)
        engine.reset_state()

    async def test_tenant_claude_searches_when_providers_fail(self):
        items = [tenant_ai.make_item(title="Notícia", url="https://n.com/1", provider="claude_empresa", need="news")]
        with patch.object(ai_runtime, "resolve", AsyncMock(return_value=claude_runtime())), \
                patch.object(tenant_ai, "search_items", AsyncMock(return_value=items)) as search:
            result = await engine.news("Roove", client_id="roove", feature="mugo_ia")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["provider"], "claude_empresa")
        self.assertEqual([t["provider"] for t in result["providers_tried"]], ["brave", "claude_empresa"])
        search.assert_awaited_once()

    async def test_platform_managed_never_uses_mugo_ai_money(self):
        with patch.object(ai_runtime, "resolve", AsyncMock(return_value=ai_runtime.AiRuntime(
                "ruah", "platform_managed", "openai", "gpt-4.1", "k"))), \
                patch.object(tenant_ai, "search_items", AsyncMock()) as search:
            result = await engine.news("Ruah", client_id="ruah", feature="mugo_ia")
        self.assertEqual(result["status"], engine.STATUS_UNAVAILABLE)
        search.assert_not_awaited()

    async def test_switch_off_and_no_tenant(self):
        with patch.object(tenant_ai, "search_items", AsyncMock()) as search:
            with patch.dict(os.environ, {"EXTERNAL_INTEL_TENANT_AI_FALLBACK": "off"}):
                await engine.news("Roove a", client_id="roove", feature="f")
            await engine.news("Roove b", client_id=None, feature="f")
        search.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
