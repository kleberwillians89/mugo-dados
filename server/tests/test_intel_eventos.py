import unittest
from unittest.mock import AsyncMock, patch

from services import intel_modules
from services.studio_calendar import StudioError


class EventIntelTests(unittest.IsolatedAsyncioTestCase):
    async def test_limit_blocks_research(self):
        with (patch("services.platform_ai.enabled", new_callable=AsyncMock, return_value=True),
              patch("services.external_intel.config.engine_enabled", return_value=True),
              patch("services.external_intel.store.claim_feature", new_callable=AsyncMock,
                    return_value={"ok": False, "reason": "tenant_limit"}) as claim,
              patch("services.external_intel.engine.search", new_callable=AsyncMock) as search):
            with self.assertRaisesRegex(StudioError, "INTEL_LIMIT"):
                await intel_modules.generate("m2", "eventos", user_id=None)
            claim.assert_awaited_once_with("m2", "recomendacoes", ref="eventos")
            search.assert_not_awaited()

    async def test_public_search_and_source_validation(self):
        with patch("services.external_intel.engine.search", new_callable=AsyncMock, return_value={
            "status": "ok", "items": [{"title": "Feira", "url": "https://example.org/feira"},
                                      {"title": "Inválida", "url": "https://localhost/test"}],
        }) as search:
            plan = intel_modules.plan_searches("eventos", {"segment": "corrida", "city": "Campinas",
                                                          "private": "receita interna"})
            result = await intel_modules._research("m2", "eventos", plan + [{"need": "news", "query": "dev@example.org"}])
            self.assertEqual(search.await_count, 2)
            for call in search.await_args_list:
                query = call.args[0]
                self.assertIn("corrida Campinas", query.query)
                self.assertNotIn("receita", query.query)
                self.assertEqual(query.extra["route"], ["tavily", "serpapi", "brave"])
            self.assertEqual(len(result["items"]), 1)
            recs = intel_modules.validate_recommendations("eventos", [
                {"tipo": "evento", "titulo": "Feira", "fontes": [1, 2], "data_evento": "há 2 dias"},
                {"tipo": "evento", "titulo": "Sem fonte", "fontes": [2]},
            ], 1, items=result["items"])
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0]["sources"], [1])
            self.assertEqual(recs[0]["event_date"], "data a confirmar")

    async def test_calendar_draft_does_not_use_ai(self):
        with (patch.object(intel_modules, "_insight", new_callable=AsyncMock, return_value={
            "module": "eventos", "recommendations": [{"title": "Feira", "sources": [1]}],
            "sources": [{"n": 1, "url": "https://example.org/feira"}],
        }), patch.object(intel_modules, "sb_update", new_callable=AsyncMock),
              patch("services.studio_llm.llm_json", new_callable=AsyncMock) as ai,
              patch("services.studio_calendar.create_item", new_callable=AsyncMock, return_value={"id": "p1"}) as create):
            result = await intel_modules.to_draft("m2", "r1", 0, user_id="uid", author="Mugô")
            self.assertEqual(result["kind"], "calendario")
            self.assertIn("https://example.org/feira", create.await_args.args[1]["rationale"])
            ai.assert_not_awaited()
