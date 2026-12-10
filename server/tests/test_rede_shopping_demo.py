import unittest
from unittest.mock import AsyncMock, patch

from services import platform_ai, client_lifecycle, integration_center, media_monthly, studio_brand_brain, brand_learning, business_brain, studio_clipping, task_assignment_notifications
from services.rede_shopping_demo import CLIENT_IDS, is_demo


class DemoProtectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_reserved_ids_and_ai_off(self):
        with patch.object(platform_ai, "status", AsyncMock(return_value={"enabled": True, "disabled_clients": []})) as status:
            for cid in CLIENT_IDS:
                self.assertTrue(is_demo(cid))
                self.assertIn("desativada", await platform_ai.reason(cid))
            status.assert_not_awaited()
            self.assertIsNone(await platform_ai.reason("demo-rede-shopping-other"))
        self.assertFalse(is_demo("pace-sneakers-demo"))
        self.assertFalse(is_demo("roove"))

    async def test_connection_and_company_selection(self):
        rows = [{"id": cid, "status": "active"} for cid in [*CLIENT_IDS, "real"]]
        with patch.object(client_lifecycle, "sb_select", AsyncMock(return_value=rows)):
            connections = [{"client_id": c["id"]} for c in rows]
            self.assertEqual(await client_lifecycle.operational_connections(connections), [{"client_id": "real"}])
        with patch.object(integration_center, "sb_select", AsyncMock(return_value=rows)):
            self.assertEqual(await integration_center._companies(), [{"id": "real", "status": "active"}])

    async def test_scheduled_ai_jobs_skip_demo_even_when_explicit(self):
        for cid in CLIENT_IDS:
            with patch.object(media_monthly, "generate_for_client", AsyncMock()) as fn:
                self.assertEqual((await media_monthly.run_monthly(cid))["clients"], 0)
                fn.assert_not_awaited()
            with patch.object(studio_brand_brain, "suggest", AsyncMock()) as fn:
                self.assertEqual((await studio_brand_brain.run_monthly(cid))["clients"], 0)
                fn.assert_not_awaited()
            with patch.object(brand_learning, "suggest", AsyncMock()) as fn:
                self.assertEqual((await brand_learning.run_weekly(cid))["clients"], 0)
                fn.assert_not_awaited()
            with patch.object(business_brain, "suggest_business", AsyncMock()) as fn:
                self.assertEqual((await business_brain.prefill_all(cid))["clients"], 0)
                fn.assert_not_awaited()

    async def test_clipping_and_shared_whatsapp_sender(self):
        with patch.object(studio_clipping, "sb_select", AsyncMock(return_value=[{"client_id": cid} for cid in CLIENT_IDS])), patch.object(studio_clipping, "refresh", AsyncMock()) as fn:
            self.assertEqual((await studio_clipping.refresh_all())["clients"], 0)
            fn.assert_not_awaited()
        with patch.object(task_assignment_notifications, "sb_select", AsyncMock()) as select:
            for cid in CLIENT_IDS:
                self.assertEqual(await task_assignment_notifications._whatsapp_dispatch(cid, "synthetic", "fixture"), ("skipped_demo", None))
            select.assert_not_awaited()
