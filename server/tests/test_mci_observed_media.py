import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
from services import mci_observed_media as media, brand_knowledge as bk

NOW=datetime(2026,12,4,23,tzinfo=timezone.utc)
ROW={"client_id":"a","stat_date":"2026-12-03","campaign_id":"x","ad_account_id":"y",
     "objective":"OUTCOME_SALES","spend":10,"clicks":15}


class EvidenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_positive_evidence_not_diagnosis(self):
        with patch.object(media,"sb_select",AsyncMock(return_value=[ROW])) as read:
            items=await media.media_observations("a",NOW)
        self.assertEqual(len(items),1)
        self.assertIn("15 cliques totais",items[0]["explanation"])
        self.assertIn("03/12/2026",items[0]["explanation"])
        self.assertIn("não diagnóstico",items[0]["explanation"])
        self.assertEqual(read.await_args.kwargs["filters"]["client_id"],"eq.a")
        self.assertNotIn("conversions",read.await_args.kwargs["select"])

    async def test_objective_specific_and_no_cross_channel_claim(self):
        rows=[ROW,{**ROW,"campaign_id":"b","objective":"OUTCOME_ENGAGEMENT"}]
        with patch.object(media,"sb_select",AsyncMock(return_value=rows)):
            items=await media.media_observations("a",NOW)
        self.assertEqual({i["title"] for i in items},{"Avalie a jornada de compra","Avalie o engajamento"})

    async def test_invalid_data_fails_closed(self):
        for rows in ([ROW,ROW],[{**ROW,"client_id":"b"}],[{**ROW,"clicks":0}],
                     [{**ROW,"stat_date":"2026-12-04"}],[{**ROW,"spend":"NaN"}]):
            with patch.object(media,"sb_select",AsyncMock(return_value=rows)):
                with self.assertRaises(ValueError):
                    await media.media_observations("a",NOW)

    async def test_absence_is_not_zero(self):
        with patch.object(media,"sb_select",AsyncMock(return_value=[])):
            self.assertEqual(await media.media_observations("a",NOW),[])

    async def test_validated_memory_only(self):
        row={"client_id":"a","knowledge":"context","manual_validated":True}
        for records,expected in (([row],"context"),([{**row,"manual_validated":False}],""),
                                  ([{**row,"client_id":"b"}],""),([row,row],"")):
            with patch.object(bk,"sb_select",AsyncMock(return_value=records)):
                self.assertEqual(await bk.validated_memory_for_analysis("a"),expected)
        with patch.object(bk,"sb_select",AsyncMock(side_effect=RuntimeError())) as read:
            self.assertEqual(await bk.validated_memory_for_analysis("a"),"")
            self.assertEqual(read.await_count,1)


    async def test_ai_ranks_only_preexisting_suggestions(self):
        from services import mci_pilot
        rows=[ROW,{**ROW,"campaign_id":"b","objective":"OUTCOME_ENGAGEMENT"}]
        with patch.object(media,"sb_select",AsyncMock(return_value=rows)):
            items=await media.media_observations("a",NOW)
        with patch("services.intelligence._call_provider",AsyncMock(return_value={"order":["B","A"]})), patch.dict(mci_pilot._prioritize_at,{},clear=True):
            ranked,status=await mci_pilot.prioritize_observations("a",items,{"goals":"Vendas"})
            self.assertEqual(status,"prioritized")
            self.assertEqual(ranked,items[::-1])
            self.assertEqual((await mci_pilot.prioritize_observations("a",items,{"goals":"Vendas"}))[1],"cooldown")
        with patch("services.intelligence._call_provider",AsyncMock(return_value={"order":["A","Z"]})), patch.dict(mci_pilot._prioritize_at,{},clear=True):
            self.assertEqual(await mci_pilot.prioritize_observations("a",items,{"goals":"Vendas"}),(items,"unavailable"))
