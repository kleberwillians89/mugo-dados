from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import studio_calendar as sc
from services.studio_dates import black_friday, custom_dates, dates_for_month, easter, national_dates
from services.studio_trends import parse_trends_rss

BEST = {
    "posts_analyzed": 40,
    "by_weekday": [
        {"weekday": "terça", "posts": 6, "reach_index": 1.4},
        {"weekday": "quinta", "posts": 5, "reach_index": 1.2},
        {"weekday": "domingo", "posts": 1, "reach_index": 3.0},  # amostra pequena: ignorado
        {"weekday": "segunda", "posts": 4, "reach_index": 0.8},
    ],
    "best_slots": [{"weekday": "terça", "hours": "18h-21h", "reach_index": 1.5, "confidence": "boa"}],
    "by_hours": [{"hours": "12h-15h", "posts": 5, "reach_index": 1.3}],
    "format_median_reach": {"reels": 3000, "carrossel": 1200, "imagem": 800},
    "online_followers": {"by_hour": [{"hour": "18h", "followers_online": 50}, {"hour": "20h", "followers_online": 90}]},
}
PROFILE = sc.normalize_profile({"pillars": [{"name": "Ciência", "weight": 40}, {"name": "Estilo de vida", "weight": 60}],
                                "keywords_avoid": ["milagre"], "posts_per_week": 2})


class DatesTests(unittest.TestCase):
    def test_movable_dates_2026(self):
        self.assertEqual(easter(2026), date(2026, 4, 5))
        self.assertEqual(black_friday(2026), date(2026, 11, 27))
        labels = {d["label"]: d["date"] for d in national_dates(2026)}
        self.assertEqual(labels["Carnaval"], "2026-02-17")
        self.assertEqual(labels["Dia das Mães"], "2026-05-10")
        self.assertEqual(labels["Dia dos Pais"], "2026-08-09")
        self.assertEqual(labels["Cyber Monday"], "2026-11-30")

    def test_month_filter_and_custom_dates(self):
        nov = dates_for_month(date(2026, 11, 1), [{"date": "11-03", "label": "Aniversário da marca"},
                                                 {"date": "2027-11-05", "label": "Outro ano"}, {"date": "xx", "label": "ruim"}])
        self.assertEqual([d["label"] for d in nov][:2], ["Aniversário da marca", "Dia da Consciência Negra"])
        self.assertNotIn("Outro ano", [d["label"] for d in nov])
        self.assertEqual(custom_dates([{"date": "02-30", "label": "inválida"}], 2026), [])


class TrendsTests(unittest.TestCase):
    XML = """<?xml version="1.0"?><rss xmlns:ht="https://trends.google.com/trending/rss" version="2.0"><channel>
      <item><title>Show de Verão</title><ht:approx_traffic>50000+</ht:approx_traffic>
        <ht:news_item><ht:news_item_title>Ingressos esgotam</ht:news_item_title>
        <ht:news_item_url>https://news.example/show</ht:news_item_url><ht:news_item_source>G</ht:news_item_source></ht:news_item></item>
      <item><title>Sem notícia</title></item>
      <item><title>show de verão</title></item>
    </channel></rss>"""

    def test_every_trend_has_verifiable_source_and_no_duplicates(self):
        items = parse_trends_rss(self.XML, researched_at="2026-10-29T00:00:00Z")
        self.assertEqual([i["topic"] for i in items], ["Show de Verão", "Sem notícia"])
        self.assertEqual(items[0]["source_url"], "https://news.example/show")
        self.assertTrue(items[1]["source_url"].startswith("https://trends.google.com/trends/explore?geo=BR&q="))
        self.assertTrue(all(i["researched_at"] for i in items))

    def test_broken_xml_returns_nothing(self):
        self.assertEqual(parse_trends_rss("<rss><item>"), [])


class PlanSlotsTests(unittest.TestCase):
    def test_uses_best_weekdays_hour_with_online_peak_and_seasonal(self):
        seasonal = dates_for_month(date(2026, 11, 1))
        slots = sc.plan_slots(date(2026, 11, 1), BEST, PROFILE, today=date(2026, 10, 29), seasonal=seasonal)
        weekdays = {s["weekday"] for s in slots if s["basis"]["reason"] == "melhor_dia"}
        self.assertEqual(weekdays, {"terça", "quinta"})  # 2 por semana, domingo ignorado por amostra
        tuesday = next(s for s in slots if s["weekday"] == "terça")
        self.assertEqual((tuesday["time"], tuesday["basis"]["hours"]), ("20:00", "18h-21h"))  # pico online
        self.assertTrue(tuesday["scheduled_at"].endswith("-03:00"))
        bf = next(s for s in slots if s["date"] == "2026-11-27")
        self.assertEqual(bf["seasonal"], "Black Friday")
        self.assertNotIn("2026-11-20", [s["date"] for s in slots if s["seasonal"] == "Dia da Consciência Negra"])

    def test_skips_past_days_and_busy_days(self):
        slots = sc.plan_slots(date(2026, 11, 1), BEST, PROFILE, today=date(2026, 11, 10), seasonal=[],
                              busy_days={"2026-11-12"})
        self.assertTrue(all(s["date"] > "2026-11-10" for s in slots))
        self.assertNotIn("2026-11-12", [s["date"] for s in slots])

    def test_no_history_falls_back_to_default_order(self):
        slots = sc.plan_slots(date(2026, 11, 1), {}, PROFILE, today=date(2026, 10, 1), seasonal=[])
        self.assertEqual({s["weekday"] for s in slots}, {"terça", "quinta"})
        self.assertEqual(slots[0]["time"], "19:00")

    def test_past_month_rejected(self):
        with self.assertRaises(sc.StudioError):
            sc.plan_slots(date(2026, 9, 1), BEST, PROFILE, today=date(2026, 10, 1), seasonal=[])

    def test_format_rotation_follows_real_reach(self):
        seq = sc.format_rotation(BEST, ["imagem", "carrossel", "reels"])
        self.assertEqual(seq[:3], ["reels", "carrossel", "imagem"])
        self.assertEqual((seq.count("reels"), seq.count("carrossel"), seq.count("imagem")), (5, 3, 2))


class ValidateItemsTests(unittest.TestCase):
    def setUp(self):
        self.slots = sc.plan_slots(date(2026, 11, 1), BEST, PROFILE, today=date(2026, 10, 29), seasonal=[])[:3]
        self.trends = [{"id": "t1", "topic": "X", "source_url": "https://n/x", "researched_at": "r"}]

    def item(self, slot_id, **kw):
        return {"slot_id": slot_id, "pillar": "Ciência", "title": "Pauta", "hook": "h", "caption_draft": "c",
                "rationale": "r", "trend_id": None, **kw}

    def test_drops_unknown_duplicate_and_off_profile_values(self):
        raw = {"items": [self.item("s1", trend_id="t1"), self.item("s1"), self.item("zz"),
                         self.item("s2", pillar="Inventado", trend_id="t9"),
                         self.item("s3", caption_draft="Resultado milagre garantido")]}
        items, warnings = sc.validate_items(raw, slots=self.slots, profile=PROFILE, trends=self.trends)
        self.assertEqual([i["slot"]["slot_id"] for i in items], ["s1", "s2", "s3"])
        self.assertEqual(items[0]["signals"]["trend"]["source_url"], "https://n/x")
        self.assertIsNone(items[1]["pillar"])
        self.assertNotIn("trend", items[1]["signals"])
        self.assertEqual(items[2]["signals"]["palavras_evitar_encontradas"], ["milagre"])
        self.assertTrue(any("pilar fora do perfil" in w for w in warnings))

    def test_missing_slots_are_reported(self):
        items, warnings = sc.validate_items({"items": [self.item("s1")]}, slots=self.slots, profile=PROFILE, trends=[])
        self.assertEqual(len(items), 1)
        self.assertTrue(any("sem pauta válida" in w for w in warnings))


class GenerateMonthTests(unittest.IsolatedAsyncioTestCase):
    def patches(self, *, llm, existing=None, recent=False):  # noqa: C901
        return [
            patch.object(sc, "_recent_generation", AsyncMock(return_value=recent)),
            patch.object(sc, "load_profile", AsyncMock(return_value={"profile": PROFILE})),
            patch.object(sc, "build_posting_times", AsyncMock(return_value=BEST)),
            patch.object(sc, "list_items", AsyncMock(return_value=existing or [])),
            patch.object(sc, "load_business_context", AsyncMock(return_value={"context": {"segment": "moda"}})),
            patch.object(sc, "top_posts", AsyncMock(return_value=[])),
            patch.object(sc, "fetch_trends_br", AsyncMock(return_value={"items": []})),
            patch.object(sc, "call_llm", llm),
            patch.object(sc, "sb_delete", AsyncMock()),
            patch.object(sc, "sb_insert_many", AsyncMock()),
            patch.object(sc, "content_signals", AsyncMock(return_value={"aprendizados": {"aprovados": [{"pauta": "Pauta aprovada X"}]}})),
            patch.object(sc, "recent_content", AsyncMock(return_value=self.recent_rows)),
        ]

    recent_rows: list = []

    async def run_with(self, patches, month="2026-11"):
        started = [p.start() for p in patches]
        try:
            return await sc.generate_month("roove", month, user_id="u1", today=date(2026, 10, 29)), started
        finally:
            for p in patches:
                p.stop()

    async def test_ai_failure_keeps_previous_drafts(self):
        ps = self.patches(llm=AsyncMock(side_effect=sc.StudioError("AI_PROVIDER_TIMEOUT")))
        mocks = [p.start() for p in ps]
        try:
            with self.assertRaises(sc.StudioError):
                await sc.generate_month("roove", "2026-11", user_id="u1", today=date(2026, 10, 29))
        finally:
            for p in ps:
                p.stop()
        mocks[8].assert_not_awaited()  # nada apagado
        mocks[9].assert_not_awaited()  # nada gravado

    async def test_success_replaces_only_ai_drafts_and_respects_team_items(self):
        existing = [{"origin": "manual", "status": "rascunho", "scheduled_at": "2026-11-03T22:00:00+00:00"},
                    {"origin": "ia", "status": "aprovado", "scheduled_at": "2026-11-05T22:00:00+00:00"},
                    {"origin": "ia", "status": "rascunho", "scheduled_at": "2026-11-10T22:00:00+00:00"}]
        llm = AsyncMock(side_effect=lambda prompt: {"items": [
            {"slot_id": f"s{i}", "pillar": "Ciência", "title": f"P{i}", "hook": "", "caption_draft": "", "rationale": "", "trend_id": None}
            for i in range(1, 40)]})
        ps = self.patches(llm=llm, existing=existing)
        result, mocks = await self.run_with(ps)
        delete, insert = mocks[8], mocks[9]
        self.assertEqual(delete.await_args.kwargs["filters"]["origin"], "eq.ia")
        self.assertEqual(delete.await_args.kwargs["filters"]["status"], "eq.rascunho")
        rows = insert.await_args.args[1]
        days = {r["scheduled_at"][:10] for r in rows}
        self.assertNotIn("2026-11-03", days)  # dia de item manual
        self.assertNotIn("2026-11-05", days)  # dia de item aprovado
        self.assertTrue(all(r["status"] == "rascunho" and r["origin"] == "ia" and r["client_id"] == "roove" for r in rows))
        self.assertEqual(result["kept"], 2)
        self.assertIn("Pauta aprovada X", llm.await_args.args[0])  # aprendizado do cliente vai para o prompt

    async def test_cooldown_and_range(self):
        with self.assertRaises(sc.StudioError) as err:
            await self.run_with(self.patches(llm=AsyncMock(), recent=True))
        self.assertEqual(err.exception.code, "AI_GENERATION_COOLDOWN")
        with self.assertRaises(sc.StudioError) as err:
            await self.run_with(self.patches(llm=AsyncMock()), month="2027-06")
        self.assertEqual(err.exception.code, "MONTH_OUT_OF_RANGE")


class UpdateItemTests(unittest.IsolatedAsyncioTestCase):
    async def test_approval_records_reviewer_and_scopes_by_client(self):
        with patch.object(sc, "sb_update", AsyncMock(return_value=[{"id": "i"}])) as update:
            await sc.update_item("roove", "i", {"status": "aprovado", "client_id": "outra"}, user_id="julia")
        patch_body = update.await_args.kwargs["patch"]
        self.assertEqual(update.await_args.kwargs["filters"], {"client_id": "eq.roove", "id": "eq.i", "deleted_at": "is.null"})
        self.assertEqual(patch_body["reviewed_by"], "julia")
        self.assertNotIn("client_id", patch_body)

    async def test_batch_review_guards_revision_and_readiness(self):
        stamp = "2026-12-05T12:00:00+00:00"
        ready = {"id":"i","client_id":"roove","status":"rascunho","title":"Pauta","format":"imagem",
                 "art_url":"https://example.test/art.jpg","caption_draft":"Legenda","updated_at":stamp}
        update=AsyncMock(return_value=[{**ready,"status":"em_revisao"}])
        with patch.object(sc,"sb_select",AsyncMock(side_effect=[[ready],[]])), patch.object(sc,"sb_update",update), \
             patch("services.automation_triggers.on_item_status_change",AsyncMock()) as notify, patch("services.studio_tasks.sync_calendar_item",AsyncMock()) as sync:
            await sc.update_item("roove","i",{"status":"em_revisao"},user_id="u",expected_review_revision=stamp)
        notify.assert_not_awaited()
        sync.assert_awaited_once()
        self.assertEqual(update.await_args.kwargs["filters"]["status"],"eq.rascunho")
        self.assertEqual(update.await_args.kwargs["filters"]["updated_at"],"eq."+stamp)
        self.assertEqual(update.await_args.kwargs["filters"]["client_id"],"eq.roove")
        for row, revision, error in ((ready,"2026-12-04T12:00:00Z","ITEM_REVIEW_CHANGED"),
            ({**ready,"title":""},stamp,"ITEM_REVIEW_NOT_READY"),
            ({**ready,"status":"aprovado"},stamp,"ITEM_REVIEW_NOT_READY")):
            with patch.object(sc,"sb_select",AsyncMock(return_value=[row])), patch.object(sc,"sb_update",AsyncMock()) as write:
                with self.assertRaises(sc.StudioError) as exc:
                    await sc.update_item("roove","i",{"status":"em_revisao"},user_id="u",expected_review_revision=revision)
                self.assertEqual(exc.exception.code,error)
                write.assert_not_awaited()

        with patch.object(sc,"sb_select",AsyncMock(side_effect=[[ready],[{"id":"open"}]])) as read, patch.object(sc,"sb_update",AsyncMock()) as write:
            with self.assertRaises(sc.StudioError) as exc:
                await sc.update_item("roove","i",{"status":"em_revisao"},user_id="u",expected_review_revision=stamp)
            self.assertEqual(exc.exception.code,"ITEM_REVIEW_NOT_READY")
            self.assertEqual(read.await_args.kwargs["filters"]["item_ids"],"cs.{i}")
            write.assert_not_awaited()

    async def test_internal_review_accepts_saved_draft_without_art_or_caption(self):
        stamp="2026-12-05T12:00:00+00:00"
        draft={"id":"i","status":"rascunho","title":"Tema","updated_at":stamp,"format":"imagem","art_url":None,"caption_draft":None}
        with patch.object(sc,"sb_select",AsyncMock(side_effect=[[draft],[]])),patch.object(sc,"sb_update",AsyncMock(return_value=[{**draft,"status":"em_revisao"}])),patch("services.studio_tasks.sync_calendar_item",AsyncMock()),patch("services.automation_triggers.on_item_status_change",AsyncMock()) as notify:
            item=await sc.update_item("a","i",{"status":"em_revisao"},user_id="u",expected_review_revision=stamp)
        self.assertEqual(item["status"],"em_revisao")
        notify.assert_not_awaited()

    def test_matrix_export_uses_existing_editorial_warning_signal(self):
        data={"title":"Tema","format":"imagem","scheduled_at":"2026-12-05T12:00:00Z",
              "caption_draft":"Legenda anterior","script":"Roteiro anterior",
              "matrix_guard":[{"type":"oferta","text":"brinde","fix":"Confirme a oferta."}]}
        row=sc._item_row("roove",data,user_id="u",origin="matriz",matrix_opportunity_id="o")
        self.assertEqual(row["signals"]["fora_da_marca"][0]["fix"],"Confirme a oferta.")
        self.assertEqual(row["caption_draft"],"Legenda anterior")
        self.assertEqual(row["script"],"Roteiro anterior")
        self.assertNotIn("signals",sc._item_row("roove",data,user_id="u"))

    async def test_reschedule_moves_month(self):
        with patch.object(sc, "sb_update", AsyncMock(return_value=[{"id": "i"}])) as update:
            await sc.update_item("roove", "i", {"scheduled_at": "2026-12-01T01:00:00+00:00"}, user_id="u")
        self.assertEqual(update.await_args.kwargs["patch"]["month"], "2026-11-01")  # 22h do dia 30/11 em SP


class ApprovalDeleteTests(unittest.IsolatedAsyncioTestCase):
    async def test_soft_delete_is_tenant_scoped_and_preserves_the_item(self):
        selected = AsyncMock(return_value=[{"id": "i1", "status": "em_revisao", "deleted_at": None}])
        updated = AsyncMock(return_value=[{"id": "i1", "status": "em_revisao"}])
        with patch.object(sc, "sb_select", selected), patch.object(sc, "sb_update", updated), \
             patch("services.studio_history.record", AsyncMock()) as record:
            await sc.delete_approval_item("tenant-a", "i1", user_id="u1", actor_name="Ana")
        self.assertEqual(selected.await_args.kwargs["filters"],
                         {"client_id": "eq.tenant-a", "id": "eq.i1", "deleted_at": "is.null"})
        self.assertEqual(updated.await_args.kwargs["filters"],
                         {"client_id": "eq.tenant-a", "id": "eq.i1", "status": "eq.em_revisao", "deleted_at": "is.null"})
        self.assertIn("deleted_at", updated.await_args.kwargs["patch"])
        self.assertEqual(updated.await_args.kwargs["patch"]["deleted_by"], "u1")
        record.assert_awaited_once_with("tenant-a", "i1", "excluiu o conteúdo da fila de aprovação",
                                        actor_name="Ana", actor_id="u1", side="mugo")

    async def test_approved_or_published_content_is_never_deleted_from_approval(self):
        for status in ("aprovado", "publicado"):
            update = AsyncMock()
            with self.subTest(status=status), patch.object(sc, "sb_select", AsyncMock(return_value=[{"id": "i1", "status": status}])), \
                 patch.object(sc, "sb_update", update):
                with self.assertRaises(sc.StudioError) as raised:
                    await sc.delete_approval_item("tenant-a", "i1", user_id="u1", actor_name="Ana")
            self.assertEqual(raised.exception.code, "ITEM_NOT_PENDING")
            update.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()


WORDS = ["alfa", "bravo", "cedro", "delta", "eco", "faro", "gelo", "horta", "ilha", "jade", "kiwi", "lima", "mango", "neve", "ostra",
         "praia", "quartzo", "rosa", "sol", "trigo", "uva", "vela", "xale", "zinco", "ambar", "brisa", "canela", "duna", "erva", "figo",
         "grao", "hortela", "iris", "jasmim", "lavanda", "mirra", "nozes", "oliva", "pimenta", "quina"]


class VarietyAndBriefingTests(GenerateMonthTests):
    """Pautas repetidas são refeitas uma vez; o briefing vai para roteiro, arte e signals."""

    def full(self, i, **kw):
        word = WORDS[i % len(WORDS)]
        base = {"slot_id": f"s{i}", "pillar": "Ciência", "title": f"Pauta {word} especial", "hook": f"{word.capitalize()} abre esta peça",
                "caption_draft": f"Legenda {i}. Fala com a gente {i}!", "rationale": "r", "trend_id": None, "angle": "educativo",
                "objective": f"Objetivo {i}", "key_message": f"Mensagem {i}", "script": f"Cena 1 da pauta {i}", "visual_idea": f"Arte {i}"}
        return {**base, **kw}

    async def test_repeated_items_are_redone_and_briefing_is_saved(self):
        calls = []

        def llm(prompt):
            calls.append(prompt)
            if len(calls) == 1:
                items = [self.full(i) for i in range(1, 40)]
                # s2 e s3 repetem a pauta e a abertura do s1
                items[1] = self.full(2, title="Pauta bravo especial", hook="Bravo abre esta peça")
                items[2] = self.full(3, title="Pauta bravo especial", hook="Bravo abre esta peça")
                return {"items": items}
            return {"items": [self.full(2, title="Bastidor do laboratório", hook="Você já viu como nasce"),
                              self.full(3, title="Pergunta sobre rotina de cuidados", hook="Qual é o seu passo")]}

        result, mocks = await self.run_with(self.patches(llm=AsyncMock(side_effect=llm)))
        self.assertEqual(len(calls), 2)
        self.assertIn("outras_pautas_do_mes", calls[1])
        self.assertIn("ja_planejado_recente", calls[0]) if self.recent_rows else None
        rows = mocks[9].await_args.args[1]
        titles = [r["title"] for r in rows]
        self.assertIn("Bastidor do laboratório", titles)
        self.assertEqual(titles.count("Pauta bravo especial"), 1)
        first = next(r for r in rows if r["title"] == "Pauta bravo especial")
        self.assertTrue(first["script"].startswith("Cena 1 da pauta"))
        self.assertTrue(first["visual_idea"].startswith("Arte"))
        self.assertEqual(set(first["signals"]["briefing"]), {"objective", "key_message", "angle"})
        self.assertTrue(any("refeitas" in n for n in result["observacoes"]))

    async def test_still_repeated_after_redo_is_flagged(self):
        def llm(prompt):
            items = [self.full(i) for i in range(1, 40)]
            items[2] = self.full(3, title="Pauta bravo especial")
            if "outras_pautas_do_mes" in prompt:
                return {"items": [self.full(3, title="Pauta bravo especial")]}
            return {"items": items}

        result, mocks = await self.run_with(self.patches(llm=AsyncMock(side_effect=llm)))
        rows = mocks[9].await_args.args[1]
        flagged = [r for r in rows if r["signals"].get("repetido")]
        self.assertEqual(len(flagged), 1)
        self.assertTrue(any("revisar" in n for n in result["observacoes"]))
