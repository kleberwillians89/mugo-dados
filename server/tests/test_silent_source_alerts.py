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

        with patch.object(mn, "sb_select", side_effect=select):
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
