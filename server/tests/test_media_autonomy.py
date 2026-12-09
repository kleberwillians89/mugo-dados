import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException

from services import media_analysis_queue as queue
from services import media_decisions as decisions
from services.media_monitoring import evaluate


class MediaWorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_failure_does_not_stop_other_tenants(self):
        a = {"client_id": "a", "days": 30, "lease": "lease-a"}
        b = {"client_id": "b", "days": 7, "lease": "lease-b"}
        report = {"providers": ["Muse", "Mugô IA"], "campaigns": []}
        with patch.object(queue, "sb_rpc", AsyncMock(side_effect=[None, None, [a], True, [b], True, []])) as rpc:
            with patch.object(queue, "analyze", AsyncMock(side_effect=[HTTPException(502), report])):
                self.assertEqual(await queue.run_batch(), {"processed": 2})
        failure = rpc.await_args_list[3].args[1]
        self.assertEqual(failure["p_client"], "a")
        self.assertEqual(failure["p_lease"], "lease-a")
        self.assertEqual(failure["p_failure"], "ANALYSIS_HTTP_502")
        self.assertEqual(failure["p_report"]["snapshot"]["processing_status"], "failed")
        self.assertEqual(rpc.await_args_list[5].args[1], {
            "p_client": "b", "p_lease": "lease-b", "p_report": report, "p_failure": None,
        })

    async def test_immediate_request_claims_only_the_requested_tenant(self):
        job = {"client_id": "a", "days": 30, "lease": "lease-a"}
        with patch.object(queue, "sb_rpc", AsyncMock(side_effect=[[job], []])) as rpc, \
             patch.object(queue, "_process", AsyncMock()) as process:
            await queue.process_requested("a")
            await queue.process_requested("a")
        rpc.assert_awaited_with("claim_media_analysis", {"p_client": "a"})
        process.assert_awaited_once_with(job)

    async def test_status_preserves_report_while_new_job_runs(self):
        history = [{"id": "previous", "result": {"analysis": "preserved"}}]
        with patch.object(queue, "list_reports", AsyncMock(return_value=history)), \
             patch.object(queue, "list_recommendations", AsyncMock(return_value=[])), \
             patch.object(queue, "recent_history", AsyncMock(return_value=[])), \
             patch.object(queue, "sb_select", AsyncMock(side_effect=[[], [{"status": "running"}]])) as select:
            current = await queue.status("a")
        self.assertEqual(current["reports"], history)
        self.assertEqual(current["status"], "running")
        self.assertTrue(all(call.kwargs["filters"]["client_id"] == "eq.a" for call in select.await_args_list))


class MediaDecisionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.row = {"id": "1", "client_id": "a", "platform": "meta", "account_id": "act_111",
                    "campaign_id": "123", "proposal": {"operation": "pause"}, "status": "pendente"}
        self.account = {"act": "act_111", "token": "fixture"}

    async def test_wrong_tenant_cannot_load_decision(self):
        with patch.object(decisions, "sb_select", AsyncMock(return_value=[])) as select:
            with self.assertRaises(HTTPException) as caught:
                await decisions.decide("b", "1", "manager", "approve", None)
        self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(select.await_args.kwargs["filters"], {"client_id": "eq.b", "id": "eq.1"})

    async def test_timeout_requires_reconciliation(self):
        with patch.object(decisions, "_get", AsyncMock(return_value=self.row)), \
             patch.object(decisions, "_transition", AsyncMock()) as transition, \
             patch.object(decisions, "_read", AsyncMock(return_value=(self.account, {"status": "ACTIVE"}))), \
             patch.object(decisions.meta, "_graph", AsyncMock(side_effect=httpx.ReadTimeout("fixture"))) as graph:
            self.assertEqual(await decisions.decide("a", "1", "manager", "approve", None), {"status": "incerta"})
        graph.assert_awaited_once()
        self.assertEqual([call.args[3] for call in transition.await_args_list], ["aprovada", "executando", "incerta"])

    async def test_stale_state_invalidates_without_writing(self):
        with patch.object(decisions, "_get", AsyncMock(return_value=self.row)), \
             patch.object(decisions, "_transition", AsyncMock()) as transition, \
             patch.object(decisions, "_read", AsyncMock(return_value=(self.account, {"status": "PAUSED"}))), \
             patch.object(decisions.meta, "_graph", AsyncMock()) as graph:
            self.assertEqual(await decisions.decide("a", "1", "manager", "approve", None), {"status": "invalidada"})
        graph.assert_not_awaited()
        self.assertEqual(transition.await_args.args[3], "invalidada")

    async def test_success_requires_provider_readback(self):
        with patch.object(decisions, "_get", AsyncMock(return_value=self.row)), \
             patch.object(decisions, "_transition", AsyncMock()) as transition, \
             patch.object(decisions, "_read", AsyncMock(side_effect=[
                 (self.account, {"status": "ACTIVE"}), (self.account, {"status": "PAUSED"}),
             ])), patch.object(decisions.meta, "_graph", AsyncMock()) as graph:
            self.assertEqual(await decisions.decide("a", "1", "manager", "approve", None), {"status": "executada"})
        self.assertEqual(graph.await_args.kwargs["data"], {"status": "PAUSED"})
        self.assertEqual(transition.await_args.args[4], {"after": {"status": "PAUSED"}})


class MediaMonitoringTests(unittest.TestCase):
    def test_objective_aware_metrics(self):
        baseline = {"spend": 100, "cost_per_lead": 20}
        self.assertEqual(evaluate("OUTCOME_LEADS", baseline, {"spend": 50, "cost_per_lead": 14})["classification"], "melhorou")
        self.assertEqual(evaluate("OUTCOME_LEADS", baseline, {})["classification"], "dados insuficientes")
        self.assertEqual(evaluate("OUTCOME_LEADS", baseline, {"spend": 50, "cost_per_lead": 21})["classification"], "estável")
        self.assertEqual(evaluate("OUTCOME_LEADS", baseline, {"spend": 50, "cost_per_lead": 30})["classification"], "piorou")


class PlanGoalTests(unittest.TestCase):
    def test_monthly_clicks_require_observations_from_all_planned_channels(self):
        from services.media_objectives import approved_goal_progress
        plan = {"objective_parameters": {"target_clicks": 1000}, "allocation": {"meta": 250, "google_ads": 150}}
        tracking = {"through": "2026-12-08", "channels": [{"channel": "meta", "clicks": 300}]}
        self.assertIsNone(approved_goal_progress(plan, tracking)[0]["actual"])
        tracking["channels"].append({"channel": "google_ads", "clicks": 120})
        self.assertEqual(approved_goal_progress(plan, tracking), [
            {"metric": "clicks", "target": 1000, "actual": 420, "through": "2026-12-08"},
        ])

    def test_unavailable_roas_does_not_look_like_zero(self):
        from services.media_objectives import campaign_goal_reference
        plan = {"objective": "vendas", "objective_parameters": {"target_roas": 4}}
        sales = {"objective": "OUTCOME_SALES", "metrics": {"roas": 0}}
        self.assertEqual(campaign_goal_reference(plan, sales), {"metric": "roas", "target": 4, "actual": None})
        self.assertIsNone(campaign_goal_reference(plan, {**sales, "objective": "OUTCOME_TRAFFIC"}))


class MediaConsolidationTests(unittest.IsolatedAsyncioTestCase):
    async def test_muse_and_mugo_preserve_provider_boundaries(self):
        from services import media_analysis, media_evidence, media_history, media_plan, meta_muse, studio_llm

        meta = {
            "campaigns": [{"id": "123", "status": "ACTIVE", "objective": "OUTCOME_SALES", "metrics": {"spend": 100, "roas": 2.8}}],
            "context": {"account_id": "act_a", "read_at": "2026-12-08T12:00:00Z"},
            "date_range": {"since": "2026-12-01", "until": "2026-12-07"},
        }
        google = {"campaigns": [{"id": "google:456", "metrics": {"investido": 50}}], "account_id": "456"}
        synthesis = {
            "estrategia": "Validar o retorno por canal", "diagnostico": "Examinar atribuição",
            "evidencias": ["Dados de contas distintas"], "acoes": [], "divergencias": ["Revisar conversões"],
            "limitacoes": [], "recommendations": [
                {"campaign_id": "123", "action": "Testar título", "operation": "review", "reason": "fixture", "risk": "fixture"},
                {"campaign_id": "other", "action": "test", "operation": "pause", "reason": "fixture", "risk": "fixture"},
                {"campaign_id": "google:456", "action": "Investigar conversões", "operation": "pause",
                 "reason": "fixture", "risk": "fixture"},
            ],
        }
        tracking = {"plan": {"status": "aprovado", "objective": "vendas",
                             "assumptions": {"objective_parameters": {"target_roas": 4}}}}
        with patch.object(meta_muse, "campaign_context", AsyncMock(return_value=meta)), \
             patch.object(meta_muse, "analyze_campaigns", AsyncMock(return_value="Leitura técnica")) as muse, \
             patch.object(media_evidence, "google_evidence", AsyncMock(return_value=google)), \
             patch.object(media_evidence, "meta_native_evidence", AsyncMock(return_value={})), \
             patch.object(media_evidence, "strategic_evidence", AsyncMock(return_value={})), \
             patch.object(media_plan, "plan_vs_actual", AsyncMock(return_value=tracking)), \
             patch.object(media_history, "learning_context", AsyncMock(return_value=[])), \
             patch.object(media_history, "recent_decisions", AsyncMock(return_value=[])), \
             patch.object(media_history, "optimization_context", AsyncMock(return_value=[])), \
             patch.object(studio_llm, "llm_json", AsyncMock(return_value=synthesis)):
            report = await media_analysis.analyze("a", 7, unified=True)
        self.assertEqual(report["providers"], ["Muse", "Mugô IA"])
        self.assertEqual(report["snapshot"]["muse_diagnosis"], "Leitura técnica")
        self.assertIn("Revisar conversões", report["analysis"])
        self.assertEqual(len(report["recommendations"]), 2)
        self.assertEqual(report["recommendations"][0]["goal_reference"],
                         {"metric": "roas", "target": 4, "actual": 2.8, "period": meta["date_range"]})
        self.assertEqual(report["recommendations"][1]["campaign_id"], "456")
        self.assertEqual(report["recommendations"][1]["source"], "google_ads")
        self.assertEqual(report["recommendations"][1]["operation"], "review")
        self.assertIsNone(report["recommendations"][1]["goal_reference"])
        self.assertEqual(muse.await_args.kwargs["context"]["planning"]["objective_parameters"], {"target_roas": 4})
        self.assertEqual(muse.await_args.kwargs["context"]["google_campaigns"], google["campaigns"])
        self.assertNotIn("account_id", muse.await_args.kwargs["context"])


class GoogleManagementTests(unittest.IsolatedAsyncioTestCase):
    async def test_validate_only_before_mutation_and_recheck(self):
        from services import google_campaign_management as google
        campaign = {"status": "ENABLED"}
        post = AsyncMock(return_value=httpx.Response(200, request=httpx.Request("POST", "https://example.test")))
        client = AsyncMock()
        client.post = post
        http = AsyncMock()
        http.__aenter__.return_value = client
        with patch.object(google, "_session", AsyncMock(return_value=("123", "https://example.test/googleAds", {}))), \
             patch.object(google, "get_campaign", AsyncMock(return_value=("123", campaign))), \
             patch.object(google.httpx, "AsyncClient", return_value=http):
            await google.apply("a", "123", "456", campaign, {"status": "PAUSED"})
        self.assertEqual([call.kwargs["json"]["validateOnly"] for call in post.await_args_list], [True, False])

    async def test_google_preparation_rejects_changed_account(self):
        with patch.object(decisions.google, "get_campaign", AsyncMock(return_value=("999", {}))), \
             patch.object(decisions, "sb_insert", AsyncMock()) as insert:
            with self.assertRaises(HTTPException) as caught:
                await decisions.prepare_google("a", "456", "pause", None, expected_account_id="123")
        self.assertEqual(caught.exception.status_code, 409)
        insert.assert_not_awaited()

    async def test_shared_google_budget_rejected_before_preparing(self):
        campaign = {"status": "ENABLED", "budget_shared": True}
        with patch.object(decisions.google, "get_campaign", AsyncMock(return_value=("123", campaign))), \
             patch.object(decisions, "sb_insert", AsyncMock()) as insert:
            with self.assertRaises(HTTPException) as caught:
                await decisions.prepare_google("a", "456", "budget", 50_000_000)
        self.assertEqual(caught.exception.status_code, 422)
        insert.assert_not_awaited()
