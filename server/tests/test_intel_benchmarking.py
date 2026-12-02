import unittest
from unittest.mock import AsyncMock, patch
from urllib.robotparser import RobotFileParser

from services import benchmark, intel_modules
from services.studio_calendar import StudioError


class BenchmarkIntelTests(unittest.IsolatedAsyncioTestCase):
    async def test_credit_before_reading(self):
        with (patch("services.platform_ai.enabled", new_callable=AsyncMock, return_value=True),
              patch("services.external_intel.config.engine_enabled", return_value=True),
              patch("services.external_intel.store.claim_feature", new_callable=AsyncMock,
                    return_value={"ok": False, "reason": "tenant_limit"}) as claim,
              patch("services.external_intel.engine.read_page", new_callable=AsyncMock) as read):
            with self.assertRaisesRegex(StudioError, "INTEL_LIMIT"):
                await intel_modules.generate("ruah", "benchmarking", user_id=None)
            claim.assert_awaited_once_with("ruah", "concorrentes", ref="benchmarking")
            read.assert_not_awaited()

    async def test_only_public_allowed_pages_and_literal_facts(self):
        policy = RobotFileParser()
        policy.parse(["User-agent: *", "Disallow: /ofertas"])
        root = "https://loja.example.org/"
        home = "Frete grátis acima de R$ 150,00. [Oferta](/ofertas) [Login](/account) [Externo](https://other.example.org/produtos/x)"
        product = "Produto X. R$ 89,90. 10% OFF."
        def page(content, url):
            return {"items": [{"url": url, "title": "Loja", "content": content, "collected_at": "2026-12-02T20:00:00Z"}]}
        with (patch.object(benchmark, "sb_select", new_callable=AsyncMock, side_effect=[
              [{"id": "c1", "name": "Loja", "website": root},
               {"id": "c2", "name": "Inválido", "website": "https://localhost/"}],
              [{"competitor_id": "c1", "url": root + "produtos/x?utm_source=foo"}],
              ]), patch("services.benchmark_prices.public_robots", new_callable=AsyncMock, return_value=policy),
              patch("services.external_intel.engine.read_page", new_callable=AsyncMock,
                    side_effect=[page(home, root), page(product, root + "produtos/x")]) as read):
            items = await benchmark.public_page_evidence("ruah")
        self.assertEqual([call.args[0] for call in read.await_args_list], [root, root + "produtos/x"])
        self.assertEqual([item["url"] for item in items], [root, root + "produtos/x"])
        saved = intel_modules.public_sources(items)
        self.assertTrue(all("content" not in item and "snippet" not in item for item in saved))
        self.assertIn("R$ 89,90", saved[1]["facts"][0]["text"])
        self.assertEqual(saved[1]["collected_at"], "2026-12-02T20:00:00Z")
        recs = intel_modules.validate_recommendations("benchmarking", [
            {"tipo": "benchmarking", "titulo": "Sem fonte", "fontes": [3]},
            {"tipo": "benchmarking", "titulo": "Inventado", "fontes": [2], "descricao": "R$ 900"},
            {"tipo": "benchmarking", "titulo": "Oferta", "fontes": [2]},
        ], len(items))
        self.assertEqual([rec["title"] for rec in recs], ["Oferta"])

    async def test_brief_is_prebuilt_without_ai(self):
        with (patch.object(intel_modules, "_insight", new_callable=AsyncMock, return_value={
            "module": "benchmarking", "recommendations": [{"title": "Oferta", "sources": [1]}],
            "sources": [{"n": 1, "url": "https://example.org/oferta"}],
        }), patch.object(intel_modules, "sb_update", new_callable=AsyncMock),
              patch("services.studio_llm.llm_json", new_callable=AsyncMock) as ai,
              patch("services.studio_briefs.create_brief", new_callable=AsyncMock, return_value={"id": "b1"}) as create):
            result = await intel_modules.to_draft("ruah", "r1", 0, user_id="uid", author="Mugô")
        self.assertEqual(result["kind"], "briefing")
        self.assertEqual(create.await_args.kwargs["links"], ["https://example.org/oferta"])
        self.assertTrue(create.await_args.kwargs["prebuilt"])
        ai.assert_not_awaited()
