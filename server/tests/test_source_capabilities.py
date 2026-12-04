import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from services import source_capabilities as capabilities


class SourceCapabilitiesTest(unittest.IsolatedAsyncioTestCase):
    async def test_visibility_and_independent_recommendation(self):
        async def select(table, **kwargs):
            assert kwargs["filters"]["client_id"] == "eq.tenant-a"
            return [{"client_id": "tenant-a", "last_synced_at": "2026-12-03T10:00:00Z"}]

        with (patch.object(capabilities, "require_client_read", AsyncMock(return_value="tenant-a")),
              patch.object(capabilities, "require_user_id", AsyncMock(return_value="user-a")),
              patch.object(capabilities, "get_client_role", AsyncMock(return_value="viewer")),
              patch.object(capabilities, "member_access", AsyncMock(return_value={"status": "active", "codes": {"customers.view"}})),
              patch.object(capabilities, "resolve_tenant_modules", AsyncMock(return_value={
                  "commercial_modules": ["crm", "email_marketing"], "source": "subscription",
              })),
              patch.object(capabilities, "sb_select", AsyncMock(side_effect=select)) as reads,
              patch.object(capabilities, "client_data_health", AsyncMock()) as health,
              patch.object(capabilities, "_integration", AsyncMock(return_value={"configuration": "unknown"}))):
            result = await capabilities.inventory("tenant-a", "Bearer fixture", start="2026-12-01", end="2026-12-04")
        sources = {row["source"]: row for row in result["sources"]}
        self.assertEqual(set(sources), {"crm", "email_marketing", "lead_capture"})
        self.assertEqual(sources["crm"]["capabilities"]["recommend"]["state"], "candidate")
        self.assertEqual(sources["email_marketing"]["capabilities"]["execute"]["state"], "not_permitted")
        self.assertNotIn("whatsapp_threads", [call.args[0] for call in reads.call_args_list])
        health.assert_not_awaited()

    async def test_guard_denial_precedes_any_read(self):
        with (patch.object(capabilities, "require_client_read", AsyncMock(side_effect=HTTPException(403))),
              patch.object(capabilities, "resolve_tenant_modules", AsyncMock()) as commercial):
            with self.assertRaises(HTTPException) as error:
                await capabilities.inventory("other-tenant", "Bearer fixture", start="2026-12-01", end="2026-12-04")
        self.assertEqual(error.exception.status_code, 403)
        commercial.assert_not_awaited()

    async def test_failed_and_empty_queries_are_distinct(self):
        gate = capabilities.asyncio.Semaphore(1)
        dataset = capabilities.Dataset("relationship_contacts", "last_synced_at")
        with patch.object(capabilities, "sb_select", AsyncMock(side_effect=[
            RuntimeError("unavailable"), [], [{"client_id": "another-tenant", "last_synced_at": "2026-12-04"}],
        ])):
            self.assertEqual((await capabilities._latest("tenant-a", dataset, gate))["availability"], "unknown")
            self.assertEqual((await capabilities._latest("tenant-a", dataset, gate))["availability"], "not_observed")
            self.assertEqual((await capabilities._latest("tenant-a", dataset, gate))["availability"], "not_observed")
