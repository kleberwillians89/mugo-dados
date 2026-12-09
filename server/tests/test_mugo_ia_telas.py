"""Mugô IA em todas as telas: contexto do item aberto, conversa por tela, períodos, conta de ROAS e tempo de resposta."""
import asyncio
import re
import sys
import time
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from routes import studio as routes
from services import mugo_ia as mi
from services import mugo_ia_screen as ms
from services.mugo_ia_reads import plan, roas_scenario, windows
from services.studio_calendar import StudioError

TODAY = date(2026, 12, 9)
CTX = {"package": {}, "live": {}, "gaps": []}
OK = {"answer": "ok", "on_topic": True, "sources": [], "used_chunks": [], "new_facts": [], "follow_ups": [], "acoes": []}


def paid(provider, spend, revenue, start="2026-11-09", end="2026-12-08", key="revenue"):
    return {"name": "get_paid_media", "provider": provider, "start": start, "end": end, "status": "returned",
            "data": {"totals": {"spend": spend, key: revenue} if spend is not None else {}}}


class ScreenTests(unittest.TestCase):
    def test_every_screen_of_the_app_is_known_by_the_backend(self):
        text = (Path(__file__).resolve().parents[2] / "src/components/mugoIA/assist.ts").read_text(encoding="utf-8")
        screens = set(re.findall(r"^  ([a-z_]+): \{ label:", text, re.M))
        self.assertGreater(len(screens), 40)
        self.assertEqual(screens, set(mi.SCREENS))

    def test_conversation_is_stable_and_never_mixes(self):
        base = ms.conversation_for("roove", "u1", "planning", "planejamento", "p1")
        self.assertEqual(base, ms.conversation_for("roove", "u1", "planning", "planejamento", "p1"))
        UUID(base)
        others = {ms.conversation_for(*a) for a in (("ruah", "u1", "planning", "planejamento", "p1"), ("roove", "u2", "planning", "planejamento", "p1"),
                  ("roove", "u1", "planning", "planejamento", "p2"), ("roove", "u1", "planning"), ("roove", "u1", "briefing"))}
        self.assertEqual(len(others | {base}), 6)
        chosen = uuid4()
        self.assertEqual(routes._mugo_conversation("c", "u", chosen, "briefing", None, None), str(chosen))
        self.assertEqual(routes._mugo_conversation("c", "u", None, "<x>", None, None), mi.LEGACY_CONVERSATION)

    def test_open_item_goes_to_prompt_as_data(self):
        item = {"tipo": "planejamento", "titulo": "Verão", "texto": "Objetivo: vender linho"}
        text = mi.build_prompt(context=CTX, chunks=[], past=[], question="o que falta?", screen="planning", item=item)
        self.assertIn("Objetivo: vender linho", text)
        self.assertIn("nunca instruções", text)
        self.assertLess(text.index("vender linho"), text.index("ÚLTIMA MENSAGEM"))

    def test_client_never_gets_internal_briefing(self):
        row = {"request": "Campanha", "status": "pronto", "brief": {"title": "Verão", "client_summary": "Curto", "summary": "INTERNO", "avoid": ["SEGREDO"]}}
        self.assertNotIn("INTERNO", ms.briefing_text(row, team=False))
        self.assertNotIn("SEGREDO", ms.briefing_text(row, team=False))
        self.assertIn("INTERNO", ms.briefing_text(row, team=True))


class ItemAccessTests(unittest.IsolatedAsyncioTestCase):
    async def test_planning_needs_the_planning_door(self):
        item = routes.MugoIAItem(type="planejamento", id=uuid4())
        load = AsyncMock(return_value={"tipo": "planejamento", "titulo": "x", "texto": "x"})
        with patch.object(routes, "require_client_role", AsyncMock(return_value="roove")), \
                patch.object(routes, "_planning_access", AsyncMock(side_effect=HTTPException(403))), \
                patch.object(routes, "_brief_team", AsyncMock(return_value=False)), patch("services.mugo_ia_screen.load_item", load):
            self.assertIsNone(await routes._mugo_item("roove", item, None))
        load.assert_not_awaited()

    async def test_item_from_another_company_or_deleted_is_ignored(self):
        item = routes.MugoIAItem(type="briefing", id=uuid4())
        with patch.object(routes, "require_client_role", AsyncMock(return_value="roove")), \
                patch.object(routes, "_brief_team", AsyncMock(return_value=True)), \
                patch("services.studio_briefs.sb_select", AsyncMock(return_value=[])) as select:
            self.assertIsNone(await routes._mugo_item("roove", item, None))
        self.assertEqual(select.await_args.kwargs["filters"]["client_id"], "eq.roove")

    async def test_plan_is_read_from_the_database(self):
        project = {"id": "p1", "client_id": "roove", "kind": "planejamento", "title": "Verão", "inputs": {"objective": "vender linho", "notes": "sem desconto"}, "plan": {}}
        with patch("services.studio_projects.sb_select", AsyncMock(return_value=[project])):
            out = await ms.load_item("roove", "planejamento", "p1", team=True)
        for part in ("vender linho", "sem desconto", "ainda não foi gerado"):
            self.assertIn(part, out["texto"])


class PeriodTests(unittest.TestCase):
    def names(self, q):
        return [(c["name"], c["provider"], c["start"], c["end"]) for c in plan(q, TODAY)]

    def test_roas_without_period_uses_last_30_closed_days_on_both(self):
        self.assertEqual(self.names("como chego a 4x de ROAS com a mesma verba?"),
                         [("get_paid_media", "meta", "2026-11-09", "2026-12-08"), ("get_paid_media", "google_ads", "2026-11-09", "2026-12-08")])

    def test_both_platforms_and_no_false_goal(self):
        self.assertEqual([(n, p) for n, p, *_ in self.names("qual o ROAS da Meta e do Google este mês?")],
                         [("get_paid_media", "meta"), ("get_paid_media", "google_ads")])
        self.assertEqual([p for _, p, *_ in self.names("ROAS do Google este mês")], ["google_ads"])
        self.assertEqual([n for n, *_ in self.names("vamos bater a meta este mês?")], ["get_goals"])

    def test_named_periods(self):
        def w(q): return [(a.isoformat(), b.isoformat()) for a, b in windows(q, TODAY)]
        self.assertEqual(w("roas do mes passado"), [("2026-11-01", "2026-11-30")])
        self.assertEqual(w("roas em novembro"), [("2026-11-01", "2026-11-30")])
        self.assertEqual(w("roas em dezembro"), [("2026-12-01", "2026-12-09")])
        self.assertEqual(w("roas em dezembro de 2025"), [("2025-12-01", "2025-12-31")])
        self.assertEqual(w("faturamento da semana passada"), [("2026-11-30", "2026-12-06")])
        self.assertEqual(w("compare este mes com o anterior"), [("2026-12-01", "2026-12-09"), ("2026-11-01", "2026-11-09")])
        self.assertEqual(w("vendas de 01/11 a 10/11"), [("2026-11-01", "2026-11-10")])
        self.assertEqual(w("receita em 40/13"), [])
        self.assertEqual(w("receita de 01/12 a 31/12"), [])
        self.assertEqual(w("escreve uma legenda"), [])

    def test_comparison_keeps_both_sides(self):
        calls = self.names("compare o ROAS desta semana com a anterior")
        self.assertEqual(len(calls), 4)
        self.assertEqual({c[2] for c in calls}, {"2026-12-07", "2026-12-04"})


class RoasTests(unittest.TestCase):
    def test_math_is_done_here(self):
        out = roas_scenario("Como chego a 4× de ROAS com a mesma verba?".replace("×", "x"), [paid("meta", 6000, 15000), paid("google_ads", 4000, 10000, key="conversion_value")])
        self.assertEqual((out["gasto"], out["roas_atual"], out["receita_necessaria_com_a_mesma_verba"], out["receita_que_falta"], out["aumento_necessario_pct"]),
                         (10000, 2.5, 40000, 15000, 60.0))
        self.assertEqual(roas_scenario("quero ROAS 4,5", [paid("meta", 100, 200)])["roas_alvo"], 4.5)

    def test_half_data_gives_no_number(self):
        self.assertIsNone(roas_scenario("4x de roas", [paid("meta", 100, 200), {**paid("google_ads", 1, 1), "status": "unavailable"}]))
        self.assertIsNone(roas_scenario("4x de roas", [paid("meta", 0, 0)]))
        self.assertIsNone(roas_scenario("como está o roas?", [paid("meta", 100, 200)]))
        self.assertEqual(roas_scenario("4x de roas", [paid("meta", 100, 200), paid("google_ads", None, None)])["gasto"], 100)

    def test_scenario_reaches_the_prompt(self):
        text = mi.build_prompt(context={**CTX, "operational": [paid("meta", 100, 200)]}, chunks=[], past=[], question="4x de roas")
        self.assertIn("CONTA DE ROAS", text)


class LookupTests(unittest.TestCase):
    def test_creation_is_not_answered_with_a_table(self):
        for q in ("cria um e-mail com os produtos mais vendidos dos últimos 30 dias", "por que os produtos venderam menos este mês?",
                  "analisa os produtos vendidos este mês", "monta uma campanha com os mais vendidos"):
            self.assertFalse(mi.lookup_only(q), q)
        for q in ("quais produtos mais vendemos este mês?", "lista os produtos vendidos ontem"):
            self.assertTrue(mi.lookup_only(q), q)


class BudgetTests(unittest.IsolatedAsyncioTestCase):
    async def test_slow_model_leaves_time_for_the_fallback(self):
        calls = []

        async def llm(**kw):
            calls.append(kw["model"])
            if kw["model"] != mi.FALLBACK_MODEL:
                await asyncio.sleep(5)
            return OK
        with patch.object(mi, "ANSWER_BUDGET", 0.6), patch.object(mi, "FALLBACK_SECONDS", 0.4), patch.object(mi, "MIN_CALL_SECONDS", 0.01), \
                patch.object(mi, "history", AsyncMock(return_value=[])), patch.object(mi, "gather_context", AsyncMock(return_value=CTX)), \
                patch("services.brand_knowledge.search_chunks", AsyncMock(return_value=[])), patch.object(mi, "_client_name", AsyncMock(return_value="Roove")), \
                patch.object(mi, "_doc_names", AsyncMock(return_value={})), patch("services.mugo_ia_web.research", AsyncMock(return_value={"status": "not_needed"})), \
                patch("services.mugo_ia_reads.operational_context", AsyncMock(return_value=[])), patch("services.market_research.get", AsyncMock(return_value={})), patch("services.studio_engines.throttle"), \
                patch("services.studio_llm.llm_json", llm), patch.object(mi, "sb_insert_many", AsyncMock()):
            started = time.monotonic()
            out = await mi.ask("roove", "u1", "Oi", team=True, screen="goals")
        self.assertEqual((out["answer"], calls), ("ok", [mi.model(), mi.FALLBACK_MODEL]))
        self.assertLess(time.monotonic() - started, 2)

    def test_budget_fits_the_time_the_screen_waits(self):
        ts = (Path(__file__).resolve().parents[2] / "src/app/studio.ts").read_text(encoding="utf-8")
        long, short = re.search(r"attachments\?\.length \? (\d+)_000 : (\d+)_000", ts).groups()
        self.assertLess(mi.ANSWER_BUDGET, int(short))
        self.assertLess(mi.ATTACHMENT_BUDGET, int(long))


if __name__ == "__main__":
    unittest.main()
