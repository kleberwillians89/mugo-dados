"""Inteligência reaproveitada nos demais módulos (PR 5): sem pesquisa nova, sugestões só como rascunho."""
import unittest
from unittest.mock import AsyncMock, patch

from services import intel_digest, intel_modules
from services.external_intel import engine

INSIGHTS = [
    {"id": "e1", "module": "ecommerce", "created_at": "2026-12-02T10:00:00Z",
     "sources": [{"n": 1, "title": "Alta de bodies", "url": "https://n.com/a", "source_name": "N"}],
     "recommendations": [{"title": "Coleção cápsula", "kind": "colecao", "action": "Lançar cápsula", "sources": [1]},
                         {"title": "Benchmark Alo", "kind": "benchmarking", "sources": []}]},
    {"id": "e0", "module": "ecommerce", "created_at": "2026-11-01T10:00:00Z", "sources": [],
     "recommendations": [{"title": "Antiga", "kind": "colecao", "sources": []}]},
    {"id": "s1", "module": "social_media", "created_at": "2026-12-02T09:00:00Z", "sources": [],
     "recommendations": [{"title": "Reels de rotina", "kind": "pauta", "sources": []}]},
]
NEWS = [{"id": "c1", "title": "Mercado cresce", "url": "https://g1.com/m", "source": "g1", "recommended_action": "Post sobre o tema",
         "category": "mercado", "created_at": "2026-12-02T08:00:00Z"}]
REFS = [{"title": "Ref", "url": "https://r.com", "source_name": "R"}, {"title": "Ruim", "url": "http://x.com"}]


class ComposeTests(unittest.TestCase):
    def test_each_screen_gets_its_slice_from_latest_insight(self):
        whatsapp = intel_digest.compose("whatsapp", INSIGHTS, NEWS, REFS)
        titles = [i["title"] for i in whatsapp["items"]]
        self.assertEqual(titles, ["Coleção cápsula", "Reels de rotina"])  # tipos de mensagem; insight antigo ignorado
        self.assertEqual(whatsapp["items"][0]["sources"][0]["url"], "https://n.com/a")
        self.assertFalse(whatsapp["searched"])
        dashboard = intel_digest.compose("dashboard", INSIGHTS, NEWS, REFS)
        self.assertIn("Mercado cresce", [i["title"] for i in dashboard["items"]])
        library = intel_digest.compose("biblioteca", INSIGHTS, NEWS, REFS)
        self.assertEqual(library["items"], [])
        self.assertEqual([r["url"] for r in library["references"]], ["https://r.com"])  # sem https fica fora


class DigestTests(unittest.IsolatedAsyncioTestCase):
    async def test_digest_never_searches_nor_calls_ai(self):
        select = AsyncMock(side_effect=lambda table, **kw: {"intel_insights": INSIGHTS, "studio_clippings": NEWS, "intel_results": REFS}[table])
        with patch.object(intel_digest, "sb_select", new=select), \
                patch.object(engine, "search", new=AsyncMock()) as search, \
                patch("services.studio_llm.llm_json", new=AsyncMock()) as llm:
            for consumer in intel_digest.CONSUMERS:
                await intel_digest.digest("roove", consumer)
        search.assert_not_awaited()
        llm.assert_not_awaited()

    async def test_missing_tables_do_not_break_screen(self):
        with patch.object(intel_digest, "sb_select", new=AsyncMock(side_effect=RuntimeError("relation does not exist"))):
            out = await intel_digest.digest("roove", "dashboard")
        self.assertEqual(out["items"], [])

    async def test_channel_draft_is_briefing_never_a_send(self):
        create = AsyncMock(return_value={"id": "b1"})
        with patch.object(intel_modules, "_insight", new=AsyncMock(return_value=INSIGHTS[0])), \
                patch("services.studio_briefs.create_brief", new=create):
            out = await intel_digest.to_draft("roove", "whatsapp", origin="insight", item_id="e1", index=0, user_id="u", author="Equipe")
        self.assertEqual(out["kind"], "briefing")
        request = create.await_args.kwargs["request"]
        self.assertIn("[WhatsApp]", request)
        self.assertIn("nada é enviado, disparado ou publicado sem aprovação", request)
        self.assertEqual(create.await_args.kwargs["links"], ["https://n.com/a"])

    async def test_calendar_uses_calendar_draft(self):
        to_draft = AsyncMock(return_value={"kind": "calendario", "id": "cal1", "already": False})
        with patch.object(intel_modules, "_insight", new=AsyncMock(return_value=INSIGHTS[2])), \
                patch.object(intel_modules, "to_draft", new=to_draft):
            out = await intel_digest.to_draft("roove", "calendario", origin="insight", item_id="s1", index=0, user_id="u", author="Equipe")
        self.assertEqual(out["kind"], "calendario")


if __name__ == "__main__":
    unittest.main()
