import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from services import intelligence as engine
from services import strategic_report as report
from services import strategic_synthesis as synthesis


CID = "tenant-a"
AID = "00000000-0000-4000-8000-000000000001"
PERIOD = {"start": "2026-11-01", "end": "2026-11-30"}
SNAPSHOT = {
    "period": PERIOD, "quality": {"status": "good", "message": "Dados disponíveis"},
    "metrics": [{"id": "orders", "source": "commerce", "label": "Pedidos", "status": "confirmed", "value": 10}],
    "sources": [{"id": "commerce", "status": "available", "data_max_available": "2026-11-30"}],
    "crossings": [], "top_campaigns": [],
    "business_context": {"updated_at": "2026-12-01", "context": {"goals": "Fidelizar clientes"}},
}
EVIDENCE = {
    "comments": {"status": "observed", "sample_count": 3, "sentiment": {"negativo": 2}, "themes": [{"theme": "entrega", "sentiment": "negativo", "count": 2}]},
    "clipping": {"status": "observed", "articles": [{"id": "public-id", "title": "Setor em transformação", "url": "https://example.org/news", "published_at": "2026-11-12"}]},
    "benchmark": {"status": "no_data"},
    "radar": {"status": "historical_not_verified"},
}
FINDING = {
    "topic": "consumer", "kind": "hypothesis", "title": "Investigar a jornada",
    "interpretation": "Os comentários sugerem uma oportunidade de investigação.",
    "recommendation": "Revisar as dúvidas sobre a entrega.",
    "metric_ids": ["orders"], "evidence_ids": ["comments", "brand_context"],
}
RECORD = {"id": AID, "client_id": CID, "period_start": PERIOD["start"], "period_end": PERIOD["end"], "status": "completed"}


class StrategicSynthesisTests(unittest.IsolatedAsyncioTestCase):
    def test_projection_has_only_observed_refs_and_no_raw_identifiers_or_urls(self):
        refs = synthesis.projection(EVIDENCE, SNAPSHOT)
        self.assertEqual(set(refs), {"comments", "clipping:a", "brand_context"})
        self.assertEqual(refs["brand_context"]["status"], "current_editorial_not_historical")
        self.assertNotIn("https://", repr(refs))
        self.assertNotIn("public-id", repr(refs))
        data = deepcopy(EVIDENCE)
        data["clipping"]["articles"][0]["title"] = "buyer@example.org"
        self.assertNotIn("clipping:a", synthesis.projection(data, SNAPSHOT))

    def test_validates_references_status_causality_and_text(self):
        refs = synthesis.projection(EVIDENCE, SNAPSHOT)
        result = synthesis.validate_findings([FINDING], SNAPSHOT, refs)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["evidence_ids"], FINDING["evidence_ids"])
        for changed in (
            {"metric_ids": ["foreign"]}, {"evidence_ids": ["radar"]},
            {"evidence_ids": ["brand_context"]}, {"evidence_ids": []},
            {"interpretation": "A entrega causou a queda."},
            {"interpretation": "O resultado caiu 99%."},
        ):
            self.assertEqual(synthesis.validate_findings([{**FINDING, **changed}], SNAPSHOT, refs), [])
        partial = deepcopy(SNAPSHOT)
        partial["metrics"][0]["status"] = "partial"
        self.assertEqual(synthesis.validate_findings([FINDING], partial, refs), [])

    def test_rejects_temporally_incompatible_sources(self):
        snapshot = deepcopy(SNAPSHOT)
        snapshot["metrics"].append({"id": "sessions", "source": "ga4", "status": "confirmed", "value": 60})
        snapshot["sources"].append({"id": "ga4", "status": "available", "data_max_available": "2026-11-15"})
        refs = synthesis.projection(EVIDENCE, snapshot)
        self.assertEqual(synthesis.validate_findings([{**FINDING, "metric_ids": ["orders", "sessions"]}], snapshot, refs), [])

    def test_schema_does_not_mutate_existing_contract_and_fingerprint_tracks_evidence(self):
        schema = synthesis.schema_for(engine.ANALYSIS_SCHEMA)
        self.assertIn("strategic_findings", schema["schema"]["required"])
        self.assertNotIn("strategic_findings", engine.ANALYSIS_SCHEMA["schema"]["required"])
        original = engine.context_fingerprint(SNAPSHOT)
        strategic = {**SNAPSHOT, "strategic_input": {"version": synthesis.VERSION, "evidence": EVIDENCE}}
        self.assertNotEqual(original, engine.context_fingerprint(strategic))
        changed = deepcopy(strategic)
        changed["strategic_input"]["evidence"]["comments"]["sample_count"] = 4
        self.assertNotEqual(engine.context_fingerprint(strategic), engine.context_fingerprint(changed))

    async def test_same_provider_call_persists_private_snapshot_and_redacts_result(self):
        refs = synthesis.projection(EVIDENCE, SNAPSHOT)
        snapshot = {**SNAPSHOT, "strategic_input": {"version": synthesis.VERSION, "evidence": EVIDENCE, "references": refs}}
        output = {"executive": {"overall": "Leitura", "main_change": "Mudança", "opportunity": "Oportunidade", "attention": "Atenção", "priority_action": "Investigar"}, "insights": [], "actions": [], "strategic_findings": [deepcopy(FINDING)]}
        async def insert(row, **kwargs):
            return {**RECORD, **row}
        with patch.object(engine, "_call_provider", AsyncMock(return_value=output)) as provider, patch.object(engine, "_insert_analysis", AsyncMock(side_effect=insert)) as write:
            result = await engine._generate_with_provider(client_id=CID, snapshot=snapshot, period=PERIOD,
                base_row={"client_id": CID, "data_quality": {}}, request_id=None)
        provider.assert_awaited_once()
        self.assertIn("strategic_evidence", provider.await_args.kwargs["payload"])
        saved = write.await_args.args[0]
        frozen = saved["data_quality"][synthesis.PRIVATE_SNAPSHOT]["evidence"]
        self.assertEqual(frozen["comments"], EVIDENCE["comments"])
        self.assertEqual(frozen["synthesis"]["findings"][0]["title"], FINDING["title"])
        self.assertNotIn("strategic_findings", saved["analysis"])
        self.assertNotIn(synthesis.PRIVATE_SNAPSHOT, result["analysis"]["data_quality"])
        self.assertNotIn("strategic_input", result["snapshot"])

    async def test_capture_reuses_exact_saved_evidence_without_live_reads(self):
        frozen = synthesis.frozen_evidence(EVIDENCE, synthesis.projection(EVIDENCE, SNAPSHOT), [])
        record = {**RECORD, "data_quality": {synthesis.PRIVATE_SNAPSHOT: {"version": synthesis.VERSION, "evidence": frozen}}}
        with patch.object(report, "_record", AsyncMock(return_value=record)), patch.object(report, "_existing", AsyncMock(return_value=None)), patch.object(report, "collect_evidence", AsyncMock()) as collect, patch.object(report, "sb_insert", AsyncMock(return_value={"evidence": frozen})) as write:
            await report.capture(CID, AID)
        collect.assert_not_awaited()
        self.assertEqual(write.await_args.args[1]["evidence"], frozen)

    async def test_latest_preserves_prepared_report_and_strips_private_data(self):
        row = {**RECORD, "data_quality": {synthesis.PRIVATE_SNAPSHOT: {"private": True}}, "strategic_report_evidence": {"analysis_id": AID}}
        with patch.object(report, "sb_select", AsyncMock(return_value=[row])) as select:
            result = await report.latest_for_period(CID, PERIOD["start"], PERIOD["end"])
        select.assert_awaited_once()
        self.assertIn("!inner", select.await_args.kwargs["select"])
        self.assertNotIn(synthesis.PRIVATE_SNAPSHOT, result["analysis"]["data_quality"])
        self.assertNotIn("strategic_report_evidence", result["analysis"])
        self.assertIn(synthesis.PRIVATE_SNAPSHOT, row["data_quality"])

    async def test_same_strategic_fingerprint_reuses_saved_analysis_without_provider(self):
        saved = {**RECORD, "data_quality": {synthesis.PRIVATE_SNAPSHOT: {"version": synthesis.VERSION, "evidence": EVIDENCE}}}
        runtime = SimpleNamespace(provider="openai", model="test-model", mode="byok")
        with patch.object(engine, "calculate_intelligence_snapshot", AsyncMock(return_value=deepcopy(SNAPSHOT))), patch.object(report, "collect_evidence", AsyncMock(return_value=EVIDENCE)), patch("services.strategic_memory.prior_context", AsyncMock(return_value={"status":"available","items":[],"truncated":False})), patch.object(engine, "_ensure_company_name", AsyncMock()), patch("services.ai_runtime.resolve", AsyncMock(return_value=runtime)), patch.object(engine, "_reusable_analysis", AsyncMock(return_value=saved)), patch.object(engine, "_generate_with_provider", AsyncMock()) as generate:
            result = await engine.generate_analysis(client_id=CID, user_id="member", start=PERIOD["start"], end=PERIOD["end"], strategic=True)
        generate.assert_not_awaited()
        self.assertTrue(result["reused"])
        self.assertNotIn(synthesis.PRIVATE_SNAPSHOT, result["analysis"]["data_quality"])
