"""Fonte parada não fica mais em silêncio (dez/2026).

Casos reais que motivaram: Meta Ads da Curavino sem sincronizar desde 07/11 (conexão vencida fica fora do job
e o job saía "ok"); GA4 e Google Ads parados desde 30/11 e 03/12 com a conexão ainda "connected"; o MCP
mostrava a Meta da Curavino como "sem_dados" e stale=false.
"""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_jobs
from mcp_readonly.tools import freshness_row
from services import data_health as health
from services import mugo_notices as mn

NOW = datetime(2026, 12, 7, 20, tzinfo=timezone.utc)


class MetaJobExitTests(unittest.TestCase):
    def run_main(self, command, result):
        args = MagicMock(command=command, days=7)
        with patch.object(run_jobs, "_build_parser") as parser, patch.object(run_jobs, "_run", AsyncMock(return_value=result)), \
             patch.object(run_jobs, "_print_json"):
            parser.return_value.parse_args.return_value = args
            run_jobs.main()

    def test_meta_account_failure_fails_the_job(self):
        with self.assertRaises(SystemExit) as raised:
            self.run_main("ads-sync-hourly", {"results": [{"ok": True}, {"ok": False, "error": "token"}]})
        self.assertEqual(raised.exception.code, 1)

    def test_meta_locked_account_does_not_alert(self):
        self.run_main("ads-sync-hourly", {"results": [{"ok": True}, {"ok": False, "skipped": True, "reason": "locked"}]})

    def test_old_name_still_works(self):
        self.assertIs(run_jobs.google_sync_failed, run_jobs.provider_sync_failed)


class GoogleReauthInDataHealthTests(unittest.TestCase):
    def test_connected_row_with_reauth_code_requires_reconnect(self):
        row = {"id": "conn-a", "client_id": "tenant-a", "provider": "ga4", "status": "connected",
               "last_error": "GOOGLE_REAUTH_REQUIRED_INVALID_GRANT", "metadata": {"ga4_property_id": "123"}}
        result = health.compose_source("ga4", row, [], [], [], "2026-11-08", "2026-12-07", now=NOW)
        self.assertEqual(result["state"], "reauth_required")
        self.assertEqual(result["error_code"], "REAUTH_REQUIRED")

    def test_other_errors_are_not_reauth(self):
        row = {"id": "conn-a", "client_id": "tenant-a", "provider": "ga4", "status": "connected",
               "last_error": "GOOGLE_API_UNAVAILABLE", "metadata": {"ga4_property_id": "123"}}
        result = health.compose_source("ga4", row, [], [], [], "2026-11-08", "2026-12-07", now=NOW)
        self.assertNotEqual(result["state"], "reauth_required")


class SilentReauthNoticeTests(unittest.IsolatedAsyncioTestCase):
    async def test_expired_connections_that_kept_their_status_become_urgent_notices(self):
        async def select(table, select=None, filters=None, **_):
            filters = filters or {}
            if table == "meta_connections" and filters.get("requires_reauth") == "is.true":
                return [{"platform": "meta_ads", "connection_type": "paid", "status": "active"}]
            if table == "integration_connections" and str(filters.get("last_error", "")).startswith("like.GOOGLE_REAUTH"):
                return [{"provider": "ga4", "status": "connected"}]
            return []

        with patch.object(mn, "sb_select", side_effect=select), \
             patch("services.data_health.client_data_health", AsyncMock(return_value={"sources": []})):
            notices = await mn.compute("tenant-a", now=NOW, with_account=False)
        caidas = {n["key"]: n for n in notices if n["kind"] == "integracao_caida"}
        self.assertEqual(set(caidas), {"integracao_caida:meta_ads", "integracao_caida:ga4"})
        self.assertTrue(all(n["urgent"] for n in caidas.values()))
        self.assertIn("precisa reconectar", caidas["integracao_caida:ga4"]["message"])


class McpFreshnessTests(unittest.TestCase):
    def iso(self, hours_ago):
        return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()

    def test_connected_source_that_stopped_syncing_is_late_even_without_data(self):
        row = freshness_row("meta", {"id": "meta", "connected": True, "status": "connected_no_data", "last_sync_at": self.iso(24 * 30)})
        self.assertEqual(row["status"], "atrasada")
        self.assertTrue(row["stale"])
        self.assertEqual(row["coverage_status"], "connected_no_data")

    def test_never_synced_source_stays_without_data(self):
        row = freshness_row("ga4", {"id": "ga4", "connected": True, "status": "connected_no_data", "last_sync_at": None})
        self.assertEqual(row["status"], "sem_dados")

    def test_fresh_source_with_data_is_ok(self):
        row = freshness_row("instagram", {"id": "instagram", "connected": True, "status": "available", "last_sync_at": self.iso(1)})
        self.assertEqual((row["status"], row["stale"]), ("ok", False))

    def test_disconnected_source_is_not_late(self):
        row = freshness_row("shopify", {"id": "shopify", "connected": False, "status": "unavailable"})
        self.assertEqual((row["status"], row["stale"]), ("sem_dados", False))


if __name__ == "__main__":
    unittest.main()


class PaidCoverageTests(unittest.TestCase):
    """Roove/Ruah: dia sem campanha rodando não é buraco de dado."""

    def test_days_without_spend_between_data_and_last_sync_are_covered(self):
        from datetime import date
        from services.intelligence import paid_days_without_spend
        filled = paid_days_without_spend(["2026-11-18", "2026-11-20", "2026-12-01"], "2026-12-07",
                                         date(2026, 11, 8), date(2026, 12, 7))
        self.assertIn("2026-11-19", filled)          # entre dias com gasto
        self.assertIn("2026-12-05", filled)          # depois do último gasto, até a última coleta
        self.assertNotIn("2026-11-10", filled)       # antes do primeiro dado continua buraco
        self.assertEqual(len(filled) + 3, 20)        # 18/11..07/12

    def test_no_data_never_invents_coverage(self):
        from datetime import date
        from services.intelligence import paid_days_without_spend
        self.assertEqual(paid_days_without_spend([], "2026-12-07", date(2026, 11, 8), date(2026, 12, 7)), set())

    def test_meta_screen_counts_continuous_window(self):
        from services.dashboard_paid import _covered_paid_days
        self.assertEqual(_covered_paid_days(["2026-11-18", "2026-11-25"]), 8)
        self.assertEqual(_covered_paid_days([]), 0)


class GoogleWithoutSelectionTests(unittest.IsolatedAsyncioTestCase):
    """Ruah: Google autorizado sem propriedade/conta escolhida não é "conectado" nem falha de job."""

    async def test_ads_job_skips_connection_without_account(self):
        from services import cron_jobs

        async def companies(*_a, **_k):
            return [{"id": "ruah", "status": "active"}]

        sync = AsyncMock()
        with patch("services.client_lifecycle.sb_select", side_effect=companies), \
             patch.object(cron_jobs, "sb_select", AsyncMock(return_value=[{"id": "g1", "client_id": "ruah", "metadata": {}}])), \
             patch("services.google_ads.sync_google_ads", sync):
            result = await cron_jobs.run_google_ads_sync_all(window_days=7)
        sync.assert_not_awaited()
        self.assertFalse(run_jobs.provider_sync_failed(result))

    def test_data_health_ga4_without_property_is_not_connected(self):
        row = {"id": "conn-a", "client_id": "ruah", "provider": "ga4", "status": "connected", "metadata": {}}
        result = health.compose_source("ga4", row, [], [], [], "2026-11-08", "2026-12-07", now=NOW)
        self.assertFalse(result["connected"])
        self.assertEqual(result["error_code"], "SETUP_REQUIRED")

    async def test_mcp_lists_pending_google_setup(self):
        from mcp_readonly import tools
        rows = [{"client_id": "ruah", "provider": "ga4", "status": "connected", "metadata": {}},
                {"client_id": "ruah", "provider": "google_ads", "status": "connected", "metadata": {"google_ads_customer_id": "1"}}]
        with patch("services.ig_supabase.sb_select", AsyncMock(return_value=rows)):
            self.assertEqual(await tools.google_setup_pending("ruah"), {"ga4"})


class StalledSourceNoticeTests(unittest.TestCase):
    """Fonte que parou por qualquer motivo (não só autorização vencida) vira aviso urgente."""

    def src(self, provider, **kw):
        return {"provider": provider, "connected": True, "state": "attention", **kw}

    def test_rule(self):
        old = (NOW - timedelta(days=7)).isoformat()
        fresh = (NOW - timedelta(hours=2)).isoformat()
        stalled = mn.stalled_sources([
            self.src("ga4", last_successful_sync_at=old),                           # parada há 7 dias
            self.src("shopify", last_successful_sync_at=fresh),                     # em dia
            self.src("meta_ads", last_successful_sync_at=old, state="reauth_required"),  # já avisada como reconexão
            self.src("google_ads", last_successful_sync_at=None, last_attempt_at=old),   # tenta e nunca conseguiu
            self.src("fbits", last_successful_sync_at=None, last_attempt_at=None),       # conexão nova
            {"provider": "instagram", "connected": False, "last_successful_sync_at": old},  # desconectada
            self.src("instagram_content", last_successful_sync_at=old),             # derivada, sem relógio próprio
        ], NOW)
        self.assertEqual({s["provider"] for s in stalled}, {"ga4", "google_ads"})
        self.assertEqual(next(s for s in stalled if s["provider"] == "ga4")["days"], 7)

    def test_notice_text_level_and_no_duplicate(self):
        base = dict(now=NOW, stats=[], requests=[], review_items=[], failed=[], soon_posts=[], soon_emails=[], account=None)
        since = datetime(2026, 11, 30, 15, tzinfo=timezone.utc).isoformat()
        out = mn.build("tenant-a", connections=[{"provider": "meta_ads", "status": "needs_reauth", "label": "precisa reconectar"}],
                       stalled=[{"provider": "ga4", "since": since, "days": 7},
                                {"provider": "meta_ads", "since": since, "days": 7}], **base)
        keys = {n["key"]: n for n in out}
        self.assertIn("integracao_caida:parado:ga4", keys)
        self.assertNotIn("integracao_caida:parado:meta_ads", keys)  # já tem o aviso de reconexão
        ga4 = keys["integracao_caida:parado:ga4"]
        self.assertIn("Google Analytics não atualizam desde segunda (30/11)", ga4["message"])
        self.assertEqual(ga4["level"], 3)  # sobe a cada 3 dias: WhatsApp não repete toda hora
        self.assertTrue(ga4["urgent"])


class PaidWithoutSpendTests(unittest.TestCase):
    """Meta/Google respondeu e não havia gasto: a fonte está em dia, não atrasada."""

    def test_no_spend_run_counts_as_fresh_sync(self):
        now = datetime(2026, 12, 8, 10, tzinfo=timezone.utc)
        row = {"id": "c1", "client_id": "roove", "platform": "meta_ads", "ad_account_id": "act_1", "status": "active"}
        old = {"client_id": "roove", "connection_id": "c1", "ad_account_id": "act_1", "job_name": "meta_ads_hourly_sync",
               "status": "success", "started_at": "2026-12-02T02:45:00+00:00", "finished_at": "2026-12-02T02:46:00+00:00",
               "payload_json": {"sync_outcome": "success", "collection_complete": True, "read_model_refreshed": True,
                                "date_range": {"since": "2026-11-08", "until": "2026-12-02"}}}
        quiet = {"client_id": "roove", "connection_id": "c1", "ad_account_id": "act_1", "job_name": "meta_ads_hourly_sync",
                 "status": "skipped", "started_at": "2026-12-08T09:05:00+00:00", "finished_at": "2026-12-08T09:05:30+00:00",
                 "payload_json": {"sync_outcome": "no_data", "date_range": {"since": "2026-12-01", "until": "2026-12-08"}}}
        daily = [{"metric_date": "2026-12-01", "meta_spend": 10}]
        result = health.compose_source("meta_ads", row, [old, quiet], [], daily, "2026-11-09", "2026-12-08", now=now)
        self.assertEqual(result["state"], "synced")
        self.assertEqual(result["last_successful_sync_at"], "2026-12-08T09:05:30+00:00")
        self.assertEqual(mn.stalled_sources([{**result, "connected": True}], now), [])

    def test_ga4_without_data_is_unchanged(self):
        now = datetime(2026, 12, 8, 10, tzinfo=timezone.utc)
        row = {"id": "g1", "client_id": "x", "provider": "ga4", "status": "connected", "metadata": {"ga4_property_id": "1"}}
        quiet = {"client_id": "x", "connection_id": "g1", "job_name": "ga4_sync_cron", "status": "skipped",
                 "started_at": "2026-12-08T09:00:00+00:00", "finished_at": "2026-12-08T09:01:00+00:00",
                 "payload_json": {"sync_outcome": "no_data"}}
        result = health.compose_source("ga4", row, [quiet], [], [], "2026-11-09", "2026-12-08", now=now)
        self.assertIsNone(result["last_successful_sync_at"])


class McpUsesHealthClockTests(unittest.IsolatedAsyncioTestCase):
    async def test_newer_health_sync_wins_for_paid_and_commerce(self):
        from mcp_readonly import tools
        health = {"sources": [
            {"provider": "meta_ads", "connected": True, "last_successful_sync_at": "2026-12-08T09:05:30+00:00"},
            {"provider": "fbits", "connected": True, "last_successful_sync_at": "2026-12-08T10:00:00+00:00"},
            {"provider": "ga4", "connected": True, "last_successful_sync_at": "2026-12-08T09:00:00+00:00"},
            {"provider": "shopify", "connected": False, "last_successful_sync_at": "2026-12-08T10:00:00+00:00"},
        ]}
        with patch("services.data_health.client_data_health", AsyncMock(return_value=health)):
            out = await tools.paid_last_sync("curavino", {"start": "2026-11-09", "end": "2026-12-08"})
        self.assertEqual(out, {"meta": "2026-12-08T09:05:30+00:00", "fbits": "2026-12-08T10:00:00+00:00"})
