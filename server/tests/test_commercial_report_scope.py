"""Scoped report foundation, no real AI or provider requests."""
import unittest
from datetime import date,timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
from services import commercial_report_scope as c, intelligence as i, strategic_report as r, strategic_memory as m

START,END="2026-11-02","2026-11-08"
A="00000000-0000-4000-8000-000000000001"
BASE={"id":A,"client_id":"a","period_start":START,"period_end":END,"status":"completed","analysis":{"executive":{}}}
SCOPE=c.resolve_scope(["reports","google","clipping"],["social_report.view","google.view","clipping.view"])
def rows():
    return [{"client_id":"a","metric_date":(date(2026,10,26)+timedelta(days=n)).isoformat(),
             "ga4_sessions":100,"google_ads_spend":10,"meta_spend":999999,"shopify_net_revenue":999999} for n in range(14)]

class ScopeTests(unittest.IsolatedAsyncioTestCase):
    def test_intersection(self):
        self.assertEqual(SCOPE.sources,("clipping","ga4","google_ads"))
        self.assertEqual(c.resolve_scope(["reports","meta"],["social_report.view","google.view"]).sources,())
        with self.assertRaises(PermissionError):c.resolve_scope(["google"],["social_report.view","google.view"])
        with self.assertRaises(PermissionError):c.resolve_scope(["reports"],[])
        self.assertFalse(SCOPE.accepts(BASE))
        self.assertFalse(SCOPE.accepts({**BASE,"data_quality":{c.SCOPE_KEY:c.ReportScope(("ga4",)).marker}}))

    async def test_projection_before_query_and_no_cross_source_metrics(self):
        with patch.object(c,"sb_select",AsyncMock(return_value=rows()+[{"client_id":"foreign","metric_date":START,"ga4_sessions":999999}])) as select:
            snapshot=await c.collect_snapshot("a",START,END,SCOPE)
        self.assertEqual(select.await_args.kwargs["select"],"client_id,metric_date,ga4_sessions,google_ads_spend")
        self.assertEqual(select.await_args.kwargs["filters"]["client_id"],"eq.a")
        self.assertEqual({x["id"]:x["value"] for x in snapshot["metrics"]},{"sessions":700,"google_ads_investment":70})
        self.assertNotIn("999999",str(snapshot))
        self.assertIsNone(snapshot["executive_context"])
        self.assertIsNone(snapshot["historical_context"])
        self.assertEqual(snapshot["quality"][c.SCOPE_KEY],SCOPE.marker)

    async def test_missing_duplicate_or_invalid_data_never_confirms_zero(self):
        for data in (rows()[:-1],rows()+[rows()[-1]],rows()[:-1]+[{**rows()[-1],"ga4_sessions":True}]):
            with patch.object(c,"sb_select",AsyncMock(return_value=data)):
                snapshot=await c.collect_snapshot("a",START,END,SCOPE)
            sessions=next(x for x in snapshot["metrics"] if x["id"]=="sessions")
            self.assertIsNone(sessions["value"])
            self.assertEqual(sessions["status"],"unavailable")
        with patch.object(c,"sb_select",AsyncMock(return_value=[{**row,"ga4_sessions":0} for row in rows()])):
            snapshot=await c.collect_snapshot("a",START,END,SCOPE)
        self.assertEqual(next(x for x in snapshot["metrics"] if x["id"]=="sessions")["value"],0)
        with patch.object(c,"sb_select",AsyncMock()) as select:
            await c.collect_snapshot("a",START,END,c.ReportScope(()))
            select.assert_not_awaited()

    async def test_evidence_not_queried_without_permission(self):
        with patch.object(r,"_comments",AsyncMock()) as comments,patch.object(r,"_benchmark",AsyncMock()) as benchmark,patch.object(r,"_clipping",AsyncMock(return_value={"status":"no_data"})) as clipping:
            evidence=await r.collect_evidence("a",date.fromisoformat(START),date.fromisoformat(END),source_scope=SCOPE)
        self.assertEqual(evidence,{"clipping":{"status":"no_data"}})
        comments.assert_not_awaited()
        benchmark.assert_not_awaited()
        clipping.assert_awaited_once()

    async def test_fingerprint_and_history_scope(self):
        with patch.object(c,"sb_select",AsyncMock(return_value=rows())):
            snapshot=await c.collect_snapshot("a",START,END,SCOPE)
        snapshot["strategic_input"]={"version":"v","evidence":{},"references":{}}
        different={**snapshot,"quality":{**snapshot["quality"],c.SCOPE_KEY:"commercial-report-v1:ga4"}}
        for compact in ("0","1"):
            with patch.dict("os.environ",{"STRATEGIC_REPORT_COMPACT_CONTEXT":compact}):
                self.assertNotEqual(i.context_fingerprint(snapshot),i.context_fingerprint(different))
        with patch.object(r,"sb_select",AsyncMock(return_value=[BASE])) as select:
            self.assertEqual(await r.latest_for_period("a",START,END,source_scope=SCOPE),{"analysis":None})
            self.assertEqual(select.await_args.kwargs["filters"]["data_quality->>commercial_report_scope"],"eq."+SCOPE.marker)
        with patch.object(r,"_record",AsyncMock(return_value=BASE)),patch.object(r,"_existing",AsyncMock()) as existing:
            for call in (lambda:r.read("a",A,"u",source_scope=SCOPE),lambda:r.capture("a",A,source_scope=SCOPE)):
                with self.assertRaises(r.StudioError):await call()
            existing.assert_not_awaited()

    async def test_scoped_read_only_scoped_notes_or_unmatched_frozen_evidence(self):
        from services.strategic_synthesis import VERSION
        frozen={"clipping":{"status":"no_data"}}
        record={**BASE,"data_quality":{c.SCOPE_KEY:SCOPE.marker,"_strategic_snapshot":{"version":VERSION,"evidence":frozen}}}
        with patch.object(r,"_record",AsyncMock(return_value=record)),patch.object(r,"_existing",AsyncMock(return_value={"captured_at":"fixture","evidence":frozen})),patch.object(r,"sb_select",AsyncMock(return_value=[])) as notes:
            result=await r.read("a",A,"u",source_scope=SCOPE)
            self.assertEqual(result["notes"],[])
            self.assertEqual(notes.await_args.args[0],r.SCOPED_NOTES)
            self.assertEqual(notes.await_args.kwargs["filters"]["scope_marker"],"eq."+SCOPE.marker)
        with patch.object(r,"_record",AsyncMock(return_value=record)),patch.object(r,"_existing",AsyncMock(return_value={"captured_at":"fixture","evidence":{"unexpected":True}})):
            with self.assertRaises(r.StudioError):await r.read("a",A,"u",source_scope=SCOPE)

    async def test_canonical_generator_uses_scope_and_rejects_legacy_cache(self):
        from services import ai_runtime
        runtime=SimpleNamespace(provider="fixture",model="fixture",mode="fixture")
        with patch.object(c,"sb_select",AsyncMock(return_value=rows())),patch.object(r,"collect_evidence",AsyncMock(return_value={})) as evidence,patch.object(m,"prior_context",AsyncMock()) as memory,patch.object(i,"calculate_intelligence_snapshot",AsyncMock()) as broad,patch.object(i,"_ensure_company_name",AsyncMock()),patch.object(ai_runtime,"resolve",AsyncMock(return_value=runtime)),patch.object(i,"_reusable_analysis",AsyncMock(return_value=BASE)),patch.object(i,"_generation_cooldown_remaining",AsyncMock(return_value=0)),patch.object(i,"_generate_with_provider",AsyncMock(return_value={"status":"completed"})) as generate:
            await i.generate_analysis(client_id="a",user_id="u",start=START,end=END,strategic=True,source_scope=SCOPE)
        broad.assert_not_awaited()
        memory.assert_not_awaited()
        self.assertEqual(evidence.await_args.kwargs["source_scope"],SCOPE)
        self.assertEqual(generate.await_args.kwargs["base_row"]["data_quality"][c.SCOPE_KEY],SCOPE.marker)
        self.assertEqual(generate.await_args.kwargs["snapshot"]["strategic_input"]["evidence"]["memory"]["items"],[])
