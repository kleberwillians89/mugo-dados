import asyncio
import json
import os
import sys
import unittest
from datetime import date
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services import meta_call_governor as gov  # noqa: E402
from services import meta_ad_publisher as pub  # noqa: E402
from services import media_live_read as mlr  # noqa: E402


class FakeResponse:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code = status
        self._body = body if body is not None else {"data": []}
        self.content = json.dumps(self._body).encode()
        self.headers = headers or {}

    def json(self):
        return self._body


def fake_client(responses, calls):
    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def request(self, method, url, params=None, data=None):
            calls.append((method, url))
            await asyncio.sleep(0)
            return responses.pop(0) if len(responses) > 1 else responses[0]
    return Client


class GovernorTests(unittest.TestCase):
    def setUp(self):
        gov.reset()

    def test_account_key(self):
        self.assertEqual(gov.account_key("/act_123/campaigns"), "act_123")
        self.assertIsNone(gov.account_key("/me/adaccounts"))

    def test_buc_header_with_regain_time_blocks_account(self):
        gov.observe("/act_9/insights", {"x-business-use-case-usage": json.dumps(
            {"9": [{"type": "ads_insights", "call_count": 100, "estimated_time_to_regain_access": 3}]})})
        self.assertGreater(gov.blocked_for("/act_9/campaigns"), 170)
        self.assertEqual(gov.blocked_for("/act_8/campaigns"), 0)

    def test_near_limit_pauses_briefly(self):
        gov.observe("/act_9/insights", {"x-ad-account-usage": json.dumps({"acc_id_util_pct": 95, "reset_time_duration": 30})})
        self.assertGreater(gov.blocked_for("/act_9/x"), 0)
        gov.reset()
        gov.observe("/act_9/insights", {"x-app-usage": json.dumps({"call_count": 40, "total_time": 10})})
        self.assertEqual(gov.blocked_for("/act_9/x"), 0)

    def test_app_level_limit_blocks_everything(self):
        gov.rate_limited("/act_1/campaigns", {"code": 4})
        self.assertGreater(gov.blocked_for("/act_2/campaigns"), 0)

    def test_cache_key_never_contains_token(self):
        key = gov.cache_key("GET", "/act_1/campaigns", "SECRET-TOKEN", {"limit": 5, "access_token": "SECRET-TOKEN"})
        self.assertNotIn("SECRET", key)


class GraphGovernorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        gov.reset()

    async def test_concurrent_identical_reads_make_one_call(self):
        calls = []
        with patch.object(pub.httpx, "AsyncClient", fake_client([FakeResponse(body={"data": [1]})], calls)):
            results = await asyncio.gather(*[pub._graph("GET", "/act_1/campaigns", token="t", params={"a": 1}) for _ in range(10)])
            again = await pub._graph("GET", "/act_1/campaigns", token="t", params={"a": 1})
        self.assertEqual(len(calls), 1)
        self.assertTrue(all(r == {"data": [1]} for r in results))
        self.assertEqual(again, {"data": [1]})

    async def test_write_invalidates_read_cache(self):
        calls = []
        with patch.object(pub.httpx, "AsyncClient", fake_client([FakeResponse(body={"data": [1]})], calls)):
            await pub._graph("GET", "/act_1/campaigns", token="t")
            await pub._graph("POST", "/123", token="t", data={"daily_budget": 100})
            await pub._graph("GET", "/act_1/campaigns", token="t")
        self.assertEqual(len(calls), 3)

    async def test_rate_limit_pauses_account_and_stops_calling(self):
        calls = []
        limited = FakeResponse(400, {"error": {"code": 17, "message": "User request limit reached"}})
        with patch.object(pub.httpx, "AsyncClient", fake_client([limited], calls)):
            with self.assertRaises(pub.MetaAdError) as first:
                await pub._graph("GET", "/act_1/campaigns", token="t")
            with self.assertRaises(pub.MetaAdError) as second:
                await pub._graph("GET", "/act_1/insights", token="t")
        self.assertEqual(first.exception.code, "AD_META_RATE_LIMITED")
        self.assertEqual(second.exception.code, "AD_META_RATE_LIMITED")
        self.assertEqual(len(calls), 1)  # a segunda nem chegou na Meta

    async def test_failed_read_is_not_cached(self):
        calls = []
        responses = [FakeResponse(500, {"error": {"code": 2, "message": "temporário"}}), FakeResponse(body={"data": [2]})]
        with patch.object(pub.httpx, "AsyncClient", fake_client(responses, calls)):
            with self.assertRaises(pub.MetaAdError):
                await pub._graph("GET", "/act_1/campaigns", token="t")
            self.assertEqual(await pub._graph("GET", "/act_1/campaigns", token="t"), {"data": [2]})
        self.assertEqual(len(calls), 2)


class FallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_meta_limited_shows_last_synced_active_campaigns(self):
        rows = [
            {"campaign_id": "1", "campaign_name": "Ativa", "campaign_status": "ACTIVE", "objective": "OUTCOME_TRAFFIC",
             "ad_account_id": "act_5", "stat_date": "2026-11-20", "spend": 50, "impressions": 1000, "reach": 800,
             "raw_json": [{"actions": [{"action_type": "link_click", "value": "40"}]}], "updated_at": "2026-11-30T19:05:00+00:00"},
            {"campaign_id": "1", "campaign_name": "Ativa", "campaign_status": "ACTIVE", "objective": "OUTCOME_TRAFFIC",
             "ad_account_id": "act_5", "stat_date": "2026-11-29", "spend": 30, "impressions": 600, "reach": 500,
             "raw_json": [{"actions": [{"action_type": "link_click", "value": "20"}]}], "updated_at": "2026-11-30T19:05:00+00:00"},
            {"campaign_id": "2", "campaign_name": "Pausada", "campaign_status": "PAUSED", "objective": "OUTCOME_SALES",
             "ad_account_id": "act_5", "stat_date": "2026-11-29", "spend": 99, "impressions": 1, "reach": 1, "raw_json": [],
             "updated_at": "2026-11-30T19:05:00+00:00"},
        ]
        limited = pub.MetaAdError("AD_META_RATE_LIMITED", "limit")
        with patch.object(mlr, "_meta_campaigns", AsyncMock(side_effect=limited)), \
                patch.object(mlr, "_google_campaigns", AsyncMock(return_value=[])), \
                patch.object(pub, "_ad_account", AsyncMock(return_value={"act": "act_5", "token": "t"})), \
                patch("services.ig_supabase.sb_select", AsyncMock(return_value=rows)):
            found, unavailable = await mlr.collect_detailed("ruah", date(2026, 11, 30))
        self.assertEqual([c["campanha"] for c in found], ["Ativa"])
        self.assertEqual(found[0]["fonte"], "ultima_sincronizacao")
        self.assertEqual(found[0]["desde_o_inicio"]["investido"], 80)
        self.assertTrue(unavailable[0]["fallback"])
        self.assertIn("30/11 às 16:05", unavailable[0]["message"])

    async def test_without_saved_data_keeps_the_warning(self):
        limited = pub.MetaAdError("AD_META_RATE_LIMITED", "limit")
        with patch.object(mlr, "_meta_campaigns", AsyncMock(side_effect=limited)), \
                patch.object(mlr, "_google_campaigns", AsyncMock(return_value=[])), \
                patch.object(pub, "_ad_account", AsyncMock(return_value={"act": "act_5", "token": "t"})), \
                patch("services.ig_supabase.sb_select", AsyncMock(return_value=[])):
            found, unavailable = await mlr.collect_detailed("ruah", date(2026, 11, 30))
        self.assertEqual(found, [])
        self.assertNotIn("fallback", unavailable[0])


class SavedStatusTests(unittest.IsolatedAsyncioTestCase):
    async def test_latest_status_per_campaign(self):
        rows = [  # ordenado do mais recente para o mais antigo, como a consulta pede
            {"campaign_id": "1", "campaign_name": "Grupo VIP", "campaign_status": "ACTIVE", "objective": "OUTCOME_TRAFFIC",
             "stat_date": "2026-11-29", "updated_at": "2026-11-30T19:05:00+00:00"},
            {"campaign_id": "1", "campaign_name": "Grupo VIP", "campaign_status": "PAUSED", "objective": "OUTCOME_TRAFFIC",
             "stat_date": "2026-11-10", "updated_at": "2026-11-11T10:00:00+00:00"},
            {"campaign_id": "2", "campaign_name": "Antiga", "campaign_status": "PAUSED", "objective": "OUTCOME_SALES",
             "stat_date": "2026-11-01", "updated_at": "2026-11-02T10:00:00+00:00"},
        ]
        with patch("services.ig_supabase.sb_select", AsyncMock(return_value=rows)), \
                patch.object(pub, "_imported_ids", AsyncMock(return_value={"2"})):
            out, synced = await pub.saved_campaign_statuses("ruah")
        self.assertEqual({c["id"]: c["status"] for c in out}, {"1": "ACTIVE", "2": "PAUSED"})
        self.assertTrue(next(c for c in out if c["id"] == "2")["imported"])
        self.assertEqual(synced, "2026-11-30T19:05:00+00:00")

    async def test_overview_route_falls_back_when_meta_is_paused(self):
        from routes import meta_ads_publish as route
        saved = ([{"id": "1", "status": "ACTIVE"}], "2026-11-30T19:05:00+00:00")
        with patch.object(route, "require_client_role", AsyncMock(return_value="ruah")), \
                patch.object(pub, "list_meta_campaigns", AsyncMock(side_effect=pub.MetaAdError("AD_META_RATE_LIMITED", "x"))), \
                patch.object(pub, "saved_campaign_statuses", AsyncMock(return_value=saved)):
            out = await route.read_meta_campaign_overview("ruah", authorization="Bearer x")
        self.assertEqual(out["source"], "ultima_sincronizacao")
        self.assertEqual(out["campaigns"], saved[0])


if __name__ == "__main__":
    unittest.main()
