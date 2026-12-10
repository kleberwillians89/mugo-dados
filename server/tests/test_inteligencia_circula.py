"""A inteligência circula: o Clipping conhece a marca e o que ele descobre chega às IAs que criam."""
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import brand_brain, clipping_intel as ci, monthly_report as mr, mugo_ia as mi
from services import studio_clipping as sc, studio_intelligence as si

NEWS = {"title": "Setor cresce", "source": "Valor", "kind": "tema", "sentiment": "positivo", "relevant": True, "status": "lido", "relevance": 70,
        "criticality": "baixa", "summary": "RESUMO", "justification": "IMPORTA", "recommended_action": "ACAO", "opportunities": ["OP"], "risks": ["RISCO"]}
CRISIS = {**NEWS, "title": "Golpe com a marca", "kind": "marca", "sentiment": "negativo", "status": "novo", "relevance": 95, "criticality": "critica"}


class ClippingKnowsTheBrandTests(unittest.IsolatedAsyncioTestCase):
    async def test_analysis_gets_products_and_brand(self):
        with patch("services.brand_brain.brand_block", AsyncMock(return_value="CÉREBRO: público jovem")) as brain, \
                patch("services.studio_intelligence._top_products", AsyncMock(return_value=[{"produto": "Legging Capri"}])):
            text = await sc.full_context("roove", "Roove", {"brand_terms": ["Roove"]})
        for part in ("MARCA: Roove", "público jovem", "Legging Capri"):
            self.assertIn(part, text)
        self.assertEqual(brain.await_args.args, ("roove", "clipping"))

    async def test_no_store_or_brain_still_works(self):
        with patch("services.brand_brain.brand_block", AsyncMock(side_effect=RuntimeError)), \
                patch("services.studio_intelligence._top_products", AsyncMock(side_effect=RuntimeError)):
            self.assertIn("MARCA: Roove", await sc.full_context("roove", "Roove", {"brand_terms": ["Roove"]}))

    def test_internal_notes_stay_out(self):
        text = brand_brain.render("clipping", business={"segment": "moda", "strategic_notes": "SEGREDO", "commercial_context": "MARGEM"}, profile={}, memory="", voice=None)
        self.assertIn("moda", text)
        self.assertNotIn("SEGREDO", text)
        self.assertNotIn("MARGEM", text)

    async def test_rivals_come_from_both_places_and_news_gets_the_right_name(self):
        with patch.object(ci, "sb_select", AsyncMock(return_value=[{"name": "alo"}, {"name": "Lululemon"}])):
            names = await ci.rivals("roove", {"competitor_terms": ["Alo"]})
        self.assertEqual(names, ["Alo", "Lululemon"])
        self.assertEqual(ci.which_rival({"title": "Lululemon abre loja em SP"}, names, "concorrentes"), "Lululemon")
        self.assertEqual(ci.which_rival({"title": "Diálogo sobre o setor"}, names, "concorrentes"), "concorrentes")


class IntelligenceTravelsTests(unittest.IsolatedAsyncioTestCase):
    async def section(self, rows):
        with patch.object(si, "sb_select", AsyncMock(return_value=rows)):
            return await si._clipping("roove")

    async def test_package_carries_the_whole_analysis(self):
        text = str(await self.section([NEWS]))
        for part in ("RESUMO", "IMPORTA", "ACAO", "OP", "RISCO"):
            self.assertIn(part, text)

    async def test_old_database_falls_back(self):
        with patch.object(si, "sb_select", AsyncMock(side_effect=[RuntimeError("column"), [{k: NEWS[k] for k in ("title", "source", "kind", "sentiment", "relevant")}]])):
            self.assertEqual((await si._clipping("roove"))["noticias"][0]["manchete"], "Setor cresce")

    async def test_unreviewed_crisis_never_reaches_the_client(self):
        section = await self.section([NEWS, CRISIS])
        self.assertIn("Golpe", str(section))
        safe = si.client_safe_clipping(section)
        self.assertNotIn("Golpe", str(safe))
        self.assertNotIn("IMPORTA", str(safe))
        with patch.object(mi, "sb_select", AsyncMock(return_value=[NEWS, CRISIS])):
            self.assertIn("Golpe", str(await mi._clipping("roove")))
            self.assertNotIn("Golpe", str(await mi._clipping("roove", team=False)))
        with patch.object(mr, "sb_select", AsyncMock(return_value=[CRISIS, NEWS])):
            self.assertNotIn("Golpe", str(await mr._news("roove", "2026-11")))

    async def test_saved_recommendations_reach_the_ai_without_new_search(self):
        async def select(table, **kw):
            self.assertEqual(kw["filters"]["client_id"], "eq.roove")
            if table == "intel_insights":
                return [{"module": "social_media", "recommendations": [{"title": "NOVA", "why": "x", "action": "y"}], "created_at": "2026-12-08"},
                        {"module": "social_media", "recommendations": [{"title": "VELHA"}], "created_at": "2026-11-20"},
                        {"module": "prospeccao", "recommendations": [{"title": "EMPRESA"}]}]
            return [{"title": "Case", "source_name": "Meio", "snippet": "trecho"}]
        with patch.object(si, "sb_select", select), patch("services.external_intel.engine.search", AsyncMock()) as search:
            text = str(await si._market_intel("roove"))
        self.assertIn("NOVA", text)
        self.assertIn("Case", text)
        self.assertNotIn("VELHA", text)
        self.assertNotIn("EMPRESA", text)
        search.assert_not_awaited()

    async def test_missing_tables_are_silent(self):
        with patch.object(si, "sb_select", AsyncMock(side_effect=RuntimeError)):
            self.assertEqual(await si._market_intel("roove"), {})
            self.assertEqual(await si.external_signals("roove"), "")

    def test_intelligence_is_not_the_first_thing_cut(self):
        order = si.PROMPT_ORDER
        self.assertEqual(len(order), len(set(order)))
        self.assertLess(order.index("clipping"), order.index("ultima_analise"))
        self.assertLess(order.index("inteligencia_externa"), order.index("biblioteca"))


if __name__ == "__main__":
    unittest.main()
