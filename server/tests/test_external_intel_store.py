"""Controle de consumo em produção (RPCs) e persistência, sem banco real."""
import os
import unittest
from unittest.mock import AsyncMock, patch

from services.external_intel import budget, cache, engine, providers, store
from services.external_intel.models import NEED_NEWS, IntelQuery, make_item
from services.external_intel.providers.base import FetchResult, Provider
from services.external_intel.supabase_budget import SupabaseBudget


class Fake(Provider):
    name = "serpapi"
    needs = frozenset({NEED_NEWS})

    def __init__(self):
        super().__init__("k")
        self.calls = 0

    async def fetch(self, query, client):
        self.calls += 1
        return FetchResult([make_item(title="Notícia real do mercado de vinhos", url="https://v.com/1",
                                      provider="serpapi", need="news")], 1, {"remaining": 4321})


class SupabaseBudgetTests(unittest.IsolatedAsyncioTestCase):
    async def test_reserve_ok_and_denied(self):
        gate = SupabaseBudget()
        with patch("services.ig_supabase.sb_rpc", new=AsyncMock(return_value={"ok": True, "id": "abc"})) as rpc:
            decision = await gate.reserve(provider="serpapi", units=1, client_id="ruah", feature="clipping",
                                          need="news", query_hash="h")
        self.assertTrue(decision.ok)
        self.assertEqual(rpc.await_args.args[0], "intel_reserve")
        with patch("services.ig_supabase.sb_rpc", new=AsyncMock(return_value={"ok": False, "reason": "tenant_limit"})):
            denied = await gate.reserve(provider="serpapi", units=1, client_id="ruah", feature="f", need="news", query_hash="h")
        self.assertEqual(denied.reason, "tenant_limit")

    async def test_unknown_limit_asks_provider_once(self):
        answers = [{"ok": False, "reason": "limit_unknown"}, {"ok": True, "id": "r9"}]
        rpc = AsyncMock(side_effect=lambda name, payload: answers.pop(0))
        gate = SupabaseBudget()
        with patch("services.ig_supabase.sb_rpc", new=rpc), \
                patch("services.external_intel.store.sync_provider", new=AsyncMock(return_value=True)) as sync:
            decision = await gate.reserve(provider="tavily", units=1, client_id=None, feature="f", need="news", query_hash="h")
        self.assertTrue(decision.ok)
        sync.assert_awaited_once_with("tavily")
        with patch("services.ig_supabase.sb_rpc", new=AsyncMock(return_value={"ok": False, "reason": "limit_unknown"})), \
                patch("services.external_intel.store.sync_provider", new=AsyncMock(return_value=True)) as sync2:
            again = await gate.reserve(provider="tavily", units=1, client_id=None, feature="f", need="news", query_hash="h")
        self.assertFalse(again.ok)
        sync2.assert_not_awaited()  # não pergunta de novo antes de 6 h

    async def test_database_down_blocks(self):
        with patch("services.ig_supabase.sb_rpc", new=AsyncMock(side_effect=RuntimeError("down"))):
            decision = await SupabaseBudget().reserve(provider="serpapi", units=1, client_id=None, feature="f",
                                                      need="news", query_hash="h")
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, budget.DENY_UNAVAILABLE)


class EngineWithDatabaseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        engine.reset_state()
        engine._listeners.clear()
        store._policy_cache = None
        self.env = patch.dict(os.environ, {"EXTERNAL_INTEL_ENGINE": "on", "EXTERNAL_INTEL_BUDGET": "supabase"})
        self.env.start()
        budget.set_gate(None)

    def tearDown(self):
        self.env.stop()
        providers.set_override(None)
        budget.set_gate(None)
        engine._listeners.clear()

    async def test_full_cycle_records_and_reserves_before_calling(self):
        fake = Fake()
        providers.set_override({"serpapi": fake})
        order = []

        async def rpc(name, payload):
            order.append((name, fake.calls))
            return {"ok": True, "id": "r1"} if name == "intel_reserve" else True
        inserts = AsyncMock()
        upserts = AsyncMock()
        with patch("services.ig_supabase.sb_rpc", new=rpc), \
                patch("services.ig_supabase.sb_insert", new=inserts), \
                patch("services.ig_supabase.sb_upsert", new=upserts), \
                patch("services.ig_supabase.sb_select", new=AsyncMock(return_value=[
                    {"provider": "serpapi", "allow_persist": True, "allow_cross_tenant": True}])):
            # cache público persistido vazio na primeira busca
            with patch.object(store, "cached_public", new=AsyncMock(return_value=None)):
                result = await engine.news("Curavino vinhos", client_id="curavino", feature="clipping")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(order[0], ("intel_reserve", 0))  # reserva ANTES da chamada externa
        self.assertIn(("intel_settle", 1), order)
        self.assertIn(("intel_report_quota", 1), order)  # saldo informado pelo fornecedor
        self.assertEqual(inserts.await_args.args[0], "intel_runs")
        self.assertEqual(upserts.await_args.args[0], "intel_query_cache")

    async def test_persisted_public_cache_skips_provider(self):
        fake = Fake()
        providers.set_override({"serpapi": fake})
        hit = {"status": "ok", "items": [{"title": "x", "url": "https://x.com"}], "provider": "serpapi",
               "providers_tried": [], "cached": True}
        with patch.object(store, "cached_public", new=AsyncMock(return_value=hit)):
            result = await engine.news("Roove", client_id="roove", feature="clipping")
        self.assertTrue(result["cached"])
        self.assertEqual(fake.calls, 0)

    async def test_no_persist_without_provider_permission(self):
        upserts = AsyncMock()
        event = {"query": IntelQuery(need=NEED_NEWS, query="x", client_id="c"), "query_hash": "h",
                 "result": {"status": "ok", "provider": "brave", "items": [{"title": "t", "url": "https://t.com"}],
                            "providers_tried": []}}
        with patch("services.ig_supabase.sb_insert", new=AsyncMock()), \
                patch("services.ig_supabase.sb_upsert", new=upserts), \
                patch("services.ig_supabase.sb_rpc", new=AsyncMock()), \
                patch("services.ig_supabase.sb_select", new=AsyncMock(return_value=[
                    {"provider": "brave", "allow_persist": False, "allow_cross_tenant": False}])):
            await store.record_run(event)
        upserts.assert_not_awaited()


class StoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_claim_feature_maps_and_fails_closed(self):
        with patch("services.ig_supabase.sb_rpc", new=AsyncMock(return_value={"ok": True, "remaining": 1})) as rpc:
            self.assertTrue((await store.claim_feature("ruah", "clipping"))["ok"])
        self.assertEqual(rpc.await_args.args[1]["p_limit_key"], "clipping_runs_per_week")
        self.assertEqual((await store.claim_feature("ruah", "qualquer"))["reason"], "invalid_limit_key")
        with patch("services.ig_supabase.sb_rpc", new=AsyncMock(side_effect=RuntimeError())):
            self.assertFalse((await store.claim_feature("ruah", "clipping"))["ok"])

    async def test_save_results_never_stores_full_page(self):
        upsert = AsyncMock()
        item = make_item(title="T", url="https://a.com/x", provider="firecrawl", need="page", content="texto integral")
        item["url_hash"] = "h"
        with patch("services.ig_supabase.sb_upsert", new=upsert):
            saved = await store.save_results("ruah", "biblioteca", [item, {"title": "sem url"}])
        self.assertEqual(saved, 1)
        row = upsert.await_args.args[1][0]
        self.assertNotIn("content", row)
        self.assertEqual(row["client_id"], "ruah")

    def test_user_message_hides_provider(self):
        message = store.user_message(engine.STATUS_BLOCKED)
        self.assertIn("histórico", message)
        for name in ("serpapi", "tavily", "brave", "firecrawl", "apify"):
            self.assertNotIn(name, message.lower())
        self.assertIsNone(store.user_message("ok"))


if __name__ == "__main__":
    unittest.main()
