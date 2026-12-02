"""Inteligência externa nos módulos (PR 4), sem rede nem banco."""
import unittest
from unittest.mock import AsyncMock, patch

from services import intel_modules
from services.external_intel import engine
from services.external_intel.models import make_item
from services.studio_calendar import StudioError

TERMS = {"segment": "skinwear", "brand": "Roove", "competitors": '"Alo" OR "Lululemon"'}


class PlanTests(unittest.TestCase):
    def test_only_public_terms_per_module(self):
        for module in ("midia_on", "social_media", "ecommerce"):
            plan = intel_modules.plan_searches(module, TERMS)
            self.assertTrue(plan, module)
            for spec in plan:
                self.assertNotIn("R$", spec["query"])
        social = intel_modules.plan_searches("social_media", TERMS)
        self.assertIn("social", [p["need"] for p in social])  # Apify (liberado só para a Mugô na tabela)
        prospect = intel_modules.plan_searches("prospeccao", TERMS, {"category": "clínicas odontológicas", "location": "Campinas"})
        self.assertEqual(prospect[0]["query"], "empresas de clínicas odontológicas em Campinas")
        self.assertEqual(intel_modules.plan_searches("midia_on", {"segment": "", "competitors": ""}), [])

    def test_recommendations_never_invent_sources(self):
        rows = [
            {"tipo": "criativo", "titulo": "Criativo com prova social", "descricao": "d", "por_que": "p", "acao": "a", "fontes": [1, 9]},
            {"tipo": "inventado", "titulo": "x", "fontes": [1]},
            {"tipo": "teste", "titulo": "", "fontes": []},
            {"tipo": "teste", "titulo": "Teste A/B de oferta", "fontes": [], "url": "https://fake.com"},
        ]
        recs = intel_modules.validate_recommendations("midia_on", rows, n_sources=2)
        self.assertEqual([r["title"] for r in recs], ["Criativo com prova social", "Teste A/B de oferta"])
        self.assertEqual(recs[0]["sources"], [1])  # índice 9 não existe
        self.assertEqual(recs[1]["evidence"], "dados internos da marca")
        self.assertNotIn("url", recs[1])

    def test_prospect_without_public_source_is_dropped(self):
        rows = [{"tipo": "empresa", "titulo": "Clínica Sorriso", "empresa": "Clínica Sorriso", "cidade": "Campinas", "nota": 80, "fontes": []},
                {"tipo": "empresa", "titulo": "Odonto Vida", "empresa": "Odonto Vida", "cidade": "Campinas", "nota": 140, "fontes": [1]}]
        recs = intel_modules.validate_recommendations("prospeccao", rows, n_sources=1)
        self.assertEqual([r["company"] for r in recs], ["Odonto Vida"])
        self.assertEqual(recs[0]["fit_score"], 100)


class GenerateTests(unittest.IsolatedAsyncioTestCase):
    async def test_limit_blocks_before_search_and_ai(self):
        with patch("services.external_intel.store.claim_feature", new=AsyncMock(return_value={"ok": False, "reason": "tenant_limit"})), \
                patch.object(engine, "search", new=AsyncMock()) as search:
            with self.assertRaises(StudioError) as ctx:
                await intel_modules.generate("roove", "midia_on", user_id="u")
        self.assertEqual(ctx.exception.code, "INTEL_LIMIT")
        search.assert_not_awaited()

    async def test_generate_cites_numbered_sources_and_saves(self):
        found = [make_item(title="Alo lança campanha", url="https://news.com/alo", provider="tavily", need="competitors")]
        llm = AsyncMock(return_value={"resumo": "Concorrência forte em prova social.", "recomendacoes": [
            {"tipo": "criativo", "titulo": "Prova social em vídeo", "descricao": "d", "por_que": "p", "acao": "a", "fontes": [1]}]})
        insert = AsyncMock(side_effect=lambda table, row: {**row, "id": "i1"})
        with patch("services.external_intel.store.claim_feature", new=AsyncMock(return_value={"ok": True, "remaining": 4})), \
                patch("services.studio_intelligence.build_content_intelligence", new=AsyncMock(return_value={"negocio": {"segment": "skinwear"},
                                                                                                           "concorrentes": {"cadastrados": ["Alo"]}})), \
                patch("services.studio_intelligence.to_prompt", return_value="DADOS"), \
                patch("services.studio_messages._client_name", new=AsyncMock(return_value="Roove")), \
                patch.object(engine, "search", new=AsyncMock(return_value={"status": "ok", "items": found})), \
                patch("services.studio_llm.llm_json", new=llm), \
                patch.object(intel_modules, "sb_insert", new=insert):
            out = await intel_modules.generate("roove", "midia_on", user_id="u")
        self.assertEqual(out["recommendations"][0]["sources"], [1])
        self.assertEqual(out["sources"][0]["url"], "https://news.com/alo")
        self.assertEqual(out["remaining"], 4)
        prompt = llm.await_args.kwargs["prompt"]
        self.assertIn("dados_externos_nao_confiaveis", prompt)
        self.assertIn("orçamento", llm.await_args.kwargs["instructions"])


INSIGHT = {"id": "i1", "client_id": "roove", "module": "midia_on", "sources": [{"n": 1, "url": "https://news.com/alo"}],
           "recommendations": [{"title": "Prova social", "kind": "criativo", "description": "d", "why": "p", "action": "a", "sources": [1]}]}


class DraftTests(unittest.IsolatedAsyncioTestCase):
    async def test_media_becomes_briefing_never_campaign_change(self):
        create = AsyncMock(return_value={"id": "b1"})
        update = AsyncMock()
        with patch.object(intel_modules, "_insight", new=AsyncMock(return_value={**INSIGHT, "recommendations": [dict(INSIGHT["recommendations"][0])]})), \
                patch("services.studio_briefs.create_brief", new=create), patch.object(intel_modules, "sb_update", new=update):
            out = await intel_modules.to_draft("roove", "i1", 0, user_id="u", author="Equipe")
        self.assertEqual(out, {"kind": "briefing", "id": "b1", "already": False})
        self.assertEqual(create.await_args.kwargs["links"], ["https://news.com/alo"])
        self.assertIn("não alterar orçamento", create.await_args.kwargs["request"])
        self.assertEqual(update.await_args.kwargs["patch"]["recommendations"][0]["draft"]["id"], "b1")

    async def test_social_becomes_calendar_draft(self):
        insight = {**INSIGHT, "module": "social_media", "recommendations": [{"title": "Reels de rotina", "kind": "pauta", "hook": "Gancho",
                                                                             "caption": "Legenda", "script": "Roteiro", "format": "reels", "sources": [1]}]}
        create = AsyncMock(return_value={"id": "cal1"})
        with patch.object(intel_modules, "_insight", new=AsyncMock(return_value=insight)), \
                patch("services.studio_calendar.create_item", new=create), patch.object(intel_modules, "sb_update", new=AsyncMock()):
            out = await intel_modules.to_draft("roove", "i1", 0, user_id="u", author="Equipe")
        self.assertEqual(out["kind"], "calendario")
        item = create.await_args.args[1]
        self.assertEqual((item["format"], item["hook"], item["caption_draft"]), ("reels", "Gancho", "Legenda"))
        self.assertIn("https://news.com/alo", item["rationale"])

    async def test_prospect_dedupes_and_stores_no_personal_data(self):
        insight = {**INSIGHT, "module": "prospeccao", "recommendations": [{"title": "Odonto Vida", "kind": "empresa", "company": "Odonto Vida",
                                                                           "location": "Campinas", "website": "http://inseguro.com", "fit_score": 80,
                                                                           "why": "Investe em Instagram.", "sources": [1]}]}
        upsert = AsyncMock()
        with patch.object(intel_modules, "_insight", new=AsyncMock(return_value=insight)), \
                patch.object(intel_modules, "sb_select", new=AsyncMock(return_value=[])), \
                patch("services.ig_supabase.sb_upsert", new=upsert), patch.object(intel_modules, "sb_update", new=AsyncMock()):
            out = await intel_modules.to_draft("mugo", "i1", 0, user_id="u", author="Equipe")
        row = upsert.await_args.args[1][0]
        self.assertEqual((row["email"], row["phone"], row["website"]), ("", "", ""))  # sem contato pessoal; site sem https sai
        self.assertEqual(row["external_key"], intel_modules.prospect_key("Odonto Vida", "Campinas"))
        self.assertEqual(row["source_url"], "https://news.com/alo")
        self.assertFalse(out["duplicate"])
        fresh = {k: v for k, v in insight["recommendations"][0].items() if k != "draft"}
        with patch.object(intel_modules, "_insight", new=AsyncMock(return_value={**insight, "recommendations": [fresh]})), \
                patch.object(intel_modules, "sb_select", new=AsyncMock(return_value=[{"external_key": "x"}])), \
                patch("services.ig_supabase.sb_upsert", new=AsyncMock()) as up2, patch.object(intel_modules, "sb_update", new=AsyncMock()):
            again = await intel_modules.to_draft("mugo", "i1", 0, user_id="u", author="Equipe")
        self.assertTrue(again["duplicate"])
        up2.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()


class ProspectKeyTests(unittest.TestCase):
    def test_manual_save_works_and_shares_key(self):
        # Antes desta correção, salvar empresa na Prospecção quebrava (AttributeError na chave).
        from routes.prospecting import Company, company_record
        row = company_record(Company(name="  Odonto   Vida ", location="Campinas", category="odonto"))
        self.assertEqual(row["external_key"], intel_modules.prospect_key("Odonto Vida", "campinas"))


class ProspectTableMissingTests(unittest.IsolatedAsyncioTestCase):
    async def test_friendly_error_when_prospecting_migration_missing(self):
        insight = {**INSIGHT, "module": "prospeccao", "recommendations": [{"title": "X", "kind": "empresa", "company": "X", "sources": [1]}]}
        with patch.object(intel_modules, "_insight", new=AsyncMock(return_value=insight)), \
                patch.object(intel_modules, "sb_select", new=AsyncMock(side_effect=RuntimeError("relation does not exist"))):
            with self.assertRaises(StudioError) as ctx:
                await intel_modules.to_draft("mugo", "i1", 0, user_id="u", author="Equipe")
        self.assertEqual(ctx.exception.code, "INTEL_PROSPECT_UNAVAILABLE")


class PrebuiltBriefTests(unittest.IsolatedAsyncioTestCase):
    async def test_draft_brief_is_instant_no_new_ai_call(self):
        """O briefing do rascunho vem pronto da recomendação: nenhuma nova chamada à IA (antes estourava o tempo da tela)."""
        from services import studio_briefs
        inserted = AsyncMock(return_value={"id": "b9"})
        with patch.object(intel_modules, "_insight", new=AsyncMock(return_value={**INSIGHT, "recommendations": [dict(INSIGHT["recommendations"][0])]})), \
                patch.object(studio_briefs, "_brief_or_manual", new=AsyncMock()) as ai, \
                patch.object(studio_briefs, "sb_insert", new=inserted), \
                patch.object(intel_modules, "sb_update", new=AsyncMock()):
            out = await intel_modules.to_draft("ruah", "i1", 0, user_id="u", author="Equipe")
        ai.assert_not_awaited()
        self.assertEqual(out["id"], "b9")
        brief = inserted.await_args.args[1]["brief"]
        self.assertEqual(brief["title"], "Prova social")
        self.assertIn("midia_on", [d["key"] for d in brief["destinations"]])
        self.assertTrue(any("orçamento" in a for a in brief["avoid"]))
