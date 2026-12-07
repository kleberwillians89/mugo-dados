"""Lossless report payload and semantic cache regression, no provider calls."""
import unittest
from copy import deepcopy
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

from services import intelligence as engine, strategic_payload as packing
from services import strategic_report as report
from services.strategic_synthesis import projection, VERSION

PERIOD = {"start":"2026-11-01","end":"2026-11-30","days":30,
          "previous_start":"2026-10-02","previous_end":"2026-10-31"}

def fixture():
    """Representative synthetic campaign/commerce workload, not Roove data."""
    sources = [{"id": sid, "label": "Fonte "+sid, "status":"available", "connected":True,
                "data_max_available":"2026-11-30","last_sync_at":"2026-12-01T12:00:00Z",
                "coverage":{"coverage_start":"2026-11-01","coverage_end":"2026-11-30","covered_days":30,"expected_days":30,"is_partial":False,
                            "projection_success_at":"2026-12-01T12:00:00Z"}}
               for sid in ("commerce","ga4","meta","google_ads","instagram")]
    metrics = [engine._metric(mid, label, value, fmt=fmt, status="confirmed",source=sid,previous=prev,variation=variation)
               for mid,label,value,fmt,sid,prev,variation in [
                   ("revenue","Faturamento",30000,"currency","commerce",25000,20),
                   ("orders","Pedidos",150,"integer","commerce",100,50),
                   ("average_ticket","Ticket médio",200,"currency","commerce",250,-20),
                   ("sessions","Sessões",2000,"integer","ga4",1800,11.1),
                   ("investment","Investimento",3000,"currency","meta",2800,7.1),
                   ("reach","Alcance",8000,"integer","instagram",7000,14.3),
               ]]
    campaigns=[]
    for i in range(5):
        sid="meta_campaign_"+str(i)*16
        ids=[]
        for kind,val,fmt in (("spend",100+i,"currency"),("revenue",200+i,"currency"),("conversions",2+i,"integer"),("roas",2,"decimal")):
            mid=sid+"_"+kind
            ids.append(mid)
            metrics.append(engine._metric(mid,"Indicador "+kind,val,fmt=fmt,status="confirmed",source=sid))
        sources.append({**deepcopy(sources[2]),"id":sid,"label":"Campanha "+str(i),"last_sync_at":None})
        campaigns.append({"name":"Campanha "+str(i),"source_id":sid,"metric_ids":ids,
                          "spend":100+i,"revenue":200+i,"conversions":2+i,"roas":2,
                          "status":"available","coverage_start":"2026-11-01","coverage_end":"2026-11-30","covered_days":30,"truncated":False})
    # Preserve the difference between missing and null, and between zero and unavailable.
    metrics[0]["kpi_source"]="official"
    metrics[1]["kpi_source"]=None
    metrics.append(engine._metric("repeat_customers","Recorrentes",None,fmt="integer",status="unavailable",source="commerce"))
    history={"monthly_summary":[{"month":f"2026-{m:02d}","coverage_start":f"2026-{m:02d}-01",
              "coverage_end":f"2026-{m:02d}-28","is_partial":True,"shopify":{"revenue":m*2000,"orders":m*3}} for m in range(8,12)],
             "instagram_account_context":{"persisted_dates":[f"2026-11-{d:02d}" for d in range(1,31)]},
             "recent_trend":{"is_trend":False,"evidence_periods":2}}
    executive={"shopify":{"net_revenue":30000,"orders":150,"last_success_at":"2026-12-01T12:00:00Z"},
               "previous_period":{"shopify":{"net_revenue":25000,"orders":100}},
               "historical_context":deepcopy(history)}
    evidence={"comments":{"status":"observed","sample_count":10,"sentiment":{"negativo":4}},
              "clipping":{"status":"observed","articles":[{"title":"Mudança de comportamento no varejo","published_at":"2026-11-20"}]},
              "memory":{"status":"available","items":[],"truncated":False}}
    snapshot={"period":deepcopy(PERIOD),"metrics":metrics,"sources":sources,"quality":{"status":"good","message":"Cobertura observada"},
              "crossings":[],"top_campaigns":campaigns,"executive_context":executive,"historical_context":history,
              "commerce_context":{"provider":"shopify","kpi_source":"official"},
              "business_context":{"context":{"segment":"Varejo","goals":"Recompra"}},
              "external_research":{"status":"not_requested_closed_period","provider":None}}
    snapshot["strategic_input"]={"version":VERSION,"evidence":evidence,"references":projection(evidence,snapshot)}
    return snapshot

def model_payload(snapshot):
    return {**engine._analysis_payload(snapshot,snapshot["period"]),
            "strategic_decisions":[],"strategic_evidence":snapshot["strategic_input"]["references"]}

class PayloadTests(unittest.IsolatedAsyncioTestCase):
    def test_compaction_is_lossless_except_explicit_duplicate_history(self):
        source=model_payload(fixture())
        original=deepcopy(source)
        compact=packing.compact(source)
        expected=deepcopy(original)
        del expected["real_operation"]["historical_context"]
        self.assertEqual(packing.expand(compact),expected)
        self.assertEqual(source,original)
        self.assertEqual(engine._trusted_numbers(source),engine._trusted_numbers(compact))
        self.assertEqual(compact["strategic_evidence"],source["strategic_evidence"])
        self.assertLess(packing.size(compact),packing.size(source,compact=False))
        self.assertIsInstance(compact["metrics"],dict)
        self.assertIsInstance(compact["analysis_policy"]["metric_changes"],dict)

    def test_nonidentical_history_and_small_or_unknown_lists_preserved(self):
        payload={"real_operation":{"historical_context":{"value":4}},"historical_context":{"value":5},
                 "metrics":[{"id":"small","value":None}],"crossings":[{"note":"a"},{"note":"b"},{"note":"c"}]}
        self.assertEqual(packing.compact(payload),payload)

    def test_known_coverage_reuses_unchanged_semantic_data_after_sync(self):
        source=fixture()
        updated=deepcopy(source)
        for item in updated["sources"]:
            item["last_sync_at"]="2026-12-03T12:00:00Z"
            item["coverage"]["projection_success_at"]="2026-12-03T12:00:00Z"
        updated["executive_context"]["shopify"]["last_success_at"]="2026-12-03T12:00:00Z"
        self.assertEqual(engine.context_fingerprint(source),engine.context_fingerprint(updated))
        for change in ("metric","coverage","history","quality","brand","evidence","campaign","previous","provenance"):
            changed=deepcopy(source)
            if change=="metric":changed["metrics"][0]["value"]+=1
            elif change=="coverage":changed["sources"][0]["coverage"]["covered_days"]-=1
            elif change=="history":changed["historical_context"]["monthly_summary"][0]["shopify"]["orders"]+=1
            elif change=="quality":changed["quality"]["status"]="partial"
            elif change=="brand":changed["business_context"]["context"]["goals"]="Margem"
            elif change=="evidence":changed["strategic_input"]["evidence"]["comments"]["sample_count"]+=1
            elif change=="campaign":changed["top_campaigns"][0]["name"]="Nova campanha"
            elif change=="previous":changed["metrics"][0]["previous_value"]+=1
            elif change=="provenance":changed["commerce_context"]["kpi_source"]="other"
            with self.subTest(change=change):self.assertNotEqual(engine.context_fingerprint(source),engine.context_fingerprint(changed))

    def test_freshness_fallback_is_not_ignored_without_coverage(self):
        source=fixture()
        source["sources"][0]["data_max_available"]=None
        changed=deepcopy(source)
        changed["sources"][0]["last_sync_at"]="2026-12-03T12:00:00Z"
        self.assertNotEqual(engine.context_fingerprint(source),engine.context_fingerprint(changed))

    async def test_closed_report_skips_live_research_and_cache_reuses_saved_result(self):
        snapshot=fixture()
        snapshot.pop("strategic_input")
        saved={"id":"existing","client_id":"a","data_quality":{}}
        runtime=SimpleNamespace(provider="anthropic",model="fixture",mode="byok")
        for strategic in (True,False):
            with patch.object(engine,"calculate_intelligence_snapshot",AsyncMock(return_value=deepcopy(snapshot))) as calculate, \
                 patch.object(report,"collect_evidence",AsyncMock(return_value={"comments":{"status":"no_data"}})), \
                 patch("services.strategic_memory.prior_context",AsyncMock(return_value={"status":"available","items":[]})), \
                 patch.object(engine,"_ensure_company_name",AsyncMock()),patch("services.ai_runtime.resolve",AsyncMock(return_value=runtime)), \
                 patch.object(engine,"_reusable_analysis",AsyncMock(return_value=saved)), \
                 patch.object(engine,"_generate_with_provider",AsyncMock()) as generate:
                result=await engine.generate_analysis(client_id="a",user_id="u",start=PERIOD["start"],end=PERIOD["end"],strategic=strategic)
            self.assertTrue(result["reused"])
            generate.assert_not_awaited()
            if strategic:
                self.assertIs(calculate.await_args.kwargs["include_external_research"],False)
                self.assertEqual(result["snapshot"]["external_research"]["status"],"not_requested_closed_period")
            else:self.assertNotIn("include_external_research",calculate.await_args.kwargs)

    def test_opt_out_uses_legacy_fingerprint(self):
        snapshot=fixture()
        with patch.dict("os.environ",{"STRATEGIC_REPORT_COMPACT_CONTEXT":"0"}):
            self.assertFalse(packing.enabled())
            self.assertNotEqual(engine.context_fingerprint(snapshot),packing.fingerprint(engine._analysis_payload(snapshot,PERIOD),snapshot["strategic_input"],analysis_version=engine.ANALYSIS_VERSION))
