import unittest
from unittest.mock import AsyncMock, patch

from services import monthly_report


class MarketReportTests(unittest.IsolatedAsyncioTestCase):
    async def test_month_reads_only_saved_sources(self):
        def source(title, url, published="2026-11-15T12:00:00Z", **fields):
            return {"title": title, "url": url, "published_at": published, **fields}

        clipping = [
            source("Notícia relevante", "https://news.example.org/mercado", source="Jornal", justification="Interno"),
            source("Mês anterior em São Paulo", "https://news.example.org/outubro", published="2026-11-01T01:00:00Z"),
            source("Inseguro", "https://127.0.0.1/privado"),
        ]
        insights = [{"sources": [
            source("Cópia", "https://www.news.example.org/mercado?utm_source=foo"),
            source("Oferta documentada", "https://shop.example.org/oferta", published=None, collected_at="2026-11-20T13:00:00Z",
                   facts=[{"kind": "preco", "text": "Dado interno de teste"}]),
            source("Sem data absoluta", "https://news.example.org/sem-data", published="há 2 dias"),
        ], "recommendations": [{"justification": "Interno"}]}]
        saved = [source("Referência pública", "https://data.example.org/setor", source_name="Instituto")]
        data_by_table = {"studio_clippings": clipping, "intel_insights": insights, "intel_results": saved}

        async def select(table, **kwargs):
            self.assertEqual(kwargs["filters"]["client_id"], "eq.ruah")
            self.assertNotIn("justification", kwargs["select"])
            return data_by_table[table]

        with (patch.object(monthly_report, "sb_select", new_callable=AsyncMock, side_effect=select) as db,
              patch.object(monthly_report, "_paid", new_callable=AsyncMock, return_value={}),
              patch.object(monthly_report, "_whatsapp", new_callable=AsyncMock, return_value={}),
              patch.object(monthly_report, "_sales", new_callable=AsyncMock, return_value={}),
              patch("services.external_intel.engine.search", new_callable=AsyncMock) as search,
              patch("services.external_intel.engine.read_page", new_callable=AsyncMock) as read,
              patch("services.studio_llm.llm_json", new_callable=AsyncMock) as ai):
            report = await monthly_report.build_business("ruah", "2026-11")
            self.assertEqual(db.await_count, 3)
            search.assert_not_awaited()
            read.assert_not_awaited()
            ai.assert_not_awaited()
        items = report["mercado"]
        self.assertEqual([item["title"] for item in items], ["Notícia relevante", "Oferta documentada", "Referência pública"])
        self.assertTrue(all(set(item) == {"title", "url", "source_name", "published_at", "collected_at"} for item in items))

    async def test_client_and_public_snapshot_whitelist_fields(self):
        market = [{"title": "Evento público", "url": "https://news.example.org/evento", "source_name": "Jornal",
                   "justification": "Equipe", "action": "Conteúdo interno"}]
        row = {"client_id": "ruah", "month": "2026-11", "status": "liberado", "data": {"mercado": market}}
        view = monthly_report.view(row, agency=False)
        with (patch.object(monthly_report, "sb_select", new_callable=AsyncMock,
                          side_effect=[[row], [{"name": "Ruah"}]]),
              patch("services.social_report.load", new_callable=AsyncMock, return_value={"built": False})):
            public = await monthly_report.public("x" * 32)
        self.assertEqual(view["data"]["mercado"], public["business"]["mercado"])
        self.assertNotIn("justification", public["business"]["mercado"][0])
        self.assertNotIn("action", public["business"]["mercado"][0])
